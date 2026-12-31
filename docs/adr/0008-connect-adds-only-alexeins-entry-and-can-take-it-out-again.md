# 8. `connect` adds only Alexein's entry, and can take it out again

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

`connect` changes the settings of tools that people already use every day, beside servers, hooks and skills of their
own. A person must be able to run it twice, or undo it, without losing anything.

## Decision

Only the entry named `alexein`, the plugin and the files that `connect` wrote are added or removed. Anything else named
for Alexein is left, and the run says so. A server set for one project is never touched, a skill the person changed is
kept, and automatic updates are turned on only where the person has not chosen. Both CLIs know Alexein's hooks by the same
command, so each can remove what the other added. With another server address, plugins are left out, because a plugin's
server is always at Alexein's own address.

## Where it applies

### `integrations/cli-js/src/connect.ts`

- `import { spawnSync } from "node:child_process";`: `@alexein/cli connect`: Alexein AI's memory server added to the AI tools on this computer - Claude Code, Grok Build (formerly Cursor), VS Code, GitHub Copilot CLI, Codex, Gemini CLI, Antigravity, Devin Desktop, OpenCode, OpenClaw, Grok Build terminal, Kiro, Zed, Cline, Muse Code, Amp, Factory Droid, Kilo Code, Junie and Qwen Code - so each searches the person's memory and saves what it learns. Each tool is told through its own command where it has one (`claude mcp add`, `code --add-mcp`), so it writes its own settings; the others (Grok Build, Zed, Muse Code, Amp, Kilo Code, Junie, and Devin Desktop and Kiro without their CLIs) have their file edited, the `alexein` entry alone, after a copy of the file is kept. A file that may hold comments is edited in its text, so they stay. Where a tool has an Alexein AI plugin, the plugin goes in instead: the same server, and the guidance on when to search and save. Nothing is replaced that is already there, short of `--force`; but where Alexein's plugin is there, running `connect` again updates it with the tool's own command, and where `connect` put files in place (Codex's hooks script, the memory skill), it puts in the ones this version ships. Where the tool documents an opt-in to update a plugin by itself, it is turned on. `--remove` takes out what this adds - the plugin, the `alexein` server, or its entry in a file - through the tool's own command where it has one, and leaves anything else named for Alexein. Codex has no Alexein plugin to install, so it gets what a plugin carries: Alexein's hooks script (`hooks/alexein_hooks.mjs`, a copy of the plugins' own) put in `~/.alexein/hooks/`, its hooks in `~/.codex/hooks.json`, the memory tools as that script's local server, and the plugin's memory skill (`hooks/memory-skill.md`) in `~/.agents/skills/alexein-memory/`. The script signs in once, through the browser, for the hooks and the tools alike. The tools sign in to Alexein themselves, so no key is written anywhere. `--key` is for where nobody is there to sign in: then each gets the key in a header, and no plugin.
- `function autoUpdated([path, marketplace]: [string, string]): boolean {`: `autoUpdate: true` set on a marketplace's `extraKnownMarketplaces` entry, the opt-in Claude Code and Copilot CLI document for a marketplace the person added, so its plugins update at the start of a session. Only an entry that is there (the tool's `marketplace add` wrote it) and that the person has not set either way is changed. Whether it is on.
- `function placeSkill(host: Host): void {`: The memory skill put where Codex finds it, replaced when the shipped copy differs; a skill of the person's own under that name is left as it is.
- `function dropSkill(host: Host, except: "codex" | "muse"): string | undefined {`: The memory skill taken out of the person's skills, when `connect` put it there and no other tool it went to for still has Alexein (Codex and Muse Code share it): `except` is the one taken out.
- `const ours = (command: unknown) =>`: A hook command `connect` wrote: one that runs Alexein's script, wherever it is kept. Both CLIs know Alexein's hooks by it, whichever of them wrote them.
- `function dropCodexHooks(host: Host): string | undefined {`: Alexein's hooks taken out of Codex's hooks.json, with a copy; undefined when it has none. It is read again after: `--remove` never says the hooks went while any are left.
- `removal: (host) => {`: The plugin, and the server at the user scope `plan` adds it at: never a project's own.
- `const elsewhere = host.env.ALEXEIN_MCP_URL?.trim();`: Another server address, for testing against another deployment: the servers alone go to it, as a plugin's server is at Alexein's own address.
- `const moved = new Set<string>();`: With ALEXEIN_MCP_URL, Alexein counts as there only where it points at that address: an entry at Alexein's own is moved, not left for a tester to use unknowingly.
- `async function remove(`: `--remove`: what `connect` added taken out of each tool in `todo`, the ones that have Alexein - the plugin, the `alexein` server, or its settings entry. A server under another name was not added here and is left, with a line saying so. Memory and the tool's sign-in are untouched.

### `integrations/cli-python/src/alexein_cli/connect.py`

- `elsewhere = (host.env.get("ALEXEIN_MCP_URL") or "").strip()`: Another server address, for testing against another deployment: the servers alone go to it, as a plugin's server is at Alexein's own address.
- `moved: set[str] = set()`: With ALEXEIN_MCP_URL, Alexein counts as there only where it points at that address: an entry at Alexein's own is moved, not left for a tester to use unknowingly.
