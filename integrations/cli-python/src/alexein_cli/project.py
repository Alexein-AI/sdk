"""What the CLI finds out about the project it is run in: where its root is, which graphs it
has, where generated code should go, whether it uses a framework, which versions are installed,
and how it adds a dependency. It only reads; the commands do the writing.

Not a general project detector: the checks are the few files that decide those answers, in the
order the tools themselves give them precedence.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

# A directory holding any of these is a Python project's root.
_MARKERS = ("pyproject.toml", "langgraph.json", "requirements.txt", "setup.py", "setup.cfg")


@dataclass(frozen=True)
class Installer:
    """How this project adds dependencies. `command` is run; with none, `hint` is printed for the
    developer to run, and `requirements` (if set) is the file the packages are appended to."""

    name: str
    command: list[str] | None
    hint: str
    requirements: Path | None = None


def find_root(start: Path) -> Path | None:
    """The nearest directory at or above `start` that is a Python project."""
    for directory in (start, *start.parents):
        if any((directory / marker).exists() for marker in _MARKERS):
            return directory
        if list(directory.glob("requirements*.txt")):
            return directory
    return None


@dataclass(frozen=True)
class Pyproject:
    """What is read from `pyproject.toml`: the project's name, which tools configure themselves in
    it (`[tool.uv]`, `[tool.poetry]`, ...), and CrewAI's own table, `[tool.crewai]`."""

    name: str
    tools: frozenset[str]
    crewai: dict[str, str] = field(default_factory=dict[str, str])


# Line by line, from when Python 3.10, which has no tomllib, was supported; these two shapes are all
# that is read, and both are one line in any pyproject a tool writes.
_TABLE = re.compile(r"^\[([A-Za-z0-9_.-]+)\]\s*$")
_NAME = re.compile(r"""^name\s*=\s*["']([^"']+)["']""")
_SETTING = re.compile(r"""^([A-Za-z_][\w-]*)\s*=\s*["']([^"']*)["']""")


def pyproject(root: Path) -> Pyproject:
    try:
        lines = (root / "pyproject.toml").read_text().splitlines()
    except OSError:
        return Pyproject("", frozenset())
    name, tools, table, crewai = "", set[str](), "", dict[str, str]()
    for line in lines:
        header = _TABLE.match(line.strip())
        if header:
            table = header.group(1)
            if table.startswith("tool."):
                tools.add(table.split(".")[1])
            continue
        named = _NAME.match(line.strip())
        if table == "project" and named and not name:
            name = named.group(1)
        setting = _SETTING.match(line.strip())
        if table == "tool.crewai" and setting:
            crewai[setting.group(1)] = setting.group(2)
    return Pyproject(name, frozenset(tools), crewai)


@dataclass(frozen=True)
class Crew:
    """A CrewAI project: `classic` (a `@CrewBase` class in `src/<pkg>/crew.py`), `json` (a crew
    defined in `crew.jsonc`), or a `flow`. `home` is where the memory file goes: beside `crew.py`,
    beside the JSON definition, or the root for a flow."""

    kind: Literal["classic", "json", "flow"]
    home: Path


_CREW_BASE = re.compile(r"^\s*@CrewBase\b", re.M)


def crew(root: Path) -> Crew | None:
    """The CrewAI crew at `root`, from `[tool.crewai]` and the files it names; None when the
    project is not a CrewAI one."""
    table = pyproject(root).crewai
    if table.get("type") == "flow":
        return Crew("flow", root)
    if table.get("definition"):
        return Crew("json", (root / table["definition"]).parent)
    if table or declares(root, "crewai"):
        home = _crew_package(root)
        if home is not None:
            return Crew("classic", home)
    return None


def _crew_package(root: Path) -> Path | None:
    """The package whose `crew.py` holds a `@CrewBase` class: the project's own first, else the
    only one under `src/`."""
    name = pyproject(root).name.replace("-", "_")
    candidates = [root / "src" / name] if name else []
    candidates += sorted(p.parent for p in root.glob("src/*/crew.py"))
    for home in dict.fromkeys(candidates):
        try:
            if _CREW_BASE.search((home / "crew.py").read_text(errors="ignore")):
                return home
        except OSError:
            continue
    return None


def graphs(root: Path) -> dict[str, Path]:
    """Each graph `langgraph.json` names, and the directory its file is in. A graph is a
    `"./app/graph.py:graph"` string, or an object with that as its `path`."""
    try:
        config: object = json.loads((root / "langgraph.json").read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(config, dict):
        return {}
    named: object = cast("dict[str, Any]", config).get("graphs")
    if not isinstance(named, dict):
        return {}
    found: dict[str, Path] = {}
    for name, spec in cast("dict[str, Any]", named).items():
        where: object = cast("dict[str, Any]", spec).get("path") if isinstance(spec, dict) else spec
        if isinstance(where, str) and ":" in where:
            found[name] = (root / where.split(":", 1)[0]).parent.resolve()
    return found


def target_dir(root: Path, graph: Path | None = None) -> Path:
    """Where generated code goes: beside the chosen graph, else in the project's own package
    (`src/<name>/`, the one package under `src/`, or `app/`), else the root."""
    if graph is not None:
        return graph
    name = pyproject(root).name.replace("-", "_")
    if name and (root / "src" / name).is_dir():
        return root / "src" / name
    packages = sorted(p.parent for p in root.glob("src/*/__init__.py"))
    if len(packages) == 1:
        return packages[0]
    if (root / "app").is_dir():
        return root / "app"
    return root


# Directories that hold other people's code, never the project's own.
_SKIPPED = {".venv", "venv", "env", ".git", "node_modules", "site-packages", "__pycache__", ".tox"}
# What each framework's package is imported as, and the distributions that declare it: a project
# may depend on `pydantic-ai` or on `pydantic-ai-slim`, which it brings.
_IMPORTED_AS = {
    "langgraph": "langgraph",
    "openai-agents": "agents",
    "langchain": "langchain",
    "google-adk": "google.adk",
    "pydantic-ai": "pydantic_ai",
    "llama-index": "llama_index",
    "agno": "agno",
    "strands": "strands",
    "agent-framework": "agent_framework",
}
_DECLARED_AS = {
    "pydantic-ai": ("pydantic-ai", "pydantic-ai-slim"),
    "llama-index": ("llama-index", "llama-index-core"),
    "strands": ("strands-agents",),
    "agent-framework": ("agent-framework", "agent-framework-core"),
}


def uses(root: Path, framework: str) -> bool:
    """Whether the project depends on the framework or imports it anywhere of its own. An
    import of `agents` in a project with an `agents` package of its own is its own."""
    if any(declares(root, name) for name in _DECLARED_AS.get(framework, (framework,))):
        return True
    if framework == "langgraph" and (root / "langgraph.json").exists():
        return True
    if framework == "openai-agents" and shadows_agents(root):
        return False
    imports = _imports(framework)
    return any(imports.search(text) for _, text in _texts(root))


def _imports(framework: str) -> re.Pattern[str]:
    """An import of the framework's package, or of a module in it."""
    return re.compile(rf"^\s*(from|import)\s+{re.escape(_IMPORTED_AS[framework])}\b", re.M)


def shadows_agents(root: Path) -> bool:
    """Whether the project has a top-level `agents` package of its own, which the OpenAI
    Agents SDK - imported as `agents` too - would clash with."""
    return any((root / where).exists() for where in ("agents", "agents.py", "src/agents"))


# What builds each framework's agent - the code memory is wired in beside - and how that is
# named to the developer.
_BUILDS = {
    "openai-agents": re.compile(r"\bAgent\s*[\[(]"),
    "langchain": re.compile(r"\bcreate_agent\s*\("),
    "google-adk": re.compile(r"\b(?:Llm)?Agent\s*\("),
    "pydantic-ai": re.compile(r"\bAgent\s*[\[(]"),
    "llama-index": re.compile(
        r"\b(?:FunctionAgent|ReActAgent|CodeActAgent|AgentWorkflow)\s*\(|Memory\.from_defaults\("
    ),
    "agno": re.compile(r"\bAgent\s*\("),
    "strands": re.compile(r"\bAgent\s*\("),
    "agent-framework": re.compile(r"\b(?:Chat)?Agent\s*\(|\.as_agent\s*\("),
}
BUILT = {
    "openai-agents": "an Agent",
    "langchain": "an agent with create_agent",
    "google-adk": "an agent",
    "pydantic-ai": "an Agent",
    "llama-index": "an agent or a Memory",
    "agno": "an Agent",
    "strands": "an Agent",
    "agent-framework": "an Agent",
}


def agent_dirs(root: Path, framework: str = "openai-agents") -> list[Path]:
    """The directories of the project's files that import the framework and build its agent,
    in order. A memory file this CLI wrote is not one, though its docstring shows an
    `Agent(...)`."""
    imports, builds = _imports(framework), _BUILDS[framework]
    found = {
        path.parent
        for path, text in _texts(root)
        if "Generated by `alexein-cli init" not in text[:2000]
        and imports.search(text)
        and builds.search(text)
    }
    return sorted(found)


def _texts(root: Path, limit: int = 2000) -> Iterator[tuple[Path, str]]:
    """The project's own Python files and their text, the first `limit` of them."""
    for n, path in enumerate(sources(root)):
        if n >= limit:
            return
        try:
            yield path, path.read_text(errors="ignore")
        except OSError:
            continue


def sources(root: Path) -> Iterator[Path]:
    """The project's own Python files, never walking into an environment or a dependency."""
    for directory, subdirectories, files in os.walk(root):
        subdirectories[:] = [d for d in subdirectories if d not in _SKIPPED]
        yield from (Path(directory, f) for f in files if f.endswith(".py"))


def environment(root: Path) -> Path | None:
    """The project's own virtual environment's site-packages, if it has one beside it."""
    for name in (".venv", "venv"):
        found = sorted((root / name).glob("lib/python*/site-packages"))
        found += [root / name / "Lib" / "site-packages"]
        for packages in found:
            if packages.is_dir():
                return packages
    return None


def interpreter(root: Path) -> Path | None:
    """The Python of the project's own virtual environment, if it has one beside it."""
    for name in (".venv", "venv"):
        for python in ("bin/python", "Scripts/python.exe"):
            if (root / name / python).exists():
                return root / name / python
    return None


def installed(site: Path, package: str) -> str | None:
    """The version of `package` installed in `site`, from its dist-info directory."""
    wanted = re.sub(r"[-_.]+", "_", package).lower()
    for info in site.glob("*.dist-info"):
        name, _, version = info.name.removesuffix(".dist-info").rpartition("-")
        if re.sub(r"[-_.]+", "_", name).lower() == wanted:
            return version
    return None


def older(version: str, minimum: str) -> bool:
    """Whether `version` is below `minimum`, by their leading numbers (`0.6.2` < `1.0`)."""

    def numbers(text: str) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", text.split("+")[0])[:3])

    return numbers(version) < numbers(minimum)


def installer(root: Path, packages: list[str]) -> Installer:
    """How to add `packages` here: the project's own tool where its lock file or config says
    which, else uv where it is installed, else pip."""
    tools = pyproject(root).tools
    has_pyproject = (root / "pyproject.toml").exists()
    for tool, lock in (("uv", "uv.lock"), ("poetry", "poetry.lock"), ("pdm", "pdm.lock")):
        if (root / lock).exists() or tool in tools:
            command = [tool, "add", *packages]
            return Installer(tool, command, shlex.join(command))
    pip = shlex.join(["pip", "install", *packages])
    if not has_pyproject and (root / "requirements.txt").exists():
        return Installer("pip", None, pip, root / "requirements.txt")
    if has_pyproject and shutil.which("uv"):
        command = ["uv", "add", *packages]
        return Installer("uv", command, shlex.join(command))
    return Installer("pip", None, pip)


def declares(root: Path, package: str, extra: str | None = None) -> bool:
    """Whether the project already depends on `package` by that exact name (`langchain`, not
    `langchain-core`) - and, given `extra`, with that extra (`alexein[langgraph]`): a quoted
    requirement in `pyproject.toml` (`"langchain>=1"`), a Poetry table line (`langchain =
    "^1"`, or `{extras = ["langgraph"], ...}`), or a line of a `requirements*.txt`. Never
    prose: a description that says "LangGraph" is not a dependency on it."""
    name = re.escape(package)
    extras = r"(\[[^\]]*\])?"
    quoted = re.compile(rf"""["']\s*{name}\s*{extras}\s*[<>=!~;@"']""", re.IGNORECASE)
    table = re.compile(rf"^\s*{name}\s*=(.*)$", re.IGNORECASE | re.M)
    listed = re.compile(rf"^\s*{name}\s*{extras}\s*(?:[<>=!~;@]|$)", re.IGNORECASE | re.M)
    found: list[str] = []
    try:
        text = (root / "pyproject.toml").read_text()
        found += [m.group(1) or "" for m in quoted.finditer(text)]
        found += [m.group(1) for m in table.finditer(text)]
    except OSError:
        pass
    for path in root.glob("requirements*.txt"):
        try:
            found += [m.group(1) or "" for m in listed.finditer(path.read_text())]
        except OSError:
            continue
    if extra is None:
        return bool(found)
    wanted = _normal(extra)
    return any(wanted in {_normal(e) for e in re.findall(r"[\w.-]+", f)} for f in found)


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()
