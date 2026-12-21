"""`alexein-cli connect`: Alexein AI's memory server added to the AI tools on this computer -
Claude Code, Grok Build (formerly Cursor), VS Code, GitHub Copilot CLI, Codex, Gemini CLI,
Antigravity, Devin Desktop, OpenCode, OpenClaw, Grok Build terminal, Kiro, Zed, Cline, Muse
Code, Amp, Factory Droid, Kilo Code, Junie and Qwen Code - so each searches the person's memory
and saves what it learns.
The same as `@alexein/cli connect`, tool for tool, so a Python developer needs no Node for it,
except Codex's hooks: `@alexein/cli` adds those, with its Node script, and here Codex gets the
memory server and the memory skill. Both read Codex alike, and `--remove` here takes out the hooks
`@alexein/cli` added too.

Each tool is told through its own command where it has one (`claude mcp add`, `code --add-mcp`),
so it writes its own settings; the others (Grok Build, Zed, Muse Code, Amp, Kilo Code, Junie, and
Devin Desktop and Kiro without their CLIs) have their file edited, the `alexein` entry alone,
after a copy of the file is kept. A file that may hold comments is edited in its text, so they
stay. Where a tool has an Alexein
AI plugin, the plugin goes in instead: the same server, and the guidance on when to search and
save. Nothing is replaced that is already there, short of `--force`; but where Alexein's plugin
is there, running `connect` again updates it with the tool's own command, and the memory skill
`connect` put in place is replaced by the one this version ships. Where the tool documents an
opt-in to update a plugin by itself, it is turned on.

`--remove` takes out what this adds - the plugin, the `alexein` server, or its entry in a file -
through the tool's own command where it has one, and leaves anything else named for Alexein.

The tools sign in to Alexein themselves, so no key is written anywhere. `--key` is for where
nobody is there to sign in: then each gets the key in a header, and no plugin.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

from alexein_cli._version import __version__
from alexein_cli.jsonc import drop_in, read_jsonc, set_in
from alexein_cli.ui import Console

URL = "https://api.alexein.ai/v1/mcp"
# The server's name in every tool. A plugin's server is named by the plugin.
NAME = "alexein"
DOCS = "https://docs.alexein.ai/mcp"

Step = tuple[str, list[str]]


@dataclass(frozen=True)
class Ran:
    """A command run quietly: its exit code and what it printed."""

    code: int
    out: str


class Host(Protocol):
    """What `connect` needs of the computer: a test hands in one over a scratch home."""

    @property
    def home(self) -> Path: ...

    @property
    def platform(self) -> str: ...

    @property
    def env(self) -> Mapping[str, str]: ...

    def has(self, command: str) -> bool:
        """Whether a command is on PATH."""
        ...

    def run(self, command: str, args: Sequence[str]) -> Ran:
        """A command run quietly."""
        ...

    def attach(self, command: str, args: Sequence[str]) -> int:
        """A command run in the terminal, for a sign-in that opens the browser."""
        ...


class LocalHost:
    """This computer."""

    def __init__(self) -> None:
        self.home = Path.home()
        self.platform = sys.platform
        self.env: Mapping[str, str] = os.environ

    def has(self, command: str) -> bool:
        return shutil.which(command) is not None

    def run(self, command: str, args: Sequence[str]) -> Ran:
        try:
            done = subprocess.run(
                _spawned(command, args),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            return Ran(1, str(error))
        return Ran(done.returncode, f"{done.stdout or ''}{done.stderr or ''}")

    def attach(self, command: str, args: Sequence[str]) -> int:
        try:
            return subprocess.run(_spawned(command, args), check=False).returncode
        except (OSError, ValueError):
            return 1


def _spawned(command: str, args: Sequence[str]) -> str | list[str]:
    """A command as it is spawned here, by its path on PATH."""
    file = shutil.which(command) or command
    if sys.platform != "win32":
        return [file, *args]
    return windows_command(file, args, os.environ.get("COMSPEC", "cmd.exe"))


def windows_command(file: str, args: Sequence[str], comspec: str = "cmd.exe") -> str | list[str]:
    """How Windows runs `file` with `args`: an `.exe` as it is, each argument quoted as
    `subprocess` quotes it; a `.cmd` or `.bat` (npm's shims) through cmd.exe, as one line, each
    argument in double quotes, a quote in it doubled and `%` kept from expanding, so a header or
    a JSON argument arrives whole - as `@alexein/cli` does, after cross-spawn and Rust."""
    if not re.search(r"\.(cmd|bat)$", file, re.IGNORECASE):
        return [file, *args]

    def plain(text: str) -> str:
        if re.search(r"[\r\n]", text):
            raise ValueError("a command for cmd.exe cannot hold a line break")
        return text.replace("%", "%%cd:~,%")

    def quoted(arg: str) -> str:
        doubled = re.sub(r'(\\*)"', r'\1\1""', arg)
        return plain('"' + re.sub(r"(\\+)$", r"\1\1", doubled) + '"')

    line = " ".join([f'"{plain(file)}"', *(quoted(a) for a in args)])
    return f'{comspec} /d /e:on /v:off /s /c "{line}"'


@dataclass(frozen=True)
class ConnectOptions:
    only: list[str] = field(default_factory=list[str])
    key: str | None = None
    plugins: bool = True
    force: bool = False
    listing: bool = False
    dry_run: bool = False
    # Take out what `connect` added, instead of adding it.
    remove: bool = False
    # With `listing`: the same, as JSON.
    as_json: bool = False
    # The memory server's address, when it is not Alexein's (`ALEXEIN_MCP_URL`).
    url: str | None = None


def _at(o: ConnectOptions) -> str:
    """The address the servers `connect` adds are given."""
    return o.url or URL


@dataclass(frozen=True)
class Plan:
    """What a tool is told, in one of the ways a `Client` knows."""

    how: str
    steps: list[Step]
    # Run in the terminal when there is one, for what the tool asks the person to review.
    attach: bool = False
    # What is added instead when the steps fail: the server alone, when a plugin did not install.
    fallback: Plan | None = None
    # Said after why the steps failed, where there is no fallback: what to do instead.
    hint: str | None = None
    # The settings file, and the marketplace in it, whose entry gets `autoUpdate` once the steps
    # succeed, so later releases of the plugin arrive by themselves.
    auto_update: tuple[Path, str] | None = None


# Said when a plugin does not install and nothing is added in its place.
NO_PLUGIN = "run connect again with --no-plugin to add the server alone"


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    # Whether it is on this computer.
    found: Callable[[Host], bool]
    # Whether Alexein is in it already, under any name.
    present: Callable[[Host], bool]
    # The commands that add it: with the plugin when there is one and plugins are on.
    plan: Callable[[Host, ConnectOptions], Plan | None]
    # Where the person signs in, when not from the terminal: as said, or for these options.
    sign_in: str | Callable[[ConnectOptions], str]
    # Edits a settings file instead of running a command.
    write: Callable[[Host, ConnectOptions], Path] | None = None
    # The commands that take out what `plan` added, of what is here; None when none is.
    removal: Callable[[Host], Plan | None] | None = None
    # Takes the `alexein` entry out of a settings file; None when it has none by that name.
    unwrite: Callable[[Host], Path | None] | None = None
    # Why it cannot be added here (a version too old), or None.
    refused: Callable[[Host], str | None] | None = None
    # A sign-in run from the terminal, when the tool has one for what `plan` added.
    login: Callable[[ConnectOptions], Step | None] | None = None
    # The settings file `write` edits, for `--dry-run` to name.
    file: Callable[[Host], Path] | None = None
    # Other ids connect takes for it, named after it: an older one, kept working.
    aliases: tuple[str, ...] = ()
    # Files put in place, or taken out, before `plan` runs, or after `write` has edited the
    # settings (Muse Code's skill); what it changed.
    install: Callable[[Host, ConnectOptions], Path | None] | None = None
    # What `install` would change, for `--dry-run` to say; None for nothing.
    installs: Callable[[Host, ConnectOptions], str | None] | None = None
    # Files taken out after `removal` or `unwrite` runs; what it changed, or None for nothing.
    uninstall: Callable[[Host], Path | str | None] | None = None
    # What `uninstall` takes out, for `--dry-run` to say.
    uninstalls: str | None = None
    # Whether some of what `plan` adds is here, though not all (`@alexein/cli`'s Codex hooks
    # without their server): `--remove` takes it out.
    partly: Callable[[Host], bool] | None = None
    # Why `connect` adds nothing here though nothing failed (Alexein's plugin is there already,
    # which it would double), or None.
    kept: Callable[[Host, ConnectOptions], str | None] | None = None
    # What `--remove` leaves of Alexein, said after it (a plugin it did not install), or None.
    leaves: Callable[[Host], str | None] | None = None
    # What says where its `alexein` server points: its entry, or the tool's listing. With
    # ALEXEIN_MCP_URL, Alexein counts as there only where this holds that address.
    where: Callable[[Host], str] | None = None
    # The file the tool's own command writes a key into: made readable by its owner alone after.
    key_file: Callable[[Host], Path] | None = None
    # Where its own page says how to add a key by hand, when `plan` adds nothing with one.
    key_docs: str | None = None
    # Where Alexein is there already: what `connect` runs again to bring it up to date (the
    # plugin's own update; or no steps, for the files `install` puts in place), or, where the
    # tool has no command that updates a plugin, what to do by hand. None for nothing to update.
    update: Callable[[Host, ConnectOptions], Plan | str | None] | None = None

    def signs_in(self, o: ConnectOptions) -> str:
        return self.sign_in(o) if callable(self.sign_in) else self.sign_in


def headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}", "X-Alexein-User": "me"}


def header_flags(flag: str, key: str | None) -> list[str]:
    return [part for k, v in headers(key).items() for part in (flag, f"{k}: {v}")] if key else []


def mentions(out: str) -> bool:
    return re.search(r"\balexein(-ai)?\b", out, re.IGNORECASE) is not None


def commands(steps: list[Step]) -> str:
    """What steps run, by each command's first words: `claude plugin uninstall`."""
    return ", ".join(" ".join([command, *args[:2]]) for command, args in steps)


def read_settings(path: Path) -> dict[str, Any] | None:
    """A JSON settings file, or `{}` when it is not there; None when it is not a JSON object."""
    if not path.exists():
        return {}
    try:
        return _as_settings(_read(path))
    except OSError:
        return None


def _as_settings(text: str) -> dict[str, Any] | None:
    """A JSON file's text as an object; None when it is not one."""
    try:
        parsed: object = json.loads(text)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _read(path: Path) -> str:
    """A settings file's text, as UTF-8, its line endings as they are."""
    with path.open(encoding="utf-8", newline="") as file:
        return file.read()


def keep_copy(path: Path) -> None:
    """A copy of a settings file kept beside it before it is changed, with its mode: the first
    one, which holds the file as the person had it, is never replaced by a later run's."""
    if not Path(f"{path}.bak").exists():
        shutil.copy(path, f"{path}.bak")


# How long a run waits for another to finish with a file, and when a lock left behind (by a run
# that was killed) no longer counts, in seconds.
LOCK_WAIT = 10.0
LOCK_STALE = 30.0


@contextmanager
def _locked(path: Path) -> Generator[None]:
    """This run alone holds `path` while it is in this: a lock file beside it, made only where
    none is, which `@alexein/cli` takes by the same name. Two runs at once - this CLI's, the
    other's, or both - each read the file only once the other has written it."""
    lock = Path(f"{path}.alexein-lock")
    until = time.monotonic() + LOCK_WAIT
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            break
        except FileExistsError:
            pass
        try:
            if time.time() - lock.stat().st_mtime > LOCK_STALE:
                lock.unlink(missing_ok=True)
        except OSError:
            pass  # Gone already: try again.
        if time.monotonic() > until:
            raise ValueError(f"{path} is being changed by another run; try again")
        time.sleep(0.02)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _resolved(path: Path) -> Path:
    """The file `path` stands for: what a symlink points to, followed even where that is not
    there yet (a dotfiles link made before its file), so the link stays and its target gets the
    text."""
    at = path
    for _ in range(40):
        if not at.is_symlink():
            break
        link = Path(os.readlink(at))
        at = link if link.is_absolute() else at.parent / link
    return Path(os.path.realpath(at)) if at.exists() else at


def _write_in_place(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        file.write(text)


def _replace(path: Path, text: str, mode: int, fresh: bool) -> None:
    """`text` put in place of `path` whole, as UTF-8 with the line endings it holds: written
    beside it, then renamed over it, so nobody ever reads it half-written."""
    temp = path.parent / f".{path.name}.{secrets.token_hex(6)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    descriptor = os.open(temp, flags, mode)
    try:
        with open(descriptor, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        # A file that was there keeps its own mode, whatever the umask would make of it.
        if not fresh:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def update(
    path: Path,
    change: Callable[[str | None], str | None],
    *,
    secret: bool = False,
    copy: bool = True,
) -> bool:
    """The file at `path` changed by `change`, which gets its text (None when it is not there)
    and gives the text it should hold, or None to leave it: read and written under its lock, and
    replaced whole, so a run at the same time neither reads it half-written nor writes over what
    this one changed. A symlink stays one: what it points to is changed. A file there keeps its
    own mode, and one it makes gets 0644; a key (`secret`) makes either 0600. A copy is kept
    first (`copy`). Whether it changed."""
    target = _resolved(path)
    if not target.parent.exists():
        if change(None) is None:
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
    with _locked(target):
        there = target.exists()
        before = _read(target) if there else None
        after = change(before)
        if after is None or after == before:
            if secret and there:
                os.chmod(target, 0o600)
            return False
        if there:
            if not os.access(target, os.W_OK):
                raise ValueError(f"{path} is read-only; change it by hand")
            if copy:
                keep_copy(path)
        mode = 0o600 if secret else (target.stat().st_mode & 0o7777 if there else 0o644)
        # A file with another name (a hard link, as some dotfiles managers make) is written where
        # it is, under the lock, so every name keeps it: a rename would leave the others the old
        # text.
        if there and target.stat().st_nlink > 1:
            _write_in_place(target, after)
            os.chmod(target, mode)
        else:
            _replace(target, after, mode, not there)
        return True


def _roaming(host: Host) -> Path:
    return Path(host.env.get("APPDATA") or host.home / "AppData" / "Roaming")


def vscode_settings(host: Host) -> Path:
    if host.platform == "darwin":
        return host.home / "Library" / "Application Support" / "Code" / "User" / "mcp.json"
    if host.platform == "win32":
        return _roaming(host) / "Code" / "User" / "mcp.json"
    return host.home / ".config" / "Code" / "User" / "mcp.json"


def devin_settings(host: Host) -> Path:
    if host.platform == "win32":
        return _roaming(host) / "devin" / "mcp_config.json"
    return host.home / ".config" / "devin" / "mcp_config.json"


def cursor_settings(host: Host) -> Path:
    return host.home / ".cursor" / "mcp.json"


def _with_plugin(o: ConnectOptions) -> bool:
    return o.plugins and not o.key


def claude_settings(host: Host) -> Path:
    """Claude Code's user settings, where `claude plugin marketplace add` declares a marketplace
    under `extraKnownMarketplaces`."""
    return Path(host.env.get("CLAUDE_CONFIG_DIR") or host.home / ".claude") / "settings.json"


def copilot_settings(host: Host) -> Path:
    """Copilot CLI's user settings, which may hold comments."""
    return Path(host.env.get("COPILOT_HOME") or host.home / ".copilot") / "settings.json"


def _auto_updated(at: tuple[Path, str]) -> bool:
    """`autoUpdate: true` set on a marketplace's `extraKnownMarketplaces` entry, the opt-in Claude
    Code and Copilot CLI document for a marketplace the person added, so its plugins update at the
    start of a session. Only an entry that is there (the tool's `marketplace add` wrote it) and
    that the person has not set either way is changed. Whether it is on."""
    path, marketplace = at
    entry = commented_servers(path, ["extraKnownMarketplaces"]).get(marketplace)
    if not isinstance(entry, dict):
        return False
    if "autoUpdate" in entry:
        return entry["autoUpdate"] is True
    try:
        edit_commented(
            path,
            lambda text: set_in(text, ["extraKnownMarketplaces", marketplace, "autoUpdate"], True),
        )
    except (OSError, ValueError):
        # A file it cannot change: the plugin is in, and updates by hand.
        return False
    return True


def _claude_present(host: Host) -> bool:
    return (
        host.run("claude", ["mcp", "get", NAME]).code == 0
        or re.search(r"alexein@alexein", host.run("claude", ["plugin", "list"]).out) is not None
    )


def _claude_plan(host: Host, o: ConnectOptions) -> Plan:
    """The plugin, or the server alone where it does not install (no git, GitHub out of reach).
    A server at the user scope goes first: the plugin brings its own, and with --force Claude
    Code will not add a name it holds, so a new key could not take the old one's place."""
    before: list[Step] = []
    if re.search(r"Scope: User", host.run("claude", ["mcp", "get", NAME]).out):
        before.append(("claude", ["mcp", "remove", "--scope", "user", NAME]))
    add = ["mcp", "add", "--transport", "http", "--scope", "user"]
    # After the name and address: Claude Code's --header takes every value after it.
    server: Step = ("claude", [*add, NAME, _at(o), *header_flags("--header", o.key)])
    if _with_plugin(o):
        return Plan(
            "the Alexein AI plugin",
            [
                *before,
                ("claude", ["plugin", "marketplace", "add", "Alexein-AI/claude-plugins"]),
                ("claude", ["plugin", "install", "alexein@alexein"]),
            ],
            fallback=Plan("claude mcp add", [server]),
            auto_update=(claude_settings(host), "alexein"),
        )
    return Plan("claude mcp add", [*before, server])


def _claude_update(host: Host, o: ConnectOptions) -> Plan | None:
    """Its marketplace first: `plugin update` reads the catalog as it was last fetched."""
    if not _with_plugin(o) or not re.search(
        r"alexein@alexein", host.run("claude", ["plugin", "list"]).out
    ):
        return None
    return Plan(
        "the Alexein AI plugin",
        [
            ("claude", ["plugin", "marketplace", "update", "alexein"]),
            ("claude", ["plugin", "update", "alexein@alexein"]),
        ],
        auto_update=(claude_settings(host), "alexein"),
    )


def _claude_removal(host: Host) -> Plan | None:
    """The plugin, and the server at the user scope `plan` adds it at: never a project's own."""
    steps: list[Step] = []
    if re.search(r"alexein@alexein", host.run("claude", ["plugin", "list"]).out):
        steps.append(("claude", ["plugin", "uninstall", "alexein@alexein"]))
    if host.run("claude", ["mcp", "get", NAME]).code == 0:
        steps.append(("claude", ["mcp", "remove", "--scope", "user", NAME]))
    return Plan(commands(steps), steps) if steps else None


def _vscode_plan(_host: Host, o: ConnectOptions) -> Plan:
    server: dict[str, Any] = {"name": NAME, "type": "http", "url": _at(o)}
    if o.key:
        server["headers"] = headers(o.key)
    # Compact, as JSON.stringify writes it: the argument `code` reads.
    entry = json.dumps(server, separators=(",", ":"), ensure_ascii=False)
    return Plan("code --add-mcp", [("code", ["--add-mcp", entry])])


def _copilot_plan(host: Host, o: ConnectOptions) -> Plan:
    if _with_plugin(o):
        return Plan(
            "the Alexein AI plugin",
            [
                ("copilot", ["plugin", "marketplace", "add", "Alexein-AI/copilot-plugin"]),
                ("copilot", ["plugin", "install", "alexein-ai@alexein-ai"]),
            ],
            hint=NO_PLUGIN,
            auto_update=(copilot_settings(host), "alexein-ai"),
        )
    # After the name and address, as for Claude Code: --header takes every value after it.
    add = ["mcp", "add", "--transport", "http", NAME, _at(o), *header_flags("--header", o.key)]
    return Plan("copilot mcp add", [("copilot", add)])


def _copilot_update(host: Host, o: ConnectOptions) -> Plan | None:
    if not _with_plugin(o) or not mentions(host.run("copilot", ["plugin", "list"]).out):
        return None
    return Plan(
        "the Alexein AI plugin",
        [
            ("copilot", ["plugin", "marketplace", "update", "alexein-ai"]),
            ("copilot", ["plugin", "update", "alexein-ai@alexein-ai"]),
        ],
        auto_update=(copilot_settings(host), "alexein-ai"),
    )


def _copilot_removal(host: Host) -> Plan:
    """The plugin's server goes with the plugin: `mcp remove` refuses it."""
    if mentions(host.run("copilot", ["plugin", "list"]).out):
        uninstall = ["plugin", "uninstall", "alexein-ai@alexein-ai"]
        return Plan("copilot plugin uninstall", [("copilot", uninstall)])
    return Plan("copilot mcp remove", [("copilot", ["mcp", "remove", NAME])])


def _codex_plan(_host: Host, o: ConnectOptions) -> Plan | None:
    if o.key:
        return None
    return Plan("codex mcp add", [("codex", ["mcp", "add", NAME, "--url", _at(o)])])


def _gemini_plan(_host: Host, o: ConnectOptions) -> Plan:
    add = ["mcp", "add", "--transport", "http", "--scope", "user"]
    return Plan(
        "gemini mcp add", [("gemini", [*add, *header_flags("--header", o.key), NAME, _at(o)])]
    )


def _gemini_removal(_host: Host) -> Plan:
    """The user scope `plan` adds it at: without one, `gemini mcp remove` looks in the project's."""
    return Plan("gemini mcp remove", [("gemini", ["mcp", "remove", "--scope", "user", NAME])])


def _antigravity_plan(_host: Host, o: ConnectOptions) -> Plan:
    if _with_plugin(o):
        repository = "https://github.com/Alexein-AI/antigravity-plugin"
        install = [("agy", ["plugin", "install", repository])]
        return Plan("the Alexein AI plugin", install, hint=NO_PLUGIN)
    return Plan(
        "agy mcp add", [("agy", ["mcp", "add", *header_flags("--header", o.key), NAME, _at(o)])]
    )


def _antigravity_update(host: Host, o: ConnectOptions) -> str | None:
    """Its CLI documents no command that updates a plugin, nor reinstalling as the way to."""
    if _with_plugin(o) and mentions(host.run("agy", ["plugin", "list"]).out):
        return (
            "its CLI has no command that updates a plugin: run agy plugin uninstall alexein-ai, "
            "then connect again"
        )
    return None


def _antigravity_removal(host: Host) -> Plan | None:
    """The plugin, by its name. A server alone is taken out in Antigravity's settings: its CLI
    documents no command for that."""
    if mentions(host.run("agy", ["plugin", "list"]).out):
        return Plan("agy plugin uninstall", [("agy", ["plugin", "uninstall", "alexein-ai"])])
    return None


def _devin_removal(host: Host) -> Plan | None:
    """Its CLI where it has it, at the user scope `plan` adds it at: that writes the file
    `present` reads, which is edited instead without the CLI."""
    if host.has("devin") and NAME in commented_servers(devin_settings(host), ["mcpServers"]):
        return Plan("devin mcp remove", [("devin", ["mcp", "remove", "-s", "user", NAME])])
    return None


def _devin_plan(host: Host, o: ConnectOptions) -> Plan | None:
    if host.has("devin") and not o.key:
        return Plan("devin mcp add", [("devin", ["mcp", "add", NAME, _at(o), "-s", "user"])])
    return None


def opencode_settings(host: Host) -> Path:
    """OpenCode's global settings, which `opencode mcp add --global` writes and has no command to
    undo."""
    config = host.env.get("XDG_CONFIG_HOME") or str(host.home / ".config")
    return Path(config) / "opencode" / "opencode.json"


def _drop_opencode_server(host: Host) -> Path | None:
    """The `alexein` server taken out of OpenCode's settings, which may hold comments, in its
    version 2 place (`mcp.servers`) or its version 1 one (`mcp`), with a copy kept; None when it
    has none by that name."""
    path = opencode_settings(host)
    return drop_commented(path, ["mcp", "servers"]) or drop_commented(path, ["mcp"])


def _opencode_server(o: ConnectOptions) -> Plan:
    keyed = (
        [p for k, v in headers(o.key).items() for p in ("--header", f"{k}={v}")] if o.key else []
    )
    return Plan(
        "opencode mcp add",
        [("opencode", ["mcp", "add", "--global", "--url", _at(o), *keyed, NAME])],
    )


def _opencode_plan(_host: Host, o: ConnectOptions) -> Plan:
    if _with_plugin(o):
        plugin = [("opencode", ["plugin", "add", OPENCODE_PLUGIN])]
        return Plan("the Alexein AI plugin", plugin, fallback=_opencode_server(o))
    return _opencode_server(o)


def _opencode_install(host: Host, o: ConnectOptions) -> Path | None:
    """The server an earlier `connect` added goes first: the plugin brings its own, which signs
    in with its hooks. If the plugin does not install, the fallback adds the server again."""
    if _with_plugin(o) and _opencode_has_server(host):
        return _drop_opencode_server(host)
    return None


def _opencode_installs(host: Host, o: ConnectOptions) -> str | None:
    if _with_plugin(o) and _opencode_has_server(host):
        return "the alexein server connect added before taken out of its settings"
    return None


def _opencode_update(host: Host, o: ConnectOptions) -> Plan | None:
    if _with_plugin(o) and _opencode_plugged(host):
        return Plan("the Alexein AI plugin", [("opencode", ["plugin", "update", OPENCODE_PLUGIN])])
    return None


def _opencode_removal(host: Host) -> Plan | None:
    if _opencode_plugged(host):
        return Plan("opencode plugin remove", [("opencode", ["plugin", "remove", OPENCODE_PLUGIN])])
    return None


def _openclaw_server(o: ConnectOptions) -> Plan:
    """`mcp set` saves the definition as given, with no probe that would need the sign-in first."""
    entry: dict[str, Any] = {"url": _at(o), "transport": "streamable-http"}
    entry.update({"headers": headers(o.key)} if o.key else {"auth": "oauth"})
    return Plan(
        "openclaw mcp set",
        [("openclaw", ["mcp", "set", NAME, json.dumps(entry, separators=(",", ":"))])],
    )


def _openclaw_plan(host: Host, o: ConnectOptions) -> Plan:
    """The plugin's install asks the person to review its access to conversations, so it runs in
    the terminal where there is one. A server `connect` set before goes first: it would take the
    place of the plugin's."""
    if not _with_plugin(o):
        return _openclaw_server(o)
    steps: list[Step] = []
    if not _openclaw_plugged(host) and mentions(host.run("openclaw", ["mcp", "list"]).out):
        steps.append(("openclaw", ["mcp", "unset", NAME]))
    steps.append(("openclaw", ["plugins", "install", OPENCLAW_PLUGIN]))
    return Plan("the Alexein AI plugin", steps, attach=True, fallback=_openclaw_server(o))


def _openclaw_update(host: Host, o: ConnectOptions) -> Plan | None:
    """In the terminal where there is one, as the install: it asks to confirm a package that
    differs from what npm lists."""
    if _with_plugin(o) and _openclaw_plugged(host):
        update = [("openclaw", ["plugins", "update", NAME])]
        return Plan("the Alexein AI plugin", update, attach=True)
    return None


def _openclaw_removal(host: Host) -> Plan:
    if _openclaw_plugged(host):
        return Plan("openclaw plugins uninstall", [("openclaw", ["plugins", "uninstall", NAME])])
    return Plan("openclaw mcp unset", [("openclaw", ["mcp", "unset", NAME])])


# ------------------------------------------------------------------------ the memory skill --

SKILL_NAME = "alexein-memory"


def skill_path(host: Host) -> Path:
    """Where Codex and Muse Code find a skill of the person's own: one folder a skill."""
    return host.home / ".agents" / "skills" / SKILL_NAME / "SKILL.md"


def skill_text() -> str:
    """The memory skill as this package ships it (the Claude Code plugin's own, as
    `@alexein/cli` ships it), with the `name` Codex needs."""
    shipped = resources.files("alexein_cli").joinpath("memory-skill.md").read_text("utf-8")
    return re.sub(r"\A---\n", f"---\nname: {SKILL_NAME}\n", shipped, count=1)


def _ours_skill(text: str) -> bool:
    """A skill file `connect` wrote, and none of the person's own under that name."""
    return text.startswith(f"---\nname: {SKILL_NAME}\n") and (
        "Alexein is this person's own memory" in text
    )


def place_skill(host: Host, _o: ConnectOptions | None = None) -> Path:
    """The memory skill put where Codex and Muse Code find it, replaced when the shipped copy
    differs; a skill of the person's own under that name is left as it is."""
    target = skill_path(host)
    shipped = skill_text()
    update(
        target,
        lambda kept: shipped if kept is None or _ours_skill(kept) else None,
        copy=False,
    )
    return target


def drop_skill(host: Host, but: str) -> Path | None:
    """The memory skill taken out, when `connect` put it there and the other tool it went to
    (Codex or Muse Code; `but` is the one taken out) no longer has Alexein."""
    target = skill_path(host)
    if but == "codex":
        others = NAME in commented_servers(muse_settings(host), ["mcp_servers"])
    else:
        others = host.has("codex") and _codex_connected(codex_has(host))
    if others or not target.exists() or not _ours_skill(target.read_text("utf-8")):
        return None
    shutil.rmtree(target.parent, ignore_errors=True)
    return target.parent


# ----------------------------------------------------------------------------------- Codex --


def codex_hooks(host: Host) -> Path:
    """Codex's hooks file, where `@alexein/cli` puts Alexein's hooks."""
    return Path(host.env.get("CODEX_HOME") or host.home / ".codex") / "hooks.json"


def _ours(command: object) -> bool:
    """A hook command `@alexein/cli` wrote: one that runs Alexein's script, wherever it is kept.
    Both CLIs know Alexein's hooks by it, whichever of them wrote them."""
    return (
        isinstance(command, str)
        and re.search(r'alexein_hooks\.mjs"? run codex ', command) is not None
    )


def _hooks_of(group: Any) -> list[Any]:
    hooks = group.get("hooks") if isinstance(group, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return list(hooks) if isinstance(hooks, list) else []  # pyright: ignore[reportUnknownArgumentType]


def _command_of(hook: object) -> object:
    return hook.get("command") if isinstance(hook, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]


def _holds_ours(settings: dict[str, Any]) -> bool:
    """Whether a hooks file holds any of Alexein's hooks."""
    events = settings.get("hooks")
    if not isinstance(events, dict):
        return False
    return any(
        _ours(_command_of(hook))
        for groups in events.values()  # pyright: ignore[reportUnknownVariableType]
        if isinstance(groups, list)
        for group in groups  # pyright: ignore[reportUnknownVariableType]
        for hook in _hooks_of(group)
    )


def _others_hooks(settings: dict[str, Any]) -> dict[str, list[Any]]:
    """The groups under each event of a hooks file, with Alexein's taken out: as `@alexein/cli`
    takes them out."""
    events = settings.get("hooks")
    kept: dict[str, list[Any]] = {}
    if not isinstance(events, dict):
        return kept
    for event, groups in events.items():  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(groups, list):
            continue
        left: list[Any] = []
        for group in groups:  # pyright: ignore[reportUnknownVariableType]
            hooks = [h for h in _hooks_of(group) if not _ours(_command_of(h))]
            if hooks:
                base: dict[str, Any] = dict(group) if isinstance(group, dict) else {}  # pyright: ignore[reportUnknownArgumentType]
                left.append({**base, "hooks": hooks})
        if left:
            kept[str(event)] = left  # pyright: ignore[reportUnknownArgumentType]
    return kept


def has_codex_hooks(host: Host) -> bool:
    return _holds_ours(read_settings(codex_hooks(host)) or {})


def drop_codex_hooks(host: Host) -> Path | None:
    """Alexein's hooks, as `@alexein/cli` added them, taken out of Codex's hooks file, with a
    copy; None when it has none. It is read again after: `--remove` never says the hooks went
    while any are left."""
    path = codex_hooks(host)
    if not path.exists():
        return None

    def change(text: str | None) -> str | None:
        settings = _as_settings(text or "")
        if settings is None:
            raise ValueError(f"{path} is not valid JSON; take Alexein's hooks out by hand")
        if not _holds_ours(settings):
            return None
        kept = {**settings, "hooks": _others_hooks(settings)}
        return json.dumps(kept, indent=2, ensure_ascii=False) + "\n"

    changed = update(path, change)
    if has_codex_hooks(host):
        raise ValueError(f"Alexein's hooks are still in {path}; take them out by hand")
    return path if changed else None


@dataclass(frozen=True)
class CodexHas:
    """What Codex holds of Alexein, read the same way by `@alexein/cli`: the Alexein AI plugin,
    whose server `codex mcp list` names `alexein-ai`; the `alexein` server `connect` adds; and the
    hooks `@alexein/cli` adds beside it."""

    plugin: bool
    server: bool
    hooks: bool


def codex_has(host: Host) -> CodexHas:
    listed = host.run("codex", ["mcp", "list"]).out
    return CodexHas(
        # Named `alexein-ai`, maybe after the plugin's own prefix; not `alexein-ai-dev`, a server
        # of the person's own.
        plugin=re.search(r"^\s*(?:\S*[:@/])?alexein-ai(\s|$)", listed, re.MULTILINE) is not None,
        server=re.search(r"^\s*alexein(\s|$)", listed, re.MULTILINE) is not None,
        hooks=has_codex_hooks(host),
    )


def _codex_connected(has: CodexHas) -> bool:
    """Whether Codex has Alexein as `connect` adds it, by either CLI: its server or its hooks."""
    return has.server or has.hooks


# Why `connect` adds nothing to Codex: the plugin is there, which `connect` would only double.
CODEX_PLUGIN = (
    "has the Alexein AI plugin, which connect adds nothing beside (connect codex --remove "
    "takes out what connect added before, and keeps the plugin)"
)


def _codex_removal(host: Host) -> Plan | None:
    if codex_has(host).server:
        return Plan("codex mcp remove", [("codex", ["mcp", "remove", NAME])])
    return None


def _codex_uninstall(host: Host) -> str | None:
    """The hooks `@alexein/cli` added, and the memory skill."""
    taken = [str(p) for p in (drop_codex_hooks(host), drop_skill(host, "codex")) if p]
    return ", ".join(taken) or None


# ----------------------------------------------------------------------- OpenCode, OpenClaw --

# The plugins `connect` installs where plugins are on and no key is given.
OPENCODE_PLUGIN = "@alexein/opencode"
OPENCLAW_PLUGIN = "npm:@alexein/openclaw"


def _opencode_has_server(host: Host) -> bool:
    """Whether OpenCode's settings hold the `alexein` server, in its version 2 or 1 place."""
    path = opencode_settings(host)
    return NAME in commented_servers(path, ["mcp", "servers"]) or NAME in commented_servers(
        path, ["mcp"]
    )


def _opencode_plugged(host: Host) -> bool:
    return mentions(host.run("opencode", ["plugin", "list"]).out)


def _openclaw_plugged(host: Host) -> bool:
    """Whether OpenClaw has Alexein's plugin loaded."""
    return host.run("openclaw", ["plugins", "inspect", NAME]).code == 0


def _entry(o: ConnectOptions, **fields: str) -> dict[str, Any]:
    return {"url": _at(o), **fields, **({"headers": headers(o.key)} if o.key else {})}


# ----------------------------------------------------- settings files that may hold comments --


def read_commented(path: Path) -> dict[str, Any] | None:
    """A settings file that may hold comments; `{}` when it is not there, None when it cannot be
    read."""
    if not path.exists():
        return {}
    try:
        parsed = read_jsonc(_read(path))
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None  # pyright: ignore[reportUnknownVariableType]


def commented_servers(path: Path, field: Sequence[str]) -> dict[str, Any]:
    """The servers under `field` (a path of keys) in a settings file that may hold comments."""
    value: Any = read_commented(path)
    for key in field:
        value = value.get(key) if isinstance(value, dict) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return dict(value) if isinstance(value, dict) else {}  # pyright: ignore[reportUnknownArgumentType]


def has_commented(path: Path, field: Sequence[str]) -> bool:
    return any(mentions(name) for name in commented_servers(path, field))


def edit_commented(
    path: Path, edit: Callable[[str], str | None], secret: bool = False
) -> Path | None:
    """A settings file changed by `edit`, in its text, so its comments and layout stay; a copy
    kept. None when `edit` had nothing to change."""
    found = True

    def change(text: str | None) -> str | None:
        nonlocal found
        try:
            changed = edit(text or "")
        except ValueError as error:
            raise ValueError(f"{path}: {error}; change it by hand") from error
        found = changed is not None
        return changed

    update(path, change, secret=secret)
    return path if found else None


def set_commented(
    path: Path, field: Sequence[str], entry: dict[str, Any], o: ConnectOptions
) -> Path:
    """`entry` set as `NAME` under `field`, everything else in the file as it was, and a copy."""
    done = edit_commented(path, lambda text: set_in(text, [*field, NAME], entry), bool(o.key))
    assert done is not None
    return done


def _entry_of(path: Path, field: Sequence[str]) -> str:
    """The `alexein` entry under `field`, as JSON; "" when there is none."""
    entry = commented_servers(path, field).get(NAME)
    return "" if entry is None else json.dumps(entry, separators=(",", ":"))


def drop_commented(path: Path, field: Sequence[str]) -> Path | None:
    """`NAME` taken out from under `field`, with a copy kept; None when it has none by that name."""
    if not path.exists():
        return None
    return edit_commented(path, lambda text: drop_in(text, [*field, NAME]))


def _config_home(host: Host) -> Path:
    return Path(host.env.get("XDG_CONFIG_HOME") or host.home / ".config")


def zed_settings(host: Host) -> Path:
    """Zed's settings: `~/.config/zed` on macOS and Linux (XDG_CONFIG_HOME on Linux),
    `%APPDATA%\\Zed` on Windows."""
    if host.platform == "win32":
        return _roaming(host) / "Zed" / "settings.json"
    base = _config_home(host) if host.platform.startswith("linux") else host.home / ".config"
    return base / "zed" / "settings.json"


def muse_settings(host: Host) -> Path:
    """Muse Code's user settings, in XDG_CONFIG_HOME when it is set."""
    return _config_home(host) / "muse" / "settings.json"


def amp_settings(host: Host) -> Path:
    return host.home / ".config" / "amp" / "settings.json"


def kiro_settings(host: Host) -> Path:
    return host.home / ".kiro" / "settings" / "mcp.json"


def junie_settings(host: Host) -> Path:
    return host.home / ".junie" / "mcp" / "mcp.json"


def qwen_settings(host: Host) -> Path:
    return host.home / ".qwen" / "settings.json"


def cline_settings(host: Host) -> Path:
    given = host.env.get("CLINE_MCP_SETTINGS_PATH")
    if given:
        return Path(given)
    return host.home / ".cline" / "data" / "settings" / "cline_mcp_settings.json"


def kilo_settings(host: Host) -> Path:
    """Kilo's global settings: `kilo.jsonc`, or `kilo.json` where that is the one there."""
    folder = _config_home(host) / "kilo"
    if not (folder / "kilo.jsonc").exists() and (folder / "kilo.json").exists():
        return folder / "kilo.json"
    return folder / "kilo.jsonc"


def _keyed(o: ConnectOptions) -> dict[str, Any]:
    return {"headers": headers(o.key)} if o.key else {}


# Grok Build's terminal app runs the Claude Code plugin as it is.
GROK_PLUGIN = "Alexein-AI/claude-plugins#plugins/alexein"


def _grok_server(o: ConnectOptions) -> Plan:
    add = ["mcp", "add", "--transport", "http", NAME, _at(o), *header_flags("--header", o.key)]
    return Plan("grok mcp add", [("grok", add)])


def _grok_plan(host: Host, o: ConnectOptions) -> Plan:
    """A server `connect` added before goes first: the plugin brings its own, by the same name.
    The install asks to trust the plugin's hooks, which `--trust` answers, so it runs where nobody
    is there to answer; the line it adds says so."""
    if not _with_plugin(o):
        return _grok_server(o)
    steps: list[Step] = []
    if mentions(host.run("grok", ["mcp", "list"]).out):
        steps.append(("grok", ["mcp", "remove", NAME]))
    steps.append(("grok", ["plugin", "install", "--trust", GROK_PLUGIN]))
    how = "the Alexein AI plugin, its hooks trusted with --trust"
    return Plan(how, steps, fallback=_grok_server(o))


def _grok_update(host: Host, o: ConnectOptions) -> Plan | None:
    """With no fallback: Grok refuses to install it twice, and a failed update leaves it in
    place."""
    if _with_plugin(o) and mentions(host.run("grok", ["plugin", "list"]).out):
        return Plan("the Alexein AI plugin", [("grok", ["plugin", "update", NAME])])
    return None


def _grok_removal(host: Host) -> Plan:
    if mentions(host.run("grok", ["plugin", "list"]).out):
        return Plan("grok plugin uninstall", [("grok", ["plugin", "uninstall", NAME])])
    return Plan("grok mcp remove", [("grok", ["mcp", "remove", NAME])])


def _kiro_listed(host: Host) -> bool:
    """Kiro's servers, by its CLI when it has it: it knows where its global settings are."""
    return host.has("kiro-cli") and mentions(host.run("kiro-cli", ["mcp", "list", "global"]).out)


def _kiro_plan(host: Host, o: ConnectOptions) -> Plan | None:
    """Its CLI where it has it, at the global scope; the IDE alone, or a key (which `kiro-cli mcp
    add` takes no header for), gets the entry in its global mcp.json."""
    if host.has("kiro-cli") and not o.key:
        add = ["mcp", "add", "--name", NAME, "--url", _at(o), "--scope", "global"]
        return Plan("kiro-cli mcp add", [("kiro-cli", add)])
    return None


def _kiro_removal(host: Host) -> Plan | None:
    if _kiro_listed(host):
        remove = ["mcp", "remove", "--name", NAME, "--scope", "global"]
        return Plan("kiro-cli mcp remove", [("kiro-cli", remove)])
    return None


def _cline_plan(_host: Host, o: ConnectOptions) -> Plan:
    add = ["mcp", "add", NAME, _at(o), "--transport", "http", *header_flags("--header", o.key)]
    return Plan("cline mcp add", [("cline", [*add, "--yes"])])


def _muse_write(host: Host, o: ConnectOptions) -> Path:
    """Muse Code has no command that adds a server: its settings get the entry, with the
    `schema_version` they need."""

    def edit(text: str) -> str:
        entry = {"transport": "streamable_http", "url": _at(o), **_keyed(o)}
        added = set_in(text, ["mcp_servers", NAME], entry)
        held = read_jsonc(text)
        # Its settings need a schema version: the first one, where they have none.
        if isinstance(held, dict) and "schema_version" in held:
            return added
        return set_in(added, ["schema_version"], 1)

    done = edit_commented(muse_settings(host), edit, bool(o.key))
    assert done is not None
    return done


def _kilo_entry(o: ConnectOptions) -> dict[str, Any]:
    """With a key, Kilo's own sign-in off: it starts one for a server that offers it."""
    keyed = {"oauth": False, **_keyed(o)} if o.key else {}
    return {"type": "remote", "url": _at(o), "enabled": True, **keyed}


def _droid_plan(_host: Host, o: ConnectOptions) -> Plan:
    keyed = [*header_flags("--header", o.key), "--no-oauth"] if o.key else []
    return Plan(
        "droid mcp add", [("droid", ["mcp", "add", NAME, _at(o), "--type", "http", *keyed])]
    )


def _qwen_plan(_host: Host, o: ConnectOptions) -> Plan:
    add = ["mcp", "add", "--scope", "user", "--transport", "http", NAME, _at(o)]
    return Plan("qwen mcp add", [("qwen", [*add, *header_flags("--header", o.key)])])


CLIENTS: list[Client] = [
    Client(
        id="claude-code",
        where=lambda host: host.run("claude", ["mcp", "get", NAME]).out,
        name="Claude Code",
        found=lambda host: host.has("claude"),
        present=_claude_present,
        plan=_claude_plan,
        update=_claude_update,
        # The plugin signs itself in, once, for its hooks and the memory tools (claude-plugins
        # 0.3.0): there is no sign-in to run for it.
        login=lambda o: None if _with_plugin(o) else ("claude", ["mcp", "login", NAME]),
        sign_in=lambda o: (
            "start a new session: its first start opens the sign-in (or run /alexein:sign-in)"
            if _with_plugin(o)
            else "run /mcp in Claude Code and sign in"
        ),
        removal=_claude_removal,
    ),
    Client(
        id="cursor",
        where=lambda host: _entry_of(cursor_settings(host), ["mcpServers"]),
        name="Grok Build",
        found=lambda host: host.has("cursor") or (host.home / ".cursor").exists(),
        present=lambda host: has_commented(cursor_settings(host), ["mcpServers"]),
        plan=lambda _host, _o: None,
        write=lambda host, o: set_commented(cursor_settings(host), ["mcpServers"], _entry(o), o),
        file=cursor_settings,
        # Grok Build's desktop app, as Cursor is now: its servers are managed from Customize.
        sign_in="open Customize in the sidebar and sign in to alexein there",
        unwrite=lambda host: drop_commented(cursor_settings(host), ["mcpServers"]),
    ),
    Client(
        id="vscode",
        where=lambda host: _entry_of(vscode_settings(host), ["servers"]),
        name="VS Code",
        found=lambda host: host.has("code"),
        present=lambda host: has_commented(vscode_settings(host), ["servers"]),
        plan=_vscode_plan,
        sign_in="run MCP: List Servers, start alexein and allow the sign-in",
        # `code` adds a server but has no command that takes one out: its file is edited instead,
        # in its text, as it may hold comments.
        unwrite=lambda host: drop_commented(vscode_settings(host), ["servers"]),
    ),
    Client(
        id="copilot",
        where=lambda host: host.run("copilot", ["mcp", "list"]).out,
        name="GitHub Copilot CLI",
        found=lambda host: host.has("copilot"),
        present=lambda host: mentions(host.run("copilot", ["mcp", "list"]).out),
        plan=_copilot_plan,
        update=_copilot_update,
        sign_in=lambda o: (
            "start copilot: the sign-in opens once"
            if _with_plugin(o)
            else "run /mcp in copilot and authenticate"
        ),
        removal=_copilot_removal,
    ),
    Client(
        id="codex",
        where=lambda host: host.run("codex", ["mcp", "list"]).out,
        name="Codex",
        found=lambda host: host.has("codex"),
        # The plugin, or the server: `@alexein/cli`'s hooks alone (its run cut short, or its
        # server taken out) are taken out by `--remove`.
        present=lambda host: (has := codex_has(host)).plugin or has.server,
        partly=lambda host: not (has := codex_has(host)).plugin and has.hooks,
        kept=lambda host, _o: CODEX_PLUGIN if codex_has(host).plugin else None,
        plan=_codex_plan,
        key_docs=f"{DOCS}/codex#with-a-personal-key-for-scripts-and-ci",
        install=lambda host, o: None if o.key else place_skill(host),
        installs=lambda _host, o: None if o.key else "Alexein's memory skill in ~/.agents/skills",
        # The memory skill this version ships, put in by `install`.
        update=lambda host, o: (
            None if o.key or codex_has(host).plugin else Plan("Alexein's memory skill", [])
        ),
        uninstall=_codex_uninstall,
        uninstalls="Alexein's memory skill, and any hooks @alexein/cli added, taken out",
        login=lambda _o: ("codex", ["mcp", "login", NAME]),
        sign_in="run codex mcp login alexein",
        removal=_codex_removal,
        leaves=lambda host: (
            "its Alexein AI plugin stays: take it out with Codex's own plugin commands"
            if codex_has(host).plugin
            else None
        ),
    ),
    Client(
        id="gemini-cli",
        key_file=lambda host: host.home / ".gemini" / "settings.json",
        where=lambda host: host.run("gemini", ["mcp", "list"]).out,
        name="Gemini CLI",
        aliases=("gemini",),
        found=lambda host: host.has("gemini"),
        present=lambda host: mentions(host.run("gemini", ["mcp", "list"]).out),
        plan=_gemini_plan,
        sign_in="start Gemini CLI; it opens the sign-in (or run /mcp auth alexein)",
        removal=_gemini_removal,
    ),
    Client(
        id="antigravity",
        where=lambda host: host.run("agy", ["mcp", "list"]).out,
        name="Antigravity",
        found=lambda host: host.has("agy"),
        present=lambda host: (
            mentions(host.run("agy", ["plugin", "list"]).out)
            or mentions(host.run("agy", ["mcp", "list"]).out)
        ),
        plan=_antigravity_plan,
        update=_antigravity_update,
        sign_in="open /plugin in Antigravity, expand alexein-ai and choose Sign in",
        removal=_antigravity_removal,
    ),
    Client(
        id="devin",
        where=lambda host: _entry_of(devin_settings(host), ["mcpServers"]),
        name="Devin Desktop",
        found=lambda host: host.has("devin") or devin_settings(host).parent.exists(),
        present=lambda host: has_commented(devin_settings(host), ["mcpServers"]),
        plan=_devin_plan,
        write=lambda host, o: set_commented(
            devin_settings(host), ["mcpServers"], _entry(o, transport="http"), o
        ),
        file=devin_settings,
        sign_in="open Customize › MCPs and select Authenticate on alexein",  # noqa: RUF001
        removal=_devin_removal,
        unwrite=lambda host: drop_commented(devin_settings(host), ["mcpServers"]),
    ),
    Client(
        id="opencode",
        where=lambda host: (
            _entry_of(opencode_settings(host), ["mcp", "servers"])
            + _entry_of(opencode_settings(host), ["mcp"])
            + host.run("opencode", ["mcp", "list"]).out
        ),
        name="OpenCode",
        found=lambda host: host.has("opencode"),
        present=lambda host: (
            _opencode_plugged(host) or mentions(host.run("opencode", ["mcp", "list"]).out)
        ),
        plan=_opencode_plan,
        update=_opencode_update,
        # OpenCode 1 asks its `mcp add` questions at the terminal instead of taking the flags.
        refused=lambda host: (
            "needs OpenCode 2 or newer: update it, then run connect again"
            if re.match(r"v?[01]\.", host.run("opencode", ["--version"]).out.strip())
            else None
        ),
        install=_opencode_install,
        installs=_opencode_installs,
        login=lambda o: None if _with_plugin(o) else ("opencode", ["mcp", "auth", NAME]),
        sign_in=lambda o: (
            "start OpenCode and allow the sign-in in your browser (or run /alexein-sign-in)"
            if _with_plugin(o)
            else "run opencode mcp auth alexein"
        ),
        removal=_opencode_removal,
        # OpenCode has no command that takes a server out: its global settings are edited instead.
        unwrite=_drop_opencode_server,
    ),
    Client(
        id="openclaw",
        where=lambda host: host.run("openclaw", ["mcp", "list"]).out,
        name="OpenClaw",
        found=lambda host: host.has("openclaw"),
        present=lambda host: (
            _openclaw_plugged(host) or mentions(host.run("openclaw", ["mcp", "list"]).out)
        ),
        plan=_openclaw_plan,
        update=_openclaw_update,
        login=lambda o: None if _with_plugin(o) else ("openclaw", ["mcp", "login", NAME]),
        sign_in=lambda o: (
            "send /alexein sign-in to your agent"
            if _with_plugin(o)
            else "run openclaw mcp login alexein"
        ),
        removal=_openclaw_removal,
    ),
    Client(
        # Grok Build's terminal app, where the Cursor CLI went: user scope is its default.
        id="grok",
        where=lambda host: host.run("grok", ["mcp", "list"]).out,
        name="Grok Build terminal",
        found=lambda host: host.has("grok"),
        present=lambda host: (
            mentions(host.run("grok", ["plugin", "list"]).out)
            or mentions(host.run("grok", ["mcp", "list"]).out)
        ),
        plan=_grok_plan,
        update=_grok_update,
        sign_in=lambda o: (
            "start grok: the sign-in opens in your browser "
            + (
                "(or run /alexein:sign-in)"
                if _with_plugin(o)
                else "(or open /mcps and press i on alexein)"
            )
        ),
        removal=_grok_removal,
    ),
    Client(
        id="kiro",
        where=lambda host: (
            _entry_of(kiro_settings(host), ["mcpServers"])
            + (host.run("kiro-cli", ["mcp", "list", "global"]).out if host.has("kiro-cli") else "")
        ),
        name="Kiro",
        found=lambda host: host.has("kiro-cli") or (host.home / ".kiro").exists(),
        present=lambda host: (
            has_commented(kiro_settings(host), ["mcpServers"]) or _kiro_listed(host)
        ),
        plan=_kiro_plan,
        write=lambda host, o: set_commented(
            kiro_settings(host), ["mcpServers"], {"url": _at(o), **_keyed(o)}, o
        ),
        file=kiro_settings,
        sign_in="start kiro-cli chat or open Kiro: it opens alexein's sign-in in your browser",
        removal=_kiro_removal,
        unwrite=lambda host: drop_commented(kiro_settings(host), ["mcpServers"]),
    ),
    Client(
        # Zed's settings hold comments: the entry is written into the text, the rest kept.
        id="zed",
        where=lambda host: _entry_of(zed_settings(host), ["context_servers"]),
        name="Zed",
        found=lambda host: host.has("zed") or zed_settings(host).parent.exists(),
        present=lambda host: has_commented(zed_settings(host), ["context_servers"]),
        plan=lambda _host, _o: None,
        write=lambda host, o: set_commented(
            zed_settings(host), ["context_servers"], {"url": _at(o), **_keyed(o)}, o
        ),
        file=zed_settings,
        sign_in="open Zed's agent panel: Zed asks you to sign in to alexein",
        unwrite=lambda host: drop_commented(zed_settings(host), ["context_servers"]),
    ),
    Client(
        id="cline",
        where=lambda host: _entry_of(cline_settings(host), ["mcpServers"]),
        key_file=cline_settings,
        name="Cline",
        found=lambda host: host.has("cline"),
        present=lambda host: has_commented(cline_settings(host), ["mcpServers"]),
        plan=_cline_plan,
        sign_in="run cline mcp, choose alexein and Authorize OAuth",
        removal=lambda _host: Plan("cline mcp remove", [("cline", ["mcp", "remove", NAME])]),
    ),
    Client(
        id="muse",
        where=lambda host: _entry_of(muse_settings(host), ["mcp_servers"]),
        name="Muse Code",
        found=lambda host: host.has("muse") or muse_settings(host).parent.exists(),
        present=lambda host: has_commented(muse_settings(host), ["mcp_servers"]),
        plan=lambda _host, _o: None,
        write=_muse_write,
        file=muse_settings,
        install=place_skill,
        installs=lambda _host, _o: "Alexein's memory skill in ~/.agents/skills",
        update=lambda _host, _o: Plan("Alexein's memory skill", []),
        uninstall=lambda host: drop_skill(host, "muse"),
        uninstalls="Alexein's memory skill taken out",
        login=lambda _o: ("muse", ["mcp", "login", NAME]),
        sign_in="run muse mcp login alexein",
        unwrite=lambda host: drop_commented(muse_settings(host), ["mcp_servers"]),
    ),
    Client(
        # `amp mcp add` documents neither the file it writes nor a command to take a server out:
        # the entry goes in Amp's user settings, which it documents.
        id="amp",
        where=lambda host: _entry_of(amp_settings(host), ["amp.mcpServers"]),
        name="Amp",
        found=lambda host: host.has("amp") or amp_settings(host).parent.exists(),
        present=lambda host: has_commented(amp_settings(host), ["amp.mcpServers"]),
        plan=lambda _host, _o: None,
        write=lambda host, o: set_commented(
            amp_settings(host), ["amp.mcpServers"], {"url": _at(o), **_keyed(o)}, o
        ),
        file=amp_settings,
        sign_in="start amp: it opens alexein's sign-in in your browser",
        unwrite=lambda host: drop_commented(amp_settings(host), ["amp.mcpServers"]),
    ),
    Client(
        id="droid",
        where=lambda host: host.run("droid", ["mcp", "list"]).out,
        name="Factory Droid",
        found=lambda host: host.has("droid"),
        present=lambda host: mentions(host.run("droid", ["mcp", "list"]).out),
        plan=_droid_plan,
        login=lambda _o: ("droid", ["mcp", "auth"]),
        sign_in="run droid mcp auth (or /mcp in droid)",
        removal=lambda _host: Plan("droid mcp remove", [("droid", ["mcp", "remove", NAME])]),
    ),
    Client(
        # Kilo documents its settings, not a command that adds a server to them.
        id="kilo",
        where=lambda host: _entry_of(kilo_settings(host), ["mcp"]),
        name="Kilo Code",
        found=lambda host: host.has("kilo") or (_config_home(host) / "kilo").exists(),
        present=lambda host: has_commented(kilo_settings(host), ["mcp"]),
        plan=lambda _host, _o: None,
        write=lambda host, o: set_commented(kilo_settings(host), ["mcp"], _kilo_entry(o), o),
        file=kilo_settings,
        sign_in="start Kilo: it starts alexein's sign-in when it connects",
        unwrite=lambda host: drop_commented(kilo_settings(host), ["mcp"]),
    ),
    Client(
        # Junie documents its settings, not a command that adds a server to them.
        id="junie",
        where=lambda host: _entry_of(junie_settings(host), ["mcpServers"]),
        name="Junie",
        found=lambda host: host.has("junie") or (host.home / ".junie").exists(),
        present=lambda host: has_commented(junie_settings(host), ["mcpServers"]),
        plan=lambda _host, _o: None,
        write=lambda host, o: set_commented(
            junie_settings(host), ["mcpServers"], {"url": _at(o), **_keyed(o)}, o
        ),
        file=junie_settings,
        sign_in="run /mcp in Junie, select alexein and choose Authorize",
        unwrite=lambda host: drop_commented(junie_settings(host), ["mcpServers"]),
    ),
    Client(
        id="qwen",
        where=lambda host: (
            _entry_of(qwen_settings(host), ["mcpServers"]) + host.run("qwen", ["mcp", "list"]).out
        ),
        key_file=qwen_settings,
        name="Qwen Code",
        found=lambda host: host.has("qwen"),
        present=lambda host: (
            has_commented(qwen_settings(host), ["mcpServers"])
            or mentions(host.run("qwen", ["mcp", "list"]).out)
        ),
        plan=_qwen_plan,
        sign_in="open /mcp in Qwen Code and sign in to alexein",
        file=qwen_settings,
        # `qwen mcp remove` documents no scope: the user settings `plan` writes are edited instead.
        unwrite=lambda host: drop_commented(qwen_settings(host), ["mcpServers"]),
    ),
]


def canonical(name: str) -> str | None:
    """A tool's id, for an id or one of its aliases."""
    return next((c.id for c in CLIENTS if name == c.id or name in c.aliases), None)


# The tool names' column, for the sign-in lines.
WIDTH = max(len(c.name) for c in CLIENTS) + 2

# The chat apps, which are added from the app itself.
ELSEWHERE = "claude.ai, Claude Desktop and ChatGPT: add Alexein from the app"


def connect(o: ConnectOptions, console: Console, host: Host | None = None) -> int:
    """0 when every tool asked for was set up or already had Alexein; 1 when any failed."""
    host = host or LocalHost()
    # Another server address, for testing against another deployment: the servers alone go to
    # it, as a plugin's server is at Alexein's own address.
    elsewhere = (host.env.get("ALEXEIN_MCP_URL") or "").strip()
    if elsewhere and not _usable_url(elsewhere):
        console.fail(
            f"ALEXEIN_MCP_URL is not an https address (or http on this computer): {elsewhere}"
        )
        return 2
    if elsewhere:
        o = dataclasses.replace(o, url=elsewhere, plugins=False)
    known = [c.id for c in CLIENTS]
    unknown = [name for name in o.only if canonical(name) is None]
    if unknown:
        console.fail(f"no tool called {', '.join(unknown)}; there is: {', '.join(known)}")
        return 2
    only = [canonical(name) for name in o.only]
    asked = [c for c in CLIENTS if not only or c.id in only]
    found = [c for c in asked if c.found(host)]
    # With ALEXEIN_MCP_URL, Alexein counts as there only where it points at that address: an
    # entry at Alexein's own is moved, not left for a tester to use unknowingly.
    moved: set[str] = set()

    def has(c: Client) -> bool:
        if not c.present(host):
            return False
        if not o.url or c.where is None or o.url in c.where(host):
            return True
        moved.add(c.id)
        return False

    if o.as_json:
        present = {c.id for c in found if has(c)}
        tools = [
            {
                "id": c.id,
                "name": c.name,
                "found": c in found,
                "added": (c.id in present) if c in found else None,
            }
            for c in asked
        ]
        console.line(json.dumps({"tools": tools}, indent=2, ensure_ascii=False))
        return 0
    console.line(f"alexein-cli {__version__} - Alexein AI for the AI tools on this computer")
    if elsewhere:
        console.line(f"  Servers go to {elsewhere} (ALEXEIN_MCP_URL), and no plugins.")
    console.line()
    if not found:
        console.line("  No AI tools found that connect from here.")
        console.line(f"  {ELSEWHERE}: {DOCS}")
        return 1 if o.only else 0
    present = {c.id for c in found if has(c)}
    for c in found:
        name = f"{c.name} (alexein at another address)" if c.id in moved else c.name
        console.step("has" if c.id in present else "found", name)
    for c in asked:
        if c not in found:
            console.step("missing", c.name)
    console.line()
    if o.listing:
        return 0
    if o.remove:
        partly = [c for c in found if c.id not in present and c.partly and c.partly(host)]
        return _remove([c for c in found if c.id in present or c in partly], o, console, host)

    # Where Alexein is there, what brings it up to date: that runs instead of adding it again.
    updates: dict[str, Plan | str] = {}
    for c in found:
        update = c.update(host, o) if c.update and c.id in present else None
        if update:
            updates[c.id] = update
    todo = [c for c in found if o.force or c.id not in present or c.id in updates]
    if not todo:
        console.line("  Every tool found has Alexein already. --force adds it again.")
        return 0

    def names(some: list[Client]) -> str:
        return ", ".join(c.name for c in some)

    adding = [c for c in todo if c.id not in updates]
    updating = [c for c in todo if isinstance(updates.get(c.id), Plan)]
    asks: list[str] = []
    if adding:
        asks.append(f"Add Alexein AI to {names(adding)}")
    if updating:
        asks.append(f"{'update it in' if adding else 'Update Alexein AI in'} {names(updating)}")
    if asks and not o.dry_run and not console.confirm(f"{', and '.join(asks)}?"):
        console.line(_unchanged(console))
        return 1

    failed = 0
    updated = 0
    # Each tool to sign in to, with the options it was in the end added with.
    sign_ins: list[tuple[Client, ConnectOptions]] = []

    def steps(plan: Plan) -> None:
        for command, args in plan.steps:
            if plan.attach and console.interactive:
                done = Ran(host.attach(command, args), "")
            else:
                done = host.run(command, args)
            # A marketplace already added, or a plugin already at its newest, is fine.
            settled = "marketplace" in args or args[1:2] == ["update"]
            already = settled and re.search("already", done.out, re.I)
            if done.code != 0 and not already:
                failed_with = masked(_reason(done.out), o.key)
                raise RuntimeError(failed_with or f"{command} {args[0]} failed")

    def shown_plan(plan: Plan) -> str:
        if not plan.steps:
            return f"{plan.how} this version ships"
        return " && ".join(shown(cmd, args, o.key) for cmd, args in plan.steps)

    for c in todo:
        why = c.refused(host) if c.refused else None
        if why:
            failed += 1
            console.step("skipped", f"{c.name}: {why}")
            continue
        kept = c.kept(host, o) if c.kept else None
        if kept:
            console.step("skipped", f"{c.name}: {kept}")
            continue
        update = updates.get(c.id)
        if isinstance(update, str):
            console.step("skipped", f"{c.name}: {update}")
            continue
        plan = update or c.plan(host, o)
        if plan is None and c.write is None:
            console.step(
                "skipped",
                f"{c.name}: a key goes in its settings by hand - see {c.key_docs or DOCS}",
            )
            continue
        if o.dry_run:
            also = c.installs(host, o) if c.installs else None
            if plan:
                how = f"{also}, then {shown_plan(plan)}" if also else shown_plan(plan)
                if plan.auto_update:
                    settings = str(plan.auto_update[0]).replace(str(host.home), "~")
                    how = f"{how}, then auto-update on in {settings}"
                if plan.fallback:
                    how = f"{how}; if that fails, {shown_plan(plan.fallback)}"
            else:
                how = (
                    f"an alexein entry in {_where(c, host)}"
                    if c.file
                    else "an entry in its settings"
                )
                if also:
                    how = f"{how}, then {also}"
            console.step("would", f"{'update' if update else 'add'} {c.name}, with {how}")
            continue
        added = o
        try:
            if plan:
                if c.install:
                    c.install(host, o)
                try:
                    steps(plan)
                    how = plan.how
                    if plan.auto_update and _auto_updated(plan.auto_update):
                        how = f"{how}, auto-update on"
                    # The tool wrote the key itself, in a file others may read.
                    key_file = c.key_file(host) if o.key and c.key_file else None
                    if key_file is not None and key_file.exists():
                        os.chmod(key_file, 0o600)
                except RuntimeError as error:
                    if plan.fallback is None:
                        raise RuntimeError(
                            f"{error}; {plan.hint}" if plan.hint else str(error)
                        ) from error
                    # The plugin did not install: the server alone instead, as with --no-plugin.
                    try:
                        steps(plan.fallback)
                    except RuntimeError as alone:
                        raise RuntimeError(
                            f"{alone} (the plugin did not install either: {error})"
                        ) from alone
                    how = f"{plan.fallback.how}: the plugin did not install ({error})"
                    added = dataclasses.replace(o, plugins=False)
            else:
                assert c.write is not None
                how = str(c.write(host, o)).replace(str(host.home), "~")
                if c.install:
                    c.install(host, o)
        except (OSError, ValueError, RuntimeError) as error:
            failed += 1
            console.step("failed", f"{c.name}: {error}")
            continue
        if update:
            updated += 1
            console.step("updated", f"{c.name} ({how})")
            continue
        console.step("added", f"{c.name} ({how})")
        if not o.key:
            sign_ins.append((c, added))
    if o.dry_run:
        return 0

    if updated:
        console.line()
        console.line("  Start a new session in each tool updated, so it loads what changed.")

    if sign_ins:
        console.line()
        console.line("  Sign in to Alexein from each, and keep Read and save so it can save:")
        for c, added in sign_ins:
            login = c.login(added) if c.login else None
            if (
                login
                and console.interactive
                and console.confirm(f"Sign in to {c.name} now?")
                and host.attach(*login) == 0
            ):
                console.step("signed in", c.name)
                continue
            console.line(f"  {c.name:<{WIDTH}}{c.signs_in(added)}")
    console.line()
    console.line(f"  {ELSEWHERE}: {DOCS}")
    return 1 if failed else 0


def _usable_url(text: str) -> bool:
    """Whether ALEXEIN_MCP_URL can be used: https, or plain http only to this computer."""
    if re.search(r"\s", text):
        return False
    try:
        parsed = urlsplit(text)
        host = parsed.hostname
    except ValueError:
        return False
    if not host:
        return False
    return parsed.scheme == "https" or (
        parsed.scheme == "http" and host in ("localhost", "127.0.0.1", "::1")
    )


def _remove(todo: list[Client], o: ConnectOptions, console: Console, host: Host) -> int:
    """`--remove`: what `connect` added taken out of each tool in `todo`, the ones that have
    Alexein - the plugin, the `alexein` server, or its settings entry. A server under another
    name was not added here and is left, with a line saying so. Memory and the tool's sign-in
    are untouched."""
    if not todo:
        console.line("  No tool found has Alexein: nothing to take out.")
        return 0
    names = ", ".join(c.name for c in todo)
    if not o.dry_run and not console.confirm(f"Take Alexein AI out of {names}?"):
        console.line(_unchanged(console))
        return 1

    def by_hand(c: Client) -> None:
        console.step("skipped", f"{c.name}: take Alexein out in its own settings")

    failed = 0
    for c in todo:
        try:
            plan = c.removal(host) if c.removal else None
            if plan is None and c.unwrite is None and c.uninstall is None:
                by_hand(c)
                continue
            if o.dry_run:
                how = (
                    " && ".join(shown(cmd, args) for cmd, args in plan.steps)
                    if plan
                    else f"its alexein entry taken out of {_where(c, host)}"
                    if c.file
                    else "its alexein entry taken out of its settings"
                )
                if c.uninstalls:
                    how = f"{how} and {c.uninstalls}"
                console.step("would", f"remove {c.name}, with {how}")
                continue
            if plan:
                for command, args in plan.steps:
                    done = host.run(command, args)
                    if done.code != 0:
                        failed_with = masked(_reason(done.out), o.key)
                        raise RuntimeError(failed_with or f"{command} {args[0]} failed")
                how: str | None = plan.how
            else:
                path = c.unwrite(host) if c.unwrite else None
                how = str(path).replace(str(host.home), "~") if path else None
            taken = c.uninstall(host) if c.uninstall else None
            if taken:
                taken_how = str(taken).replace(str(host.home), "~")
                how = f"{how}, {taken_how}" if how else taken_how
        except (OSError, ValueError, RuntimeError) as error:
            failed += 1
            console.step("failed", f"{c.name}: {error}")
            continue
        left = c.leaves(host) if c.leaves else None
        if how is not None:
            console.step("removed", f"{c.name} ({how})")
        if left:
            console.step("skipped", f"{c.name}: {left}")
        elif how is None:
            by_hand(c)
    if o.dry_run:
        return 0
    console.line()
    console.line(
        "  Your memory is as it was. To end a tool's sign-in too, disconnect it in My memory."
    )
    return 1 if failed else 0


def _where(c: Client, host: Host) -> str:
    """The settings file a tool's entry goes in, as `~/...`."""
    assert c.file is not None
    return str(c.file(host)).replace(str(host.home), "~")


def _unchanged(console: Console) -> str:
    if console.interactive:
        return "  Nothing changed."
    return "  Nothing changed: run it at a terminal, or pass --yes."


def _reason(out: str) -> str:
    """Why a command failed, from what it printed: the first line that names an error (git's
    `fatal: unable to access ...`, not the advice after it), else its last line."""
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    named = (line for line in lines if re.search(r"\b(fatal|error|failed|unable)\b", line, re.I))
    return next(named, lines[-1] if lines else "")


# An Alexein key's shape: `ax_` or `tm_`, then exactly 43 characters, one a capital or a digit.
_KEY = re.compile(r"(?:ax|tm)_(?=[A-Za-z0-9_-]{0,42}[A-Z0-9])[A-Za-z0-9_-]{43}")


def masked(text: str, key: str | None) -> str:
    """`text` with the key masked: to its prefix (`ax_***`, `tm_***`) when it has a key's shape,
    else to `***`. What a command printed goes through it too: a tool may repeat its arguments."""
    if not key:
        return text
    return text.replace(key, key[:3] + "***" if _KEY.fullmatch(key) else "***")


def shown(command: str, args: Sequence[str], key: str | None = None) -> str:
    """A command as it would be typed, with the key masked."""
    typed = [masked(a, key) for a in args]
    return " ".join([command, *(f"'{a}'" if re.search(r'[\s"{}]', a) else a for a in typed)])
