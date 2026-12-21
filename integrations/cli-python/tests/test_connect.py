"""`alexein-cli connect`: which tools it finds, what it runs or writes for each, what it takes
out again with `--remove`, and what it leaves alone - the same as `@alexein/cli connect`."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from alexein_cli import connect as connecting
from alexein_cli import key_from, main
from alexein_cli.connect import NAME, URL, ConnectOptions, Ran, connect
from alexein_cli.ui import Console


class Computer:
    """A computer with `commands` on PATH, each answering `list` or `get` with `listed`, over a
    scratch home."""

    def __init__(
        self, tmp: Path, commands: Sequence[str], listed: dict[str, str] | None = None
    ) -> None:
        self.home = tmp / "home"
        self.home.mkdir()
        self.platform = "linux"
        self.env: dict[str, str] = {}
        self.commands = list(commands)
        self.listed = listed or {}
        self.ran: list[str] = []
        self.attached: list[str] = []
        self.failing: set[str] = set()

    def has(self, command: str) -> bool:
        return command in self.commands

    def run(self, command: str, args: Sequence[str]) -> Ran:
        reading = (len(args) > 1 and args[1] in ("list", "get", "inspect")) or args[:1] == [
            "--version"
        ]
        if reading:
            out = self.listed.get(f"{command} {args[0]}", "")
            return Ran(1 if args[1:2] in (["get"], ["inspect"]) and not out else 0, out)
        line = " ".join([command, *args])
        self.ran.append(line)
        if self.fails(line):
            return Ran(1, "something went wrong\nError: not signed in")
        return Ran(0, "")

    def fails(self, line: str) -> bool:
        """A command fails by its name, or by the start of its line: `opencode plugin`."""
        return any(line == f or line.startswith(f"{f} ") for f in self.failing)

    def attach(self, command: str, args: Sequence[str]) -> int:
        line = " ".join([command, *args])
        self.attached.append(line)
        return 1 if any(line.startswith(f"{f} ") for f in self.failing) else 0

    def file(self, path: str, text: str) -> Computer:
        (self.home / path).parent.mkdir(parents=True, exist_ok=True)
        (self.home / path).write_text(text)
        return self

    def text(self, path: str) -> str:
        return (self.home / path).read_text()

    def json(self, path: str) -> Any:
        return json.loads(self.text(path))


class Echoing(Computer):
    """A computer whose failing commands print the line they were run with, as some tools do."""

    def run(self, command: str, args: Sequence[str]) -> Ran:
        done = super().run(command, args)
        return Ran(1, "error: " + " ".join([command, *args])) if done.code else done


def run(computer: Computer, answers: Sequence[str] = (), **options: Any) -> tuple[int, str]:
    console = Console(
        interactive=bool(answers), yes=not answers, answers=list(answers), out=lambda _: None
    )
    code = connect(ConnectOptions(**options), console, computer)
    return code, "\n".join(console.said)


def test_installs_the_plugin_where_a_tool_has_one_and_the_server_where_not(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "copilot", "codex", "gemini", "code"])
    code, said = run(computer)
    assert code == 0
    assert computer.ran == [
        "claude plugin marketplace add Alexein-AI/claude-plugins",
        "claude plugin install alexein@alexein",
        f'code --add-mcp {{"name":"{NAME}","type":"http","url":"{URL}"}}',
        "copilot plugin marketplace add Alexein-AI/copilot-plugin",
        "copilot plugin install alexein-ai@alexein-ai",
        f"codex mcp add {NAME} --url {URL}",
        f"gemini mcp add --transport http --scope user {NAME} {URL}",
    ]
    assert "added    Claude Code (the Alexein AI plugin)" in said
    assert "Codex" in said and "run codex mcp login alexein" in said
    assert "claude.ai, Claude Desktop and ChatGPT" in said


def test_adds_the_server_alone_with_no_plugin(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "copilot", "agy"])
    run(computer, plugins=False)
    assert computer.ran == [
        f"claude mcp add --transport http --scope user {NAME} {URL}",
        f"copilot mcp add --transport http {NAME} {URL}",
        f"agy mcp add {NAME} {URL}",
    ]


def test_leaves_a_tool_that_has_alexein_already_unless_force(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    listed = {"copilot mcp": "User servers:\n  alexein (http)"}
    computer = Computer(tmp_path / "a", ["copilot", "gemini"], listed)
    _, said = run(computer)
    assert "has      GitHub Copilot CLI" in said
    assert computer.ran == [f"gemini mcp add --transport http --scope user {NAME} {URL}"]

    (tmp_path / "b").mkdir()
    again = Computer(tmp_path / "b", ["copilot"], {"copilot mcp": "alexein-ai (http)"})
    run(again, force=True, plugins=False)
    assert again.ran == [f"copilot mcp add --transport http {NAME} {URL}"]


def test_merges_into_cursors_mcp_json_keeping_its_other_servers_and_a_copy(
    tmp_path: Path,
) -> None:
    other = {"url": "https://x.test/mcp"}
    computer = Computer(tmp_path, []).file(
        ".cursor/mcp.json", json.dumps({"mcpServers": {"other": other}, "theme": "dark"})
    )
    code, said = run(computer)
    assert code == 0
    assert computer.json(".cursor/mcp.json") == {
        "mcpServers": {"other": other, NAME: {"url": URL}},
        "theme": "dark",
    }
    assert (computer.home / ".cursor/mcp.json.bak").exists()
    assert "added    Grok Build (~/.cursor/mcp.json)" in said


def test_does_not_touch_a_settings_file_that_is_not_json(tmp_path: Path) -> None:
    computer = Computer(tmp_path, []).file(".cursor/mcp.json", "{ not json")
    code, said = run(computer)
    assert code == 1
    assert computer.text(".cursor/mcp.json") == "{ not json"
    assert re.search(
        r"failed\s+Grok Build: .*mcp\.json: not JSON at character \d+; change it by hand", said
    )


def test_writes_devin_desktops_file_when_its_cli_is_not_installed(tmp_path: Path) -> None:
    computer = Computer(tmp_path, []).file(".config/devin/mcp_config.json", "{}")
    run(computer)
    assert computer.json(".config/devin/mcp_config.json")["mcpServers"][NAME] == {
        "url": URL,
        "transport": "http",
    }


def test_takes_claude_codes_server_out_first_when_force_gives_it_a_new_key(tmp_path: Path) -> None:
    listed = {"claude mcp": "alexein:\n  Scope: User config (available in all your projects)"}
    computer = Computer(tmp_path, ["claude"], listed)
    run(computer, key="tm_new", force=True)
    assert computer.ran == [
        f"claude mcp remove --scope user {NAME}",
        f"claude mcp add --transport http --scope user {NAME} {URL} "
        "--header Authorization: Bearer tm_new --header X-Alexein-User: me",
    ]


def test_puts_copilots_headers_after_its_name_and_address(tmp_path: Path) -> None:
    # Copilot's --header, like Claude Code's, takes every value after it.
    computer = Computer(tmp_path, ["copilot"])
    run(computer, key="tm_secret")
    assert computer.ran == [
        f"copilot mcp add --transport http {NAME} {URL} "
        "--header Authorization: Bearer tm_secret --header X-Alexein-User: me"
    ]


def test_sends_a_key_in_headers_installs_no_plugin_and_skips_codex(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "codex"]).file(".cursor/mcp.json", "{}")
    _, said = run(computer, key="tm_secret")
    assert computer.ran == [
        f"claude mcp add --transport http --scope user {NAME} {URL} "
        "--header Authorization: Bearer tm_secret --header X-Alexein-User: me"
    ]
    assert computer.json(".cursor/mcp.json")["mcpServers"][NAME]["headers"] == {
        "Authorization": "Bearer tm_secret",
        "X-Alexein-User": "me",
    }
    assert "skipped  Codex" in said
    assert "see https://docs.alexein.ai/mcp/codex#with-a-personal-key-for-scripts-and-ci" in said
    assert "tm_secret" not in said


def test_changes_nothing_with_dry_run_or_list_and_masks_the_key(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["gemini"]).file(".cursor/mcp.json", "{}")
    _, said = run(computer, dry_run=True, key="ax_8o8FLLeZz8h4gp4qJ0ByijxWsa8RdFAXdrXgUCGGgdM")
    assert computer.ran == []
    assert computer.json(".cursor/mcp.json") == {}
    assert "would    add" in said
    assert "ax_***" in said and "8o8FLLeZ" not in said

    _, listing = run(computer, listing=True)
    assert computer.ran == []
    assert "found    Gemini CLI" in listing


def test_runs_only_the_tools_named_and_refuses_a_name_it_does_not_know(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "gemini"])
    run(computer, only=["gemini"])
    assert computer.ran == [f"gemini mcp add --transport http --scope user {NAME} {URL}"]
    assert run(computer, only=["emacs"])[0] == 2


def test_says_what_failed_and_goes_on_to_the_next_tool(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "gemini"])
    computer.failing.add("claude")
    code, said = run(computer)
    assert code == 1
    assert "failed   Claude Code: Error: not signed in" in said
    assert "added    Gemini CLI" in said


def test_asks_before_adding_and_offers_a_sign_in_where_the_tool_has_one(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    computer = Computer(tmp_path / "a", ["codex"])
    code, _ = run(computer, ["y", "y"])
    assert code == 0
    assert computer.attached == [f"codex mcp login {NAME}"]

    (tmp_path / "b").mkdir()
    declined = Computer(tmp_path / "b", ["codex"])
    _, said = run(declined, ["n"])
    assert declined.ran == []
    assert "Nothing changed." in said


def test_leaves_the_plugins_sign_in_to_the_plugin_and_signs_in_a_bare_server(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").mkdir()
    computer = Computer(tmp_path / "a", ["claude", "copilot"])
    _, said = run(computer, ["y"])
    assert computer.attached == []
    assert re.search(
        r"Claude Code\s+start a new session: its first start opens the sign-in "
        r"\(or run /alexein:sign-in\)",
        said,
    )
    assert re.search(r"GitHub Copilot CLI\s+start copilot: the sign-in opens once", said)
    assert "plugin:alexein:alexein" not in said

    (tmp_path / "b").mkdir()
    bare = Computer(tmp_path / "b", ["claude", "copilot"])
    _, plain = run(bare, ["y", "y"], plugins=False)
    assert bare.attached == [f"claude mcp login {NAME}"]
    assert re.search(r"GitHub Copilot CLI\s+run /mcp in copilot and authenticate", plain)


def test_adds_opencode_and_openclaw_with_their_own_commands(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    computer = Computer(tmp_path / "a", ["opencode", "openclaw"])
    code, _ = run(computer, ["y", "y", "y"], plugins=False)
    assert code == 0
    assert computer.ran == [
        f"opencode mcp add --global --url {URL} {NAME}",
        f'openclaw mcp set {NAME} {{"url":"{URL}","transport":"streamable-http","auth":"oauth"}}',
    ]
    assert computer.attached == [f"opencode mcp auth {NAME}", f"openclaw mcp login {NAME}"]

    (tmp_path / "b").mkdir()
    keyed = Computer(tmp_path / "b", ["opencode", "openclaw"])
    _, said = run(keyed, key="tm_secret")
    assert keyed.ran == [
        f"opencode mcp add --global --url {URL} --header Authorization=Bearer tm_secret"
        f" --header X-Alexein-User=me {NAME}",
        f'openclaw mcp set {NAME} {{"url":"{URL}","transport":"streamable-http",'
        '"headers":{"Authorization":"Bearer tm_secret","X-Alexein-User":"me"}}',
    ]
    assert "tm_secret" not in said


def test_takes_alexein_out_of_opencode_and_openclaw(tmp_path: Path) -> None:
    other = {"type": "remote", "url": "https://x.test/mcp"}
    (tmp_path / "a").mkdir()
    computer = Computer(
        tmp_path / "a",
        ["opencode", "openclaw"],
        {"opencode mcp": "alexein  connected", "openclaw mcp": "alexein"},
    ).file(
        ".config/opencode/opencode.json",
        json.dumps(
            {
                "mcp": {"servers": {NAME: {"type": "remote", "url": URL}, "other": other}},
                "theme": "x",
            }
        ),
    )
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.json(".config/opencode/opencode.json") == {
        "mcp": {"servers": {"other": other}},
        "theme": "x",
    }
    assert computer.ran == [f"openclaw mcp unset {NAME}"]
    assert "OpenCode" in said and "opencode.json" in said

    (tmp_path / "b").mkdir()
    v1 = Computer(tmp_path / "b", ["opencode"], {"opencode mcp": "alexein"}).file(
        ".config/opencode/opencode.json",
        json.dumps({"mcp": {NAME: {"type": "remote", "url": URL}, "other": other}}),
    )
    run(v1, remove=True)
    assert v1.json(".config/opencode/opencode.json") == {"mcp": {"other": other}}

    (tmp_path / "c").mkdir()
    jsonc = Computer(tmp_path / "c", ["opencode"], {"opencode mcp": "alexein"}).file(
        ".config/opencode/opencode.jsonc", "{ // mine\n}"
    )
    _, left = run(jsonc, remove=True)
    assert "OpenCode: take Alexein out in its own settings" in left


def test_takes_out_what_it_added_with_remove(tmp_path: Path) -> None:
    other = {"url": "https://x.test/mcp"}
    computer = (
        Computer(
            tmp_path,
            ["claude", "code"],
            {"claude plugin": "alexein@alexein  enabled", "claude mcp": "alexein:\n  Scope: User"},
        )
        .file(".cursor/mcp.json", json.dumps({"mcpServers": {NAME: {"url": URL}, "other": other}}))
        .file(".config/Code/User/mcp.json", json.dumps({"servers": {NAME: {"url": URL}}}))
    )
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.ran == [
        "claude plugin uninstall alexein@alexein",
        f"claude mcp remove --scope user {NAME}",
    ]
    assert computer.json(".cursor/mcp.json") == {"mcpServers": {"other": other}}
    assert (computer.home / ".cursor/mcp.json.bak").exists()
    assert computer.json(".config/Code/User/mcp.json") == {}
    assert "removed  Claude Code (claude plugin uninstall, claude mcp remove)" in said
    assert "removed  Grok Build (~/.cursor/mcp.json)" in said
    assert "disconnect it in My memory" in said


def test_takes_alexein_out_of_the_other_tools_with_their_own_commands(tmp_path: Path) -> None:
    devin = json.dumps({"mcpServers": {NAME: {"url": URL}}})
    (tmp_path / "a").mkdir()
    computer = Computer(
        tmp_path / "a",
        ["copilot", "codex", "gemini", "agy", "devin"],
        {
            "copilot plugin": "alexein-ai@alexein-ai",
            "copilot mcp": "alexein-ai (plugin)",
            "codex mcp": "alexein  https://api.alexein.ai/v1/mcp",
            "gemini mcp": "alexein (http)",
            "agy plugin": "alexein-ai",
        },
    ).file(".config/devin/mcp_config.json", devin)
    code, _ = run(computer, remove=True)
    assert code == 0
    assert computer.ran == [
        "copilot plugin uninstall alexein-ai@alexein-ai",
        f"codex mcp remove {NAME}",
        f"gemini mcp remove --scope user {NAME}",
        "agy plugin uninstall alexein-ai",
        f"devin mcp remove -s user {NAME}",
    ]

    (tmp_path / "b").mkdir()
    servers = Computer(
        tmp_path / "b", ["copilot", "agy"], {"copilot mcp": "alexein (http)", "agy mcp": "alexein"}
    ).file(".config/devin/mcp_config.json", devin)
    _, said = run(servers, remove=True)
    assert servers.ran == [f"copilot mcp remove {NAME}"]
    assert "skipped  Antigravity: take Alexein out in its own settings" in said
    assert servers.json(".config/devin/mcp_config.json") == {}


def test_leaves_a_server_it_did_not_add_under_another_name(tmp_path: Path) -> None:
    theirs = json.dumps({"mcpServers": {"alexein-ai": {"url": URL}}})
    computer = Computer(tmp_path, []).file(".cursor/mcp.json", theirs)
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.text(".cursor/mcp.json") == theirs
    assert "skipped  Grok Build: take Alexein out in its own settings" in said


def test_remove_dry_run_changes_nothing_and_a_tool_without_alexein_has_nothing_to_take(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").mkdir()
    computer = Computer(tmp_path / "a", ["claude"], {"claude mcp": "alexein:"}).file(
        ".cursor/mcp.json", json.dumps({"mcpServers": {NAME: {"url": URL}}})
    )
    _, said = run(computer, remove=True, dry_run=True)
    assert computer.ran == []
    assert computer.json(".cursor/mcp.json")["mcpServers"][NAME] == {"url": URL}
    assert "would    remove Claude Code, with claude mcp remove --scope user alexein" in said
    assert "would    remove Grok Build" in said

    (tmp_path / "b").mkdir()
    bare = Computer(tmp_path / "b", ["gemini"])
    code, nothing = run(bare, remove=True)
    assert code == 0 and bare.ran == []
    assert "nothing to take out" in nothing


def test_asks_before_taking_anything_out(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude"], {"claude mcp": "alexein:"})
    code, said = run(computer, ["n"], remove=True)
    assert code == 1
    assert computer.ran == []
    assert "Take Alexein AI out of Claude Code?" in said


def test_lists_the_tools_as_json_and_runs_nothing(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude"], {"claude mcp": "alexein:"})
    code, said = run(computer, listing=True, as_json=True, only=["claude-code", "gemini-cli"])
    assert code == 0
    assert computer.ran == []
    assert json.loads(said) == {
        "tools": [
            {"id": "claude-code", "name": "Claude Code", "found": True, "added": True},
            {"id": "gemini-cli", "name": "Gemini CLI", "found": False, "added": None},
        ]
    }


def test_takes_gemini_as_gemini_clis_older_id(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude", "gemini"])
    run(computer, only=["gemini"])
    assert computer.ran == [f"gemini mcp add --transport http --scope user {NAME} {URL}"]
    _, listed = run(computer, listing=True, as_json=True, only=["gemini"])
    assert [t["id"] for t in json.loads(listed)["tools"]] == ["gemini-cli"]


def test_says_where_cursor_now_grok_builds_desktop_app_signs_in(tmp_path: Path) -> None:
    computer = Computer(tmp_path, []).file(".cursor/mcp.json", "{}")
    _, said = run(computer, ["y"])
    assert re.search(
        r"Grok Build\s+open Customize in the sidebar and sign in to alexein there", said
    )


def test_finds_nothing_on_a_bare_computer_and_points_at_the_chat_apps(tmp_path: Path) -> None:
    code, said = run(Computer(tmp_path, []))
    assert code == 0
    assert "No AI tools found" in said


# --------------------------------------------------------------------------- the command line --


def quiet() -> Console:
    return Console(out=lambda _: None)


def test_main_parses_connect_and_its_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    computer = Computer(tmp_path, ["gemini"])
    monkeypatch.setattr(connecting, "LocalHost", lambda: computer)
    console = quiet()
    argv = ["connect", "gemini", "claude-code", "--key", "-", "--dry-run"]
    assert (
        main(argv, console, stdin=lambda: "tm_LRMhKv2thx4Ff94-_U2xYS9BqIgcEsYO9shqmavsU98\n") == 0
    )
    said = "\n".join(console.said)
    assert "would    add Gemini CLI, with gemini mcp add" in said
    assert "Authorization: Bearer tm_***" in said and "LRMhKv2t" not in said
    assert computer.ran == []


def test_reads_key_dash_from_stdin_and_refuses_it_when_nothing_comes() -> None:
    assert key_from("-", lambda: "tm_piped\nignored\n") == "tm_piped"
    assert key_from("tm_given", lambda: "tm_piped") == "tm_given"
    assert key_from(None, lambda: "tm_piped") is None
    for read in (lambda: None, lambda: "\n"):
        with pytest.raises(ValueError, match="none came"):
            key_from("-", read)
    console = quiet()
    assert main(["init", "langgraph", "--key", "-"], console, stdin=lambda: None) == 2
    assert "--key - reads the key from stdin" in "\n".join(console.said)


@pytest.mark.parametrize("flag", ["--key=tm_x", "--no-plugin", "--force", "--list"])
def test_remove_goes_only_with_what_fits_it(flag: str) -> None:
    console = quiet()
    assert main(["connect", "--remove", flag], console) == 2
    assert "--remove goes with the tools named, --dry-run and --yes" in "\n".join(console.said)


def test_names_the_tools_after_connect_spaces_or_commas(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer = Computer(tmp_path, ["gemini", "claude"])
    monkeypatch.setattr(connecting, "LocalHost", lambda: computer)
    console = quiet()
    assert main(["connect", "gemini,claude-code", "--key=tm_x", "--dry-run"], console) == 0
    said = "\n".join(console.said)
    assert "Gemini CLI" in said and "Claude Code" in said
    unknown = quiet()
    assert main(["connect", "emacs", "--dry-run"], unknown) == 2
    assert "emacs" in "\n".join(unknown.said)


def test_still_takes_only_for_connects_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    computer = Computer(tmp_path, ["gemini"])
    monkeypatch.setattr(connecting, "LocalHost", lambda: computer)
    console = quiet()
    assert main(["connect", "--only", "gemini", "--key=tm_x", "--dry-run"], console) == 0
    assert "Gemini CLI" in "\n".join(console.said)
    assert main(["connect", "--only=emacs", "--dry-run"], quiet()) == 2


def test_json_is_for_doctor_and_connect_list() -> None:
    assert main(["connect", "--json"], quiet()) == 2
    with pytest.raises(SystemExit):
        main(["init", "langgraph", "--json"], quiet())


def test_asks_for_opencode_2_and_goes_on_with_the_rest(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["opencode", "openclaw"], {"opencode --version": "1.14.2"})
    code, said = run(computer, plugins=False)
    assert code == 1
    assert "OpenCode: needs OpenCode 2 or newer" in said
    assert computer.ran == [
        f'openclaw mcp set {NAME} {{"url":"{URL}","transport":"streamable-http","auth":"oauth"}}',
    ]
    assert re.search(r"OpenClaw\s+run openclaw mcp login alexein$", said, re.M)


def test_keeps_the_first_copy_of_a_settings_file(tmp_path: Path) -> None:
    computer = Computer(tmp_path, []).file(".cursor/mcp.json", json.dumps({"mcpServers": {}}))
    run(computer)
    first = computer.text(".cursor/mcp.json.bak")
    run(computer, force=True)
    assert computer.text(".cursor/mcp.json.bak") == first


# ----------------------------------------------------------------- the agents added in 0.8 --

KEY = "ax_" + "a" * 42 + "Z"
KEYED = f"--header Authorization: Bearer {KEY} --header X-Alexein-User: me"
HEADERS = {"Authorization": f"Bearer {KEY}", "X-Alexein-User": "me"}


def _sub(tmp_path: Path, name: str) -> Path:
    (tmp_path / name).mkdir()
    return tmp_path / name


def test_adds_grok_cline_droid_and_qwen_with_their_own_commands(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["grok", "cline", "droid", "qwen"])
    code, said = run(computer, ["y", "n"], plugins=False)
    assert code == 0
    assert computer.ran == [
        f"grok mcp add --transport http {NAME} {URL}",
        f"cline mcp add {NAME} {URL} --transport http --yes",
        f"droid mcp add {NAME} {URL} --type http",
        f"qwen mcp add --scope user --transport http {NAME} {URL}",
    ]
    assert re.search(r"Grok Build terminal\s+start grok: the sign-in opens in your browser", said)
    assert re.search(r"Cline\s+run cline mcp, choose alexein and Authorize OAuth", said)
    assert re.search(r"Factory Droid\s+run droid mcp auth", said)
    assert re.search(r"Qwen Code\s+open /mcp in Qwen Code and sign in to alexein", said)

    signing = Computer(_sub(tmp_path, "b"), ["droid"])
    run(signing, ["y", "y"])
    assert signing.attached == ["droid mcp auth"]


GROK_INSTALL = "grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein"


def test_installs_alexeins_plugin_in_grok_or_its_server_where_it_does_not_install(
    tmp_path: Path,
) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["grok"])
    code, said = run(computer)
    assert code == 0
    assert computer.ran == [GROK_INSTALL]
    assert (
        "added    Grok Build terminal (the Alexein AI plugin, its hooks trusted with --trust)"
        in said
    )
    assert re.search(
        r"Grok Build terminal\s+start grok: the sign-in opens in your browser "
        r"\(or run /alexein:sign-in\)",
        said,
    )

    # The server an earlier connect added goes first: the plugin's has its name.
    before = Computer(_sub(tmp_path, "b"), ["grok"], {"grok mcp": "alexein  http"})
    run(before, force=True)
    assert before.ran == [f"grok mcp remove {NAME}", GROK_INSTALL]

    failing = Computer(_sub(tmp_path, "c"), ["grok"])
    failing.failing.add("grok plugin")
    run(failing)
    assert failing.ran == [GROK_INSTALL, f"grok mcp add --transport http {NAME} {URL}"]

    # An installed plugin is updated, since Grok refuses to install it twice, and taken out again.
    # An update that fails leaves it as it was, with no server beside it.
    listed = {"grok plugin": "alexein-68617f37: alexein [git]"}
    installed = Computer(_sub(tmp_path, "d"), ["grok"], listed)
    run(installed, force=True)
    assert installed.ran == [f"grok plugin update {NAME}"]
    offline = Computer(_sub(tmp_path, "f"), ["grok"], listed)
    offline.failing.add("grok plugin")
    code, said = run(offline, force=True)
    assert code == 1
    assert offline.ran == [f"grok plugin update {NAME}"]
    assert "failed   Grok Build terminal: Error: not signed in" in said
    out = Computer(_sub(tmp_path, "e"), ["grok"], listed)
    run(out, remove=True)
    assert out.ran == [f"grok plugin uninstall {NAME}"]


def test_sends_the_key_in_headers_to_the_agents_whose_commands_take_them(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["grok", "cline", "droid", "qwen"])
    _, said = run(computer, key=KEY)
    assert computer.ran == [
        f"grok mcp add --transport http {NAME} {URL} {KEYED}",
        f"cline mcp add {NAME} {URL} --transport http {KEYED} --yes",
        f"droid mcp add {NAME} {URL} --type http {KEYED} --no-oauth",
        f"qwen mcp add --scope user --transport http {NAME} {URL} {KEYED}",
    ]
    assert KEY not in said


def test_takes_them_out_with_their_commands_and_qwens_from_its_settings(tmp_path: Path) -> None:
    computer = (
        Computer(
            tmp_path,
            ["grok", "cline", "droid", "qwen"],
            {"grok mcp": "alexein  http", "droid mcp": "alexein  connected"},
        )
        .file(
            ".cline/data/settings/cline_mcp_settings.json",
            json.dumps({"mcpServers": {NAME: {"type": "streamableHttp", "url": URL}}}),
        )
        .file(
            ".qwen/settings.json",
            json.dumps({"mcpServers": {NAME: {"httpUrl": URL}, "other": {"httpUrl": "x"}}}),
        )
    )
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.ran == [
        f"grok mcp remove {NAME}",
        f"cline mcp remove {NAME}",
        f"droid mcp remove {NAME}",
    ]
    assert computer.json(".qwen/settings.json") == {"mcpServers": {"other": {"httpUrl": "x"}}}
    assert "removed  Qwen Code (~/.qwen/settings.json)" in said


def test_adds_kiro_with_its_cli_and_with_a_key_or_the_ide_in_its_file(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["kiro-cli"])
    run(computer)
    assert computer.ran == [f"kiro-cli mcp add --name {NAME} --url {URL} --scope global"]

    keyed = Computer(_sub(tmp_path, "b"), ["kiro-cli"])
    run(keyed, key=KEY)
    assert keyed.ran == []
    assert keyed.json(".kiro/settings/mcp.json") == {
        "mcpServers": {NAME: {"url": URL, "headers": HEADERS}}
    }

    ide = Computer(_sub(tmp_path, "c"), []).file(
        ".kiro/settings/mcp.json", json.dumps({"mcpServers": {"other": {"url": "x"}}})
    )
    _, said = run(ide, ["y"])
    assert ide.json(".kiro/settings/mcp.json")["mcpServers"] == {
        "other": {"url": "x"},
        NAME: {"url": URL},
    }
    assert (ide.home / ".kiro/settings/mcp.json.bak").exists()
    assert "added    Kiro (~/.kiro/settings/mcp.json)" in said


def test_takes_kiros_server_out_with_its_cli_where_listed_else_from_its_file(
    tmp_path: Path,
) -> None:
    cli = Computer(_sub(tmp_path, "a"), ["kiro-cli"], {"kiro-cli mcp": "alexein (global)"})
    run(cli, remove=True)
    assert cli.ran == [f"kiro-cli mcp remove --name {NAME} --scope global"]

    ide = Computer(_sub(tmp_path, "b"), []).file(
        ".kiro/settings/mcp.json", json.dumps({"mcpServers": {NAME: {"url": URL}}})
    )
    run(ide, remove=True)
    assert ide.json(".kiro/settings/mcp.json") == {}


def test_writes_zeds_entry_keeping_its_comments_and_takes_it_out_again(tmp_path: Path) -> None:
    theirs = (
        "// Zed settings\n//\n// For information on how to configure Zed, see the docs.\n{\n"
        '  "theme": "One Dark", // mine\n  "context_servers": {\n'
        '    "other": { "url": "https://x.test/mcp" },\n  },\n}\n'
    )
    computer = Computer(tmp_path, []).file(".config/zed/settings.json", theirs)
    code, said = run(computer)
    assert code == 0
    written = computer.text(".config/zed/settings.json")
    assert "// For information on how to configure Zed, see the docs." in written
    assert '"theme": "One Dark", // mine' in written
    assert f'"{NAME}": {{\n      "url": "{URL}"\n    }},' in written
    assert computer.text(".config/zed/settings.json.bak") == theirs
    assert "added    Zed (~/.config/zed/settings.json)" in said

    _, again = run(computer)
    assert re.search(r"has\s+Zed", again)
    run(computer, remove=True)
    assert computer.text(".config/zed/settings.json") == theirs


def test_refuses_a_zed_settings_file_it_cannot_read(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["zed"]).file(".config/zed/settings.json", '{ "theme": ')
    code, said = run(computer)
    assert code == 1
    assert computer.text(".config/zed/settings.json") == '{ "theme": '
    assert "change it by hand" in said


def test_gives_muse_code_its_server_with_the_schema_version_it_needs(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["muse"])
    code, said = run(computer, ["y", "y"])
    assert code == 0
    assert computer.json(".config/muse/settings.json") == {
        "schema_version": 1,
        "mcp_servers": {NAME: {"transport": "streamable_http", "url": URL}},
    }
    assert computer.attached == [f"muse mcp login {NAME}"]
    assert "added    Muse Code (~/.config/muse/settings.json)" in said

    theirs = Computer(_sub(tmp_path, "b"), []).file(
        ".config/muse/settings.json",
        json.dumps(
            {"schema_version": 1, "model": "x", "mcp_servers": {"other": {"transport": "stdio"}}}
        ),
    )
    run(theirs, key=KEY)
    assert theirs.json(".config/muse/settings.json") == {
        "schema_version": 1,
        "model": "x",
        "mcp_servers": {
            "other": {"transport": "stdio"},
            NAME: {"transport": "streamable_http", "url": URL, "headers": HEADERS},
        },
    }
    run(theirs, remove=True)
    assert theirs.json(".config/muse/settings.json")["mcp_servers"] == {
        "other": {"transport": "stdio"}
    }


def test_writes_amps_kilos_and_junies_settings(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["amp", "kilo", "junie"]).file(
        ".config/kilo/kilo.jsonc", '{\n  // mine\n  "model": "x",\n}\n'
    )
    code, _ = run(computer)
    assert code == 0
    assert computer.json(".config/amp/settings.json") == {"amp.mcpServers": {NAME: {"url": URL}}}
    kilo = computer.text(".config/kilo/kilo.jsonc")
    assert "// mine" in kilo and '"type": "remote"' in kilo
    assert computer.json(".junie/mcp/mcp.json") == {"mcpServers": {NAME: {"url": URL}}}

    keyed = Computer(_sub(tmp_path, "b"), ["amp", "kilo", "junie"])
    run(keyed, key=KEY)
    assert keyed.json(".config/amp/settings.json")["amp.mcpServers"][NAME]["headers"] == HEADERS
    assert keyed.json(".config/kilo/kilo.jsonc")["mcp"][NAME] == {
        "type": "remote",
        "url": URL,
        "enabled": True,
        "oauth": False,
        "headers": HEADERS,
    }
    assert keyed.json(".junie/mcp/mcp.json")["mcpServers"][NAME]["headers"] == HEADERS

    run(keyed, remove=True)
    assert keyed.json(".config/amp/settings.json") == {}
    assert keyed.json(".config/kilo/kilo.jsonc") == {}
    assert keyed.json(".junie/mcp/mcp.json") == {}


def test_finds_the_agents_without_a_command_by_their_settings_folders(tmp_path: Path) -> None:
    computer = Computer(tmp_path, [])
    for path in (
        ".config/zed/settings.json",
        ".config/muse/x",
        ".config/amp/x",
        ".config/kilo/kilo.json",
        ".junie/x",
        ".kiro/x",
    ):
        computer.file(path, "{}")
    _, said = run(computer, listing=True)
    for name in ("Zed", "Muse Code", "Amp", "Kilo Code", "Junie", "Kiro"):
        assert re.search(rf"found\s+{name}", said)


def test_says_what_each_new_agent_would_get_with_dry_run(tmp_path: Path) -> None:
    commands = ["grok", "kiro-cli", "zed", "muse", "amp", "droid", "kilo", "junie", "qwen", "cline"]
    computer = Computer(tmp_path, commands)
    _, said = run(computer, dry_run=True)
    assert computer.ran == []
    assert not (computer.home / ".config").exists()
    assert (
        f"would    add Grok Build terminal, with {GROK_INSTALL}; if that fails, "
        f"grok mcp add --transport http {NAME} {URL}"
    ) in said
    assert (
        f"would    add Kiro, with kiro-cli mcp add --name {NAME} --url {URL} --scope global" in said
    )
    assert "would    add Zed, with an alexein entry in ~/.config/zed/settings.json" in said
    assert (
        "would    add Muse Code, with an alexein entry in ~/.config/muse/settings.json, then "
        "Alexein's memory skill in ~/.agents/skills" in said
    )
    assert "would    add Amp, with an alexein entry in ~/.config/amp/settings.json" in said
    assert "would    add Kilo Code, with an alexein entry in ~/.config/kilo/kilo.jsonc" in said
    assert "would    add Junie, with an alexein entry in ~/.junie/mcp/mcp.json" in said


def test_keeps_a_comment_on_the_line_before_alexeins_entry_when_it_takes_it_out(
    tmp_path: Path,
) -> None:
    computer = Computer(tmp_path, ["zed"]).file(
        ".config/zed/settings.json",
        '{\n  "context_servers": {\n    "other": {}, // keep me\n'
        '    "alexein": { "url": "u" }\n  },\n}\n',
    )
    code, _ = run(computer, remove=True)
    assert code == 0
    assert computer.text(".config/zed/settings.json") == (
        '{\n  "context_servers": {\n    "other": {} // keep me\n  },\n}\n'
    )


def test_puts_muse_codes_skill_in_place_only_once_its_settings_are_edited(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["muse"]).file(".config/muse/settings.json", '{ "x": ')
    code, said = run(computer)
    assert code == 1
    assert not connecting.skill_path(computer).exists()
    assert "change it by hand" in said


def test_masks_the_key_in_what_a_failing_command_printed(tmp_path: Path) -> None:
    computer = Echoing(_sub(tmp_path, "a"), ["grok", "cline", "openclaw"])
    computer.failing.update({"grok", "cline", "openclaw"})
    code, said = run(computer, key=KEY)
    assert code == 1
    assert KEY not in said
    assert (
        f"failed   Grok Build terminal: error: grok mcp add --transport http {NAME} {URL} "
        "--header Authorization: Bearer ax_*** --header X-Alexein-User: me"
    ) in said
    assert '"headers":{"Authorization":"Bearer ax_***"' in said

    removing = Echoing(_sub(tmp_path, "b"), ["grok"], {"grok mcp": "alexein  http"})
    removing.failing.add("grok")
    _, said = run(removing, remove=True)
    assert f"failed   Grok Build terminal: error: grok mcp remove {NAME}" in said


def test_makes_a_settings_file_holding_a_key_readable_by_its_owner_alone_even_one_that_was_not(
    tmp_path: Path,
) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["zed", "cursor", "junie"]).file(
        ".junie/mcp/mcp.json", '{ "mcpServers": {} }'
    )
    (computer.home / ".junie/mcp/mcp.json").chmod(0o644)
    run(computer, key=KEY)

    def mode(path: str) -> int:
        return (computer.home / path).stat().st_mode & 0o777

    assert mode(".config/zed/settings.json") == 0o600
    assert mode(".cursor/mcp.json") == 0o600
    assert mode(".junie/mcp/mcp.json") == 0o600

    signed_in = Computer(_sub(tmp_path, "b"), ["zed"])
    run(signed_in)
    assert (signed_in.home / ".config/zed/settings.json").stat().st_mode & 0o777 == 0o644


def test_names_qwen_codes_settings_in_a_remove_dry_run(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["qwen"], {"qwen mcp": "alexein"})
    _, said = run(computer, remove=True, dry_run=True)
    assert (
        "would    remove Qwen Code, with its alexein entry taken out of ~/.qwen/settings.json"
        in said
    )


def test_finds_zeds_settings_where_each_system_keeps_them(tmp_path: Path) -> None:
    windows = Computer(_sub(tmp_path, "w"), ["zed"])
    windows.platform = "win32"
    windows.env = {"APPDATA": str(windows.home / "AppData" / "Roaming")}
    _, said = run(windows, dry_run=True)
    where = str(Path("~") / "AppData" / "Roaming" / "Zed" / "settings.json")
    assert f"would    add Zed, with an alexein entry in {where}" in said
    for platform, folder in (("linux", "xdg"), ("darwin", ".config")):
        computer = Computer(_sub(tmp_path, platform), ["zed"])
        computer.platform = platform
        computer.env = {"XDG_CONFIG_HOME": str(computer.home / "xdg")}
        _, said = run(computer, dry_run=True)
        assert f"would    add Zed, with an alexein entry in ~/{folder}/zed/settings.json" in said


def test_runs_an_exe_as_it_is_and_an_npm_shim_through_cmd_with_each_argument_whole() -> None:
    header = ["--header", "Authorization: Bearer k"]
    assert connecting.windows_command("C:\\bin\\grok.exe", header) == [
        "C:\\bin\\grok.exe",
        *header,
    ]
    args = ["mcp", "set", NAME, '{"url":"u","headers":{"Authorization":"Bearer k"}}']
    line = connecting.windows_command(
        "C:\\npm\\openclaw.cmd",
        [*args, 'a\\"b', "c\\", "50%"],
        "C:\\Windows\\system32\\cmd.exe",
    )
    assert line == (
        'C:\\Windows\\system32\\cmd.exe /d /e:on /v:off /s /c ""C:\\npm\\openclaw.cmd" "mcp" '
        f'"set" "{NAME}" "{{""url"":""u"",""headers"":{{""Authorization"":""Bearer k""}}}}" '
        '"a\\\\""b" "c\\\\" "50%%cd:~,%""'
    )
    with pytest.raises(ValueError):
        connecting.windows_command("x.cmd", ["a\nb"])


# --------------------------------------------------- OpenCode's and OpenClaw's plugins (0.8) --


def test_installs_the_opencode_and_openclaw_plugins_which_sign_themselves_in(
    tmp_path: Path,
) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["opencode", "openclaw"])
    code, said = run(computer)
    assert code == 0
    assert computer.ran == [
        "opencode plugin add @alexein/opencode",
        "openclaw plugins install npm:@alexein/openclaw",
    ]
    assert "added    OpenCode (the Alexein AI plugin)" in said
    assert re.search(
        r"OpenCode\s+start OpenCode and allow the sign-in in your browser "
        r"\(or run /alexein-sign-in\)",
        said,
    )
    assert re.search(r"OpenClaw\s+send /alexein sign-in to your agent", said)

    # At a terminal, OpenClaw's install runs there, for the person to review what it asks for.
    asked = Computer(_sub(tmp_path, "b"), ["openclaw"])
    run(asked, ["y"])
    assert asked.attached == ["openclaw plugins install npm:@alexein/openclaw"]
    assert asked.ran == []


def test_takes_out_the_server_an_earlier_connect_added_before_the_plugin(tmp_path: Path) -> None:
    other = {"type": "remote", "url": "https://x.test/mcp"}
    computer = Computer(
        _sub(tmp_path, "a"),
        ["opencode", "openclaw"],
        {"opencode mcp": "alexein  connected", "openclaw mcp": "alexein"},
    ).file(
        ".config/opencode/opencode.json",
        json.dumps({"mcp": {"servers": {NAME: {"type": "remote", "url": URL}, "other": other}}}),
    )
    _, said = run(computer, force=True)
    assert computer.json(".config/opencode/opencode.json") == {"mcp": {"servers": {"other": other}}}
    assert computer.ran == [
        "opencode plugin add @alexein/opencode",
        f"openclaw mcp unset {NAME}",
        "openclaw plugins install npm:@alexein/openclaw",
    ]
    assert "added    OpenClaw (the Alexein AI plugin)" in said

    again = Computer(
        _sub(tmp_path, "b"),
        ["openclaw"],
        {"openclaw plugins": "alexein  loaded", "openclaw mcp": "alexein (plugin)"},
    )
    # Where the plugin is in already, it is updated, even with --force, and the server listed is
    # its own: there is none of connect's to take out.
    run(again, force=True)
    assert again.ran == [f"openclaw plugins update {NAME}"]


def test_installs_opencodes_plugin_where_its_settings_hold_comments_keeping_them(
    tmp_path: Path,
) -> None:
    commented = Computer(_sub(tmp_path, "a"), ["opencode"]).file(
        ".config/opencode/opencode.json", '{\n  // my config\n  "theme": "x",\n}\n'
    )
    code, _ = run(commented)
    assert code == 0
    assert commented.ran == ["opencode plugin add @alexein/opencode"]
    assert not (commented.home / ".config/opencode/opencode.json.bak").exists()

    earlier = Computer(_sub(tmp_path, "b"), ["opencode"], {"opencode mcp": "alexein  connected"})
    earlier.file(
        ".config/opencode/opencode.json",
        '{\n  // my config\n  "mcp": {\n    "other": {}, // keep\n'
        '    "alexein": { "type": "remote" },\n  },\n}\n',
    )
    run(earlier, force=True)
    assert earlier.text(".config/opencode/opencode.json") == (
        '{\n  // my config\n  "mcp": {\n    "other": {}, // keep\n  },\n}\n'
    )
    assert earlier.ran == ["opencode plugin add @alexein/opencode"]


def test_adds_the_server_alone_where_a_plugin_does_not_install(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["opencode", "openclaw"])
    computer.failing.update({"opencode plugin", "openclaw plugins"})
    code, said = run(computer, ["y", "n", "n"])
    assert code == 0
    assert computer.ran == [
        "opencode plugin add @alexein/opencode",
        f"opencode mcp add --global --url {URL} {NAME}",
        f'openclaw mcp set {NAME} {{"url":"{URL}","transport":"streamable-http","auth":"oauth"}}',
    ]
    assert "openclaw plugins install npm:@alexein/openclaw" in computer.attached
    assert (
        "added    OpenCode (opencode mcp add: the plugin did not install (Error: not signed in))"
        in said
    )
    assert re.search(r"OpenCode\s+run opencode mcp auth alexein", said)
    assert "Sign in to OpenCode now?" in said
    assert "openclaw plugins failed" in said
    assert re.search(r"OpenClaw\s+run openclaw mcp login alexein", said)


def test_takes_the_plugins_out_of_opencode_and_openclaw(tmp_path: Path) -> None:
    computer = Computer(
        tmp_path,
        ["opencode", "openclaw"],
        {"opencode plugin": "alexein  npm", "openclaw plugins": "alexein  loaded"},
    )
    code, _ = run(computer, remove=True)
    assert code == 0
    assert computer.ran == [
        "opencode plugin remove @alexein/opencode",
        f"openclaw plugins uninstall {NAME}",
    ]


def test_says_what_opencode_and_openclaw_would_get_with_dry_run(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["opencode", "openclaw"]).file(
        ".config/opencode/opencode.json",
        json.dumps({"mcp": {NAME: {"type": "remote", "url": URL}}}),
    )
    _, said = run(computer, dry_run=True)
    assert computer.ran == []
    assert NAME in computer.json(".config/opencode/opencode.json")["mcp"]
    assert (
        "would    add OpenCode, with the alexein server connect added before taken out of its "
        "settings, then opencode plugin add @alexein/opencode; if that fails, opencode mcp add "
        f"--global --url {URL} {NAME}" in said
    )
    assert (
        "would    add OpenClaw, with openclaw plugins install npm:@alexein/openclaw; "
        "if that fails, openclaw mcp set" in said
    )


# ------------------------------------------------------------------------ the memory skill --


def test_ships_the_same_memory_skill_as_the_node_cli() -> None:
    node = Path(__file__).parents[2] / "cli-js" / "hooks" / "memory-skill.md"
    if not node.exists():
        pytest.skip("the Node CLI is not beside this one")
    shipped = Path(connecting.__file__).parent / "memory-skill.md"
    assert shipped.read_text() == node.read_text()


def test_gives_codex_the_memory_skill_named_as_codex_needs(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["codex"])
    run(computer)
    skill = connecting.skill_path(computer)
    assert skill == computer.home / ".agents" / "skills" / "alexein-memory" / "SKILL.md"
    assert skill.read_text().startswith("---\nname: alexein-memory\ndescription: ")
    assert skill.read_text() == connecting.skill_text()
    assert computer.ran == [f"codex mcp add {NAME} --url {URL}"]

    # An older copy is replaced; a skill of the person's own under that name is left as it is.
    skill.write_text(connecting.skill_text().replace("Save as you go", "Save"))
    run(computer, force=True)
    assert skill.read_text() == connecting.skill_text()
    skill.write_text("---\nname: alexein-memory\n---\nmine\n")
    run(computer, force=True)
    assert skill.read_text() == "---\nname: alexein-memory\n---\nmine\n"

    _, dry = run(Computer(_sub(tmp_path, "b"), ["codex"]), dry_run=True)
    assert "would    add Codex, with Alexein's memory skill in ~/.agents/skills, then codex" in dry

    keyed = Computer(_sub(tmp_path, "c"), ["codex"])
    run(keyed, key=KEY)
    assert not connecting.skill_path(keyed).exists()


def test_takes_the_skill_out_with_codex_unless_muse_code_has_alexein(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["codex"])
    run(computer)
    listed = Computer(_sub(tmp_path, "b"), ["codex"], {"codex mcp": "alexein  https://..."})
    listed.home = computer.home
    _, said = run(listed, remove=True)
    assert listed.ran == [f"codex mcp remove {NAME}"]
    assert not connecting.skill_path(computer).exists()
    assert "removed  Codex (codex mcp remove, ~/.agents/skills/alexein-memory)" in said

    both = Computer(_sub(tmp_path, "c"), ["codex", "muse"], {"codex mcp": "alexein  https://..."})
    run(both)
    assert connecting.skill_path(both).exists()
    run(both, remove=True, only=["codex"])
    assert both.ran[-1] == f"codex mcp remove {NAME}"
    assert connecting.skill_path(both).exists()


def test_gives_muse_code_the_memory_skill_and_takes_it_out_with_it(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["muse"])
    run(computer)
    assert connecting.skill_path(computer).read_text() == connecting.skill_text()
    _, said = run(computer, remove=True)
    assert not connecting.skill_path(computer).exists()
    assert (
        "removed  Muse Code (~/.config/muse/settings.json, ~/.agents/skills/alexein-memory)" in said
    )


# ------------------------------------------------------ beside the plugins and other runs --

PLUGIN = "alexein-ai  node  ~/.codex/plugins/cache/alexein/alexein/0.3.6/scripts/x.mjs"


def _js_hooks(home: Path, theirs: dict[str, Any]) -> dict[str, Any]:
    """Codex's hooks file as `@alexein/cli connect` leaves it, with a hook of the person's own."""
    script = home / ".alexein" / "hooks" / "alexein_hooks.mjs"

    def ours(action: str, timeout: int = 10) -> dict[str, Any]:
        command = f'node "{script}" run codex {action}'
        return {"hooks": [{"type": "command", "command": command, "timeout": timeout}]}

    return {
        "hooks": {
            "Stop": [{"hooks": [theirs]}, ours("stop")],
            "SessionStart": [{"matcher": "startup|resume|clear|compact", **ours("session-start")}],
            "UserPromptSubmit": [ours("prompt")],
            "PostToolUse": [ours("tool")],
            "PreCompact": [ours("flush")],
            "SessionEnd": [ours("flush", 2)],
        }
    }


def test_finds_the_codex_plugin_and_adds_nothing_beside_it_even_with_force(
    tmp_path: Path,
) -> None:
    computer = Computer(tmp_path, ["codex"], {"codex mcp": PLUGIN})
    _, listed = run(computer, listing=True)
    assert re.search(r"has\s+Codex", listed)
    code, said = run(computer, force=True)
    assert code == 0
    assert computer.ran == []
    assert re.search(r"skipped\s+Codex: has the Alexein AI plugin", said)


def test_takes_out_the_hooks_the_node_cli_added_and_says_the_plugin_stays(tmp_path: Path) -> None:
    theirs = {"type": "command", "command": "python3 ~/.codex/hooks/lint.py"}
    listed = {"codex mcp": f"alexein  node ...\n{PLUGIN}"}
    computer = Computer(tmp_path, ["codex"], listed)
    computer.file(".codex/hooks.json", json.dumps(_js_hooks(computer.home, theirs), indent=2))
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.ran == [f"codex mcp remove {NAME}"]
    assert computer.json(".codex/hooks.json") == {"hooks": {"Stop": [{"hooks": [theirs]}]}}
    assert re.search(r"removed\s+Codex \(codex mcp remove, ~/\.codex/hooks\.json\)", said)
    assert re.search(r"skipped\s+Codex: its Alexein AI plugin stays", said)


def test_finds_and_takes_out_the_node_clis_hooks_alone_after_its_server_went(
    tmp_path: Path,
) -> None:
    computer = Computer(tmp_path, ["codex"])
    computer.file(".codex/hooks.json", json.dumps(_js_hooks(computer.home, {"command": "x"})))
    _, listed = run(computer, listing=True)
    assert re.search(r"found\s+Codex", listed)
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.ran == []
    assert "removed  Codex (~/.codex/hooks.json)" in said
    assert computer.json(".codex/hooks.json") == {
        "hooks": {"Stop": [{"hooks": [{"command": "x"}]}]}
    }
    _, again = run(computer, remove=True)
    assert "nothing to take out" in again


def test_sees_alexein_in_a_vscode_cursor_or_devin_file_with_comments(tmp_path: Path) -> None:
    vscode = (
        '{\n  // my servers\n  "servers": {\n    "alexein": { "url": "x" },\n'
        '    "github": { "url": "y" }\n  }\n}\n'
    )
    cursor = '{\n\t// mine\n\t"mcpServers": {\n\t\t"other": { "url": "y" }\n\t}\n}\n'
    computer = (
        Computer(tmp_path, ["code"])
        .file(".config/Code/User/mcp.json", vscode)
        .file(".cursor/mcp.json", cursor)
    )
    assert re.search(r"has\s+VS Code", run(computer, listing=True, only=["vscode"])[1])
    assert run(computer, only=["cursor"])[0] == 0
    assert computer.text(".cursor/mcp.json") == (
        '{\n\t// mine\n\t"mcpServers": {\n\t\t"alexein": {\n\t\t\t"url": "'
        + URL
        + '"\n\t\t},\n\t\t"other": { "url": "y" }\n\t}\n}\n'
    )
    code, said = run(computer, remove=True)
    assert code == 0
    assert computer.text(".config/Code/User/mcp.json") == (
        '{\n  // my servers\n  "servers": {\n    "github": { "url": "y" }\n  }\n}\n'
    )
    assert computer.text(".cursor/mcp.json") == cursor
    assert re.search(r"removed\s+VS Code", said)
    assert re.search(r"removed\s+Grok Build", said)


class Offline(Computer):
    """A computer where git cannot reach GitHub: Claude Code's marketplace add fails as git
    does, its useful line first and advice after it."""

    def run(self, command: str, args: Sequence[str]) -> Ran:
        done = super().run(command, args)
        if command == "claude" and list(args[:2]) == ["plugin", "marketplace"]:
            return Ran(
                1,
                "Cloning into '/x/marketplaces/alexein'...\n"
                "fatal: unable to access 'https://github.com/Alexein-AI/claude-plugins.git/': "
                "Failed to connect to 127.0.0.1 port 9\n"
                "Please make sure you have the correct access rights\n"
                "and the repository exists.",
            )
        return done


def test_adds_claude_codes_server_alone_where_its_plugin_does_not_install(tmp_path: Path) -> None:
    computer = Offline(tmp_path, ["claude"])
    code, said = run(computer, ["y", "y"])
    assert code == 0
    assert computer.ran == [
        "claude plugin marketplace add Alexein-AI/claude-plugins",
        f"claude mcp add --transport http --scope user {NAME} {URL}",
    ]
    assert (
        "added    Claude Code (claude mcp add: the plugin did not install (fatal: unable to "
        "access 'https://github.com/Alexein-AI/claude-plugins.git/': Failed to connect to "
        "127.0.0.1 port 9))"
    ) in said
    assert "and the repository exists" not in said
    assert computer.attached == [f"claude mcp login {NAME}"]


def test_takes_a_server_out_of_claude_code_when_the_plugin_goes_in(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["claude"], {"claude mcp": "alexein:\n  Scope: User config"})
    run(computer, force=True)
    assert computer.ran == [
        f"claude mcp remove --scope user {NAME}",
        "claude plugin marketplace add Alexein-AI/claude-plugins",
        "claude plugin install alexein@alexein",
    ]


def test_says_to_add_the_server_alone_where_copilots_or_antigravitys_plugin_fails(
    tmp_path: Path,
) -> None:
    computer = Computer(tmp_path, ["copilot", "agy"])
    computer.failing = {"copilot plugin install", "agy plugin"}
    code, said = run(computer)
    assert code == 1
    assert (
        "failed   GitHub Copilot CLI: Error: not signed in; "
        "run connect again with --no-plugin to add the server alone"
    ) in said
    assert "failed   Antigravity: Error: not signed in; run connect again with --no-plugin" in said


def test_points_the_servers_at_another_address_with_alexein_mcp_url(tmp_path: Path) -> None:
    staging = "https://staging-api.alexein.ai/v1/mcp"
    computer = Computer(tmp_path, ["claude", "codex"]).file(".cursor/mcp.json", "{}")
    computer.env = {"ALEXEIN_MCP_URL": staging}
    code, said = run(computer)
    assert code == 0
    assert computer.ran == [
        f"claude mcp add --transport http --scope user {NAME} {staging}",
        f"codex mcp add {NAME} --url {staging}",
    ]
    assert computer.json(".cursor/mcp.json")["mcpServers"][NAME] == {"url": staging}
    assert f"Servers go to {staging} (ALEXEIN_MCP_URL), and no plugins." in said
    for bad in ("staging", "http://203.0.113.9:8080/v1/mcp", "https://a b", "ftp://x"):
        computer.env = {"ALEXEIN_MCP_URL": bad}
        assert run(computer)[0] == 2
    computer.env = {"ALEXEIN_MCP_URL": "http://localhost:8000/v1/mcp"}
    assert run(computer, only=["cursor"])[0] == 0


def test_counts_alexein_there_under_the_switch_only_where_it_points_at_that_address(
    tmp_path: Path,
) -> None:
    staging = "https://staging-api.alexein.ai/v1/mcp"
    listed = {
        "claude mcp": f"alexein:\n  Scope: User config\n  Type: http\n  URL: {URL}",
        "gemini mcp": f"alexein: {URL} (http)",
    }
    computer = Computer(_sub(tmp_path, "a"), ["claude", "gemini"], listed).file(
        ".cursor/mcp.json", json.dumps({"mcpServers": {NAME: {"url": URL}}})
    )
    computer.env = {"ALEXEIN_MCP_URL": staging}
    code, said = run(computer)
    assert code == 0
    assert re.search(r"found\s+Claude Code \(alexein at another address\)", said)
    assert "Every tool found has Alexein already" not in said
    assert computer.ran == [
        f"claude mcp remove --scope user {NAME}",
        f"claude mcp add --transport http --scope user {NAME} {staging}",
        f"gemini mcp add --transport http --scope user {NAME} {staging}",
    ]
    assert computer.json(".cursor/mcp.json")["mcpServers"][NAME] == {"url": staging}

    moved = Computer(_sub(tmp_path, "b"), ["gemini"], {"gemini mcp": f"alexein: {staging} (http)"})
    moved.env = {"ALEXEIN_MCP_URL": staging}
    assert re.search(r"has\s+Gemini CLI", run(moved, listing=True)[1])


def test_makes_the_file_gemini_qwen_and_cline_write_a_key_into_owner_only(tmp_path: Path) -> None:
    files = (
        ".gemini/settings.json",
        ".qwen/settings.json",
        ".cline/data/settings/cline_mcp_settings.json",
    )
    computer = Computer(_sub(tmp_path, "a"), ["gemini", "qwen", "cline"])
    for f in files:
        computer.file(f, "{}")
        (computer.home / f).chmod(0o644)
    assert run(computer, key=KEY)[0] == 0
    for f in files:
        assert (computer.home / f).stat().st_mode & 0o777 == 0o600, f

    signed_in = Computer(_sub(tmp_path, "b"), ["gemini"]).file(".gemini/settings.json", "{}")
    (signed_in.home / ".gemini/settings.json").chmod(0o644)
    run(signed_in)
    assert (signed_in.home / ".gemini/settings.json").stat().st_mode & 0o777 == 0o644


def test_writes_through_a_dangling_symlink_and_keeps_a_hard_link(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), [])
    (computer.home / ".cursor").mkdir()
    (computer.home / "dotfiles/cursor").mkdir(parents=True)
    (computer.home / ".cursor/mcp.json").symlink_to("../dotfiles/cursor/mcp.json")
    assert run(computer)[0] == 0
    assert (computer.home / ".cursor/mcp.json").is_symlink()
    assert computer.json("dotfiles/cursor/mcp.json")["mcpServers"][NAME] == {"url": URL}

    linked = Computer(_sub(tmp_path, "b"), []).file("dotfiles/mcp.json", '{ "mcpServers": {} }')
    (linked.home / ".cursor").mkdir()
    (linked.home / ".cursor/mcp.json").hardlink_to(linked.home / "dotfiles/mcp.json")
    assert run(linked)[0] == 0
    assert (linked.home / ".cursor/mcp.json").stat().st_nlink == 2
    assert linked.json("dotfiles/mcp.json")["mcpServers"][NAME] == {"url": URL}
    run(linked, remove=True)
    assert linked.json("dotfiles/mcp.json") == {}
    assert (linked.home / "dotfiles/mcp.json").stat().st_nlink == 2


def test_does_not_take_a_server_named_like_the_plugin_for_it(tmp_path: Path) -> None:
    listed = {"codex mcp": "alexein-ai-dev  http://localhost:8000/v1/mcp"}
    computer = Computer(tmp_path, ["codex"], listed)
    assert re.search(r"found\s+Codex", run(computer, listing=True)[1])


def test_keeps_a_symlink_a_files_own_mode_and_a_read_only_file_as_it_is(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), []).file("dotfiles/mcp.json", '{ "mcpServers": {} }')
    (computer.home / ".cursor").mkdir()
    (computer.home / ".cursor/mcp.json").symlink_to(computer.home / "dotfiles/mcp.json")
    (computer.home / "dotfiles/mcp.json").chmod(0o640)
    run(computer)
    assert (computer.home / ".cursor/mcp.json").is_symlink()
    assert computer.json("dotfiles/mcp.json")["mcpServers"][NAME] == {"url": URL}
    assert (computer.home / "dotfiles/mcp.json").stat().st_mode & 0o777 == 0o640
    assert sorted(p.name for p in (computer.home / "dotfiles").iterdir()) == ["mcp.json"]
    assert (computer.home / ".cursor/mcp.json.bak").exists()

    fixed = Computer(_sub(tmp_path, "b"), []).file(".cursor/mcp.json", "{}")
    (fixed.home / ".cursor/mcp.json").chmod(0o444)
    code, said = run(fixed)
    assert code == 1
    assert fixed.text(".cursor/mcp.json") == "{}"
    assert "mcp.json is read-only; change it by hand" in said


RACER = """
import sys
from pathlib import Path
from alexein_cli.connect import ConnectOptions, LocalHost, connect
from alexein_cli.ui import Console

home, times = sys.argv[1], int(sys.argv[2])
host = LocalHost()
host.home = Path(home)
quiet = Console(yes=True, out=lambda _: None)
failed = 0
for i in range(times):
    o = ConnectOptions(only=["cursor"], force=True, remove=i % 2 == 1)
    failed += connect(o, quiet, host)
sys.exit(1 if failed else 0)
"""


def test_keeps_the_persons_other_servers_when_several_runs_edit_one_file(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".cursor").mkdir(parents=True)
    path = home / ".cursor" / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"other": {"url": "https://x.test/mcp"}}}))
    for _ in range(3):
        runs = [subprocess.Popen([sys.executable, "-c", RACER, str(home), "20"]) for _ in range(3)]
        assert [r.wait(timeout=120) for r in runs] == [0, 0, 0]
        assert json.loads(path.read_text())["mcpServers"]["other"] == {"url": "https://x.test/mcp"}
    # Nothing left behind: no lock, no half-written copy.
    assert sorted(p.name for p in (home / ".cursor").iterdir()) == ["mcp.json", "mcp.json.bak"]


def _plugged(tmp: Path) -> Computer:
    """A computer whose tools all have Alexein's plugin installed by an earlier connect."""
    return Computer(
        tmp,
        ["claude", "copilot", "agy", "opencode", "openclaw", "grok"],
        {
            "claude plugin": "  ❯ alexein@alexein\n    Version: 0.3.8",  # noqa: RUF001
            "copilot mcp": "alexein-ai (plugin)",
            "copilot plugin": "alexein-ai@alexein-ai",
            "agy plugin": "alexein-ai",
            "opencode plugin": "@alexein/opencode",
            "openclaw plugins": "alexein  loaded",
            "grok plugin": "alexein-68617f37: alexein [git]",
        },
    )


def test_updates_alexeins_plugin_where_it_is_there_with_each_tools_own_commands(
    tmp_path: Path,
) -> None:
    computer = _plugged(tmp_path)
    code, said = run(computer, ["y"])
    assert code == 0
    assert (
        "Update Alexein AI in Claude Code, GitHub Copilot CLI, OpenCode, OpenClaw, "
        "Grok Build terminal? [y/N] y"
    ) in said
    assert computer.ran == [
        "claude plugin marketplace update alexein",
        "claude plugin update alexein@alexein",
        "copilot plugin marketplace update alexein-ai",
        "copilot plugin update alexein-ai@alexein-ai",
        "opencode plugin update @alexein/opencode",
        f"grok plugin update {NAME}",
    ]
    # OpenClaw's update runs in the terminal, as its install does: it may ask to confirm.
    assert computer.attached == [f"openclaw plugins update {NAME}"]
    assert "updated  Claude Code (the Alexein AI plugin)" in said
    assert "updated  Grok Build terminal (the Alexein AI plugin)" in said
    assert (
        "skipped  Antigravity: its CLI has no command that updates a plugin: "
        "run agy plugin uninstall alexein-ai, then connect again"
    ) in said
    assert "Start a new session in each tool updated" in said
    # Signed in already: no sign-in lines.
    assert "Sign in to Alexein" not in said


def test_says_what_an_update_would_run_with_dry_run_and_adds_beside_it(tmp_path: Path) -> None:
    computer = _plugged(_sub(tmp_path, "a"))
    computer.commands.append("gemini")
    _, said = run(computer, dry_run=True)
    assert computer.ran == []
    assert (
        "would    update Claude Code, with claude plugin marketplace update alexein && "
        "claude plugin update alexein@alexein, then auto-update on in ~/.claude/settings.json"
    ) in said
    assert (
        f"would    add Gemini CLI, with gemini mcp add --transport http --scope user {NAME}" in said
    )

    asked = _plugged(_sub(tmp_path, "b"))
    asked.commands.append("gemini")
    _, answered = run(asked, ["y"])
    assert (
        "Add Alexein AI to Gemini CLI, and update it in Claude Code, GitHub Copilot CLI, "
        "OpenCode, OpenClaw, Grok Build terminal?"
    ) in answered


def test_updates_no_plugin_with_no_plugin_or_a_key_and_leaves_a_server_alone(
    tmp_path: Path,
) -> None:
    options: dict[str, Any]
    for name, options in (("a", {"plugins": False}), ("b", {"key": KEY})):
        computer = _plugged(_sub(tmp_path, name))
        _, said = run(computer, **options)
        assert computer.ran == []
        assert "Every tool found has Alexein already. --force adds it again." in said
    server = Computer(_sub(tmp_path, "c"), ["claude"], {"claude mcp": "alexein:\n  Scope: User"})
    _, said = run(server)
    assert server.ran == []
    assert "Every tool found has Alexein already." in said


DECLARED = {
    "extraKnownMarketplaces": {
        "alexein": {"source": {"source": "github", "repo": "Alexein-AI/claude-plugins"}}
    },
    "theme": "dark",
}


def test_turns_on_auto_update_for_claude_codes_marketplace_unless_set(tmp_path: Path) -> None:
    computer = Computer(_sub(tmp_path, "a"), ["claude"]).file(
        ".claude/settings.json", json.dumps(DECLARED)
    )
    _, said = run(computer)
    assert "added    Claude Code (the Alexein AI plugin, auto-update on)" in said
    entry = {**DECLARED["extraKnownMarketplaces"]["alexein"], "autoUpdate": True}
    assert computer.json(".claude/settings.json") == {
        **DECLARED,
        "extraKnownMarketplaces": {"alexein": entry},
    }

    # On an update too, and in CLAUDE_CONFIG_DIR where it is set.
    moved = _plugged(_sub(tmp_path, "b"))
    moved.commands[1:] = []
    moved.env["CLAUDE_CONFIG_DIR"] = str(moved.home / "claude-config")
    moved.file("claude-config/settings.json", json.dumps(DECLARED))
    _, updated = run(moved)
    assert "updated  Claude Code (the Alexein AI plugin, auto-update on)" in updated
    marketplaces = moved.json("claude-config/settings.json")["extraKnownMarketplaces"]
    assert marketplaces["alexein"]["autoUpdate"] is True

    # Turned off by the person: left off. Not declared there: nothing is written.
    off = {"extraKnownMarketplaces": {"alexein": {**entry, "autoUpdate": False}}}
    theirs = Computer(_sub(tmp_path, "c"), ["claude"]).file(
        ".claude/settings.json", json.dumps(off)
    )
    _, kept = run(theirs)
    assert "added    Claude Code (the Alexein AI plugin)" in kept
    assert theirs.json(".claude/settings.json") == off
    bare = Computer(_sub(tmp_path, "d"), ["claude"])
    run(bare)
    assert not (bare.home / ".claude" / "settings.json").exists()


def test_turns_on_auto_update_for_copilots_marketplace_where_declared(tmp_path: Path) -> None:
    declared = (
        '{\n  // mine\n  "extraKnownMarketplaces": {\n    "alexein-ai": { "source": '
        '{ "source": "github", "repo": "Alexein-AI/copilot-plugin" } }\n  }\n}\n'
    )
    computer = Computer(tmp_path, ["copilot"]).file(".copilot/settings.json", declared)
    _, said = run(computer)
    assert "added    GitHub Copilot CLI (the Alexein AI plugin, auto-update on)" in said
    text = computer.text(".copilot/settings.json")
    assert "// mine" in text
    assert re.search(r'"autoUpdate": true', text)


def test_puts_this_versions_memory_skill_in_a_codex_that_has_alexein(tmp_path: Path) -> None:
    computer = Computer(tmp_path, ["codex"], {"codex mcp": f"{NAME}  {URL}"})
    skill = connecting.skill_path(computer)
    skill.parent.mkdir(parents=True)
    skill.write_text(connecting.skill_text().replace("Save as you go", "Save"))
    code, said = run(computer)
    assert code == 0
    assert "has      Codex" in said
    assert computer.ran == []
    assert "updated  Codex (Alexein's memory skill)" in said
    assert skill.read_text() == connecting.skill_text()
