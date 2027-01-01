# Changelog

## Unreleased

- `doctor` and `init` no longer say a key works when `ALEXEIN_API_URL` is wrong: a 404 from the key's check is a
  failure that names the address, as in `@alexein/cli`.

## 0.13.1 - 2027-01-01

- The memory skill `connect` installs is the current one: search before answering, save in the same turn, related
  details saved together, and a shared draft saved whole.

## 0.13.0 - 2026-12-26

- `init` and `create` write `CHECK = False` where they wrote `FAST = True`, and the file passes `check=CHECK`:
  `True` checks each memory a search finds against the question, at one paid model call. `--check` writes
  `CHECK = True`; `search --check` sends `check`. `--fast`, the old flag, is still taken. The written file needs
  alexein 0.3.13 or later, which `init` now adds.

## 0.12.0 - 2026-12-26

- Searches are free by default, as the API's are now: `init` and `create` write `FAST = True`, and `search` leaves
  `fast` to the API's default. `--check` asks for the relevance check instead (`FAST = False`, or `fast: false`; one
  paid model call a search). `--fast` is still taken, and sends `fast: true`.

## 0.11.1 - 2026-12-23

- The memory skill `connect` installs calls the writing style tool by its new name, `memory_writing_style`.

## 0.11.0 - 2026-12-23

- The memory skill `connect` installs tells the assistant to suggest how you want a repeated job done, with
  `memory_suggest_procedure`. It waits for your yes, on a card in apps that show one or at the link the assistant
  gives you.

## 0.10.0 - 2026-12-21

- Running `connect` again updates Alexein where it is in, instead of saying it is there already.
  Where a tool has Alexein AI's plugin, `connect` asks, then runs the tool's own update: Claude Code
  `claude plugin marketplace update alexein` and `claude plugin update alexein@alexein`; Copilot CLI
  `copilot plugin marketplace update alexein-ai` and `copilot plugin update alexein-ai@alexein-ai`;
  OpenCode `opencode plugin update @alexein/opencode`; OpenClaw `openclaw plugins update alexein`,
  in the terminal; Grok Build terminal `grok plugin update alexein`, as before. Each says
  `updated`, and the run ends by asking for a new session in each. Codex and Muse Code get the
  memory skill this version ships. Antigravity's CLI has no
  command that updates a plugin, so `connect` says to run `agy plugin uninstall alexein-ai`, then
  `connect` again. `--force` updates an installed plugin too, rather than installing it twice.
  First installs, `--remove`, `--no-plugin`, `--key` and a tool with the server alone are as
  before.
- Claude Code and Copilot CLI: where their `plugin marketplace add` declared Alexein's marketplace
  in their user settings, `connect` sets `"autoUpdate": true` on that `extraKnownMarketplaces`
  entry, at install and at update, so later releases arrive by themselves when a session starts.
  A value you set either way is kept.

## 0.9.0 - 2026-12-11

- `connect` takes the tools after it: `uvx alexein-cli connect claude-code`, several as
  `connect claude-code cursor` (commas work too). `--only` still works for now, but is left out of the help and the
  README, and goes in a later release;
  `alexein import`'s own `--only` (Supermemory's documents or memories) is unchanged.

## 0.8.2 - 2026-12-10

- `connect --remove` takes out the Codex hooks `npx @alexein/cli connect` added, as that CLI does,
  and finds a Codex that has those hooks alone; it no longer says Codex was removed while they are
  left. Both CLIs read Codex the same way: its Alexein AI plugin (`alexein-ai` in `codex mcp
  list`), the `alexein` server, and the hooks. `connect`, `--force` too, adds nothing beside the
  plugin, and `--remove` says the plugin stays.
- Two runs at once no longer drop the person's other servers. Every file `connect` edits is read
  and written under a lock beside it (`<file>.alexein-lock`, the same one `@alexein/cli` takes),
  and replaced whole through a file renamed over it, so no run reads it half-written. A symlink
  stays a symlink, its target written even where it is not there yet; a hard-linked file is
  written in place, so every name keeps it; a file keeps its mode, and a read-only file is left as it is, with a message.
- Grok Build's, VS Code's and Devin Desktop's settings are read and edited as JSON with comments, like
  Zed's: `--list` and `--remove` see Alexein in a VS Code `mcp.json` with comments, `connect` adds
  to a commented Grok Build file, an empty one included, and the rest of each file keeps its layout.
- Where Claude Code's plugin does not install (no git, GitHub out of reach), the server alone goes
  in, with `claude mcp add`, and `connect` says why in git's own words (`fatal: unable to access
  ...`) rather than the last line of its advice. A server `connect` added before is taken out when
  the plugin goes in. For Copilot CLI and Antigravity it says to run again with `--no-plugin`.
- With `--key`, a settings file the key is written into is made readable by its owner alone, also
  one that was there before at 0644, and so is the file Gemini CLI, Qwen Code or Cline wrote the key
  into with its own command (`~/.gemini/settings.json` and the like).
- A run through `uvx` at a terminal says when the `alexein` command installed with `install` is an
  older version, and how to update it. A copy of @alexein/cli (npm) is not compared: its versions are its own.
- `--version` is pinned to the package's version by a test.
- Codex's plugin is its server named `alexein-ai` alone: a server of your own named, say,
  `alexein-ai-dev` is not taken for it.
- Grok Build's desktop app, formerly Cursor (`--only cursor`), shows under its new name, Grok Build,
  and Grok Build's terminal app (`--only grok`) as Grok Build terminal: in `--list`, what `connect`
  says and `--help`. The ids and the files `connect` edits are the same.
- With `--key`, the line that skips Codex points at the Codex page's section on a personal key
  (https://docs.alexein.ai/mcp/codex) rather than the general page.

## 0.8.1 - 2026-12-10

- `connect --only claude-code --key` works: the headers come after the server's name and address,
  since Claude Code's `--header` takes every value after it, and before, it read the name and the
  address as headers and stopped. The same for `--only copilot --key`.
- `--force` with `--key` gives Claude Code's server the new key: the server at the user scope is
  taken out first, as Claude Code will not add a name it already holds.

## 0.8.0 - 2026-12-10

- `connect` adds Alexein to ten more agents, as `@alexein/cli connect` does, each signed in
  through its own browser sign-in, or with `--key` sent as a header:
  - Grok Build's terminal app (`grok`): `grok mcp add --transport http alexein <url>`.
  - Kiro: `kiro-cli mcp add --name alexein --url <url> --scope global`; with `--key`, or with the
    Kiro IDE alone, the entry goes in `~/.kiro/settings/mcp.json`.
  - Zed: the entry in `context_servers` of `~/.config/zed/settings.json`.
  - Cline: `cline mcp add alexein <url> --transport http --yes`.
  - Muse Code: the entry in `mcp_servers` of `~/.config/muse/settings.json` (`streamable_http`, with
    `"schema_version": 1` when the file has none), the memory skill (below), and the sign-in with
    `muse mcp login alexein`.
  - Amp: the entry in `amp.mcpServers` of `~/.config/amp/settings.json`.
  - Factory Droid: `droid mcp add alexein <url> --type http`, signed in with `droid mcp auth`.
  - Kilo Code: the entry in `mcp` of `~/.config/kilo/kilo.jsonc` (or `kilo.json`, where that is the
    one there); with `--key`, `"oauth": false` too, so Kilo does not start its own sign-in.
  - Junie: the entry in `~/.junie/mcp/mcp.json`.
  - Qwen Code: `qwen mcp add --scope user --transport http alexein <url>`.

  `--remove` takes each out again: by the agent's own command where it has one, else by taking the
  `alexein` entry out of the file, and the object it was in where nothing else is left in that.
  Settings files that may hold comments (Zed's, Kilo's, OpenCode's ...) are edited in their text:
  the comments, layout, line endings and a byte order mark stay, a file written on one line stays
  on one line, and an edit that would change any value but Alexein's entry, or lose a comment, is
  refused.
- Grok Build's terminal app gets Alexein AI's plugin, the Claude Code plugin it runs as it is:
  `grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein`. It brings the memory
  tools, recall and saving, and signs itself in. A server `connect` added before goes first
  (`grok mcp remove alexein`); with `--key` or `--no-plugin`, or where the plugin does not install,
  it gets the server alone, as before. Where the plugin is in, `--force` updates it
  (`grok plugin update alexein`); an update that fails is reported as failed, with no server added
  beside the plugin. `--trust` approves the plugin's hooks, which Grok asks about before it
  installs a plugin, so the install runs where nobody is there to answer; the `added` line says
  so. `--remove` runs `grok plugin uninstall alexein`.
- OpenCode and OpenClaw get Alexein AI's plugin, as Claude Code, Copilot CLI and Antigravity do:
  `opencode plugin add @alexein/opencode` and `openclaw plugins install npm:@alexein/openclaw`
  (run at the terminal, where OpenClaw asks you to review the plugin's access to your
  conversations). Each brings the memory tools, the memory skill, recall and saving, and signs
  itself in. A server `connect` added before goes first (OpenCode's from its `opencode.json`,
  OpenClaw's with `openclaw mcp unset alexein`), so `connect --force --only opencode,openclaw` moves
  an earlier setup to the plugins. With `--key` or `--no-plugin`, or where a plugin does not
  install, each gets the server alone, as before, and `connect` says why. `--remove` runs
  `opencode plugin remove @alexein/opencode` and `openclaw plugins uninstall alexein`.
- Codex and Muse Code get the memory skill, in `~/.agents/skills/alexein-memory/SKILL.md`, as
  `@alexein/cli` gives it: when to search, which memory tool reads what, and what to save. A skill
  of your own under that name is left as it is; `connect --remove` takes out the one `connect` put
  there, once neither tool has Alexein. Codex's hooks stay with `@alexein/cli`.
- With `--key`, a settings file `connect` makes is readable by its owner alone (mode 600); a file
  that is there keeps its mode, and its `.bak` copy the same. A failed command's last line, which
  `connect` shows, has the key masked, as `--dry-run` masks it.
- OpenCode's `opencode.json` is read as JSON with comments: a commented file no longer stops the
  plugin's install, and the server an earlier `connect` added is taken out of it with the comments
  kept.
- Muse Code's memory skill goes in after its settings are edited, so a settings file `connect`
  cannot edit leaves no skill behind. `--remove --dry-run` names Qwen Code's settings file.
- On Windows, a tool installed as an npm `.cmd` shim is run through `cmd.exe` with each argument
  quoted the way `@alexein/cli` quotes it, so a header or a JSON argument arrives whole.
- Gemini CLI's id is `gemini-cli`; `gemini` still works.
- Cursor's sign-in line points at Customize in the sidebar, where Grok Build's desktop app (as
  Cursor now is) manages its servers.
- `--dry-run` names the settings file it would edit.

## 0.7.0 - 2026-12-09

The first release on PyPI since 0.5.0: it carries 0.6.0 below, which was not published on its own.

- `init langchain`, `init google-adk`, `init pydantic-ai`, `init llama-index`, `init agno`,
  `init strands` and `init agent-framework`: memory for LangChain's `create_agent`, Google ADK,
  Pydantic AI, LlamaIndex, Agno, Strands Agents and Microsoft Agent Framework, as a short
  `memory.py` on the client's module for each. Each framework is found from the project's
  dependencies or imports, its file goes beside the code that builds the agent, and `doctor`
  checks the client's extra for it, the versions installed and that its module imports. The files
  need `alexein` 0.3.9, and `init` adds `alexein[<framework>]>=0.3.9`. `create` stays LangGraph's,
  the OpenAI Agents SDK's and CrewAI's; for the others it says to `init` a project you have.

## 0.6.0 - 2026-12-07

- Python 3.11 or newer, as `alexein` 0.3.8 needs. Python 3.10 reached its end of life in October
  2026. On 3.10, pip keeps installing 0.5.0, which works as before.

## 0.5.0 - 2026-12-02

- `connect` adds Alexein to OpenCode (`opencode mcp add --global`, then `opencode mcp auth alexein`)
  and OpenClaw (`openclaw mcp set`, signed in with `openclaw mcp login alexein`), as
  `@alexein/cli connect` does. `--remove` takes the `alexein` server out of OpenCode's global
  `opencode.json` (OpenCode has no command for it; a `.jsonc` file is left, with a line saying so)
  and runs `openclaw mcp unset alexein`. OpenCode needs version 2 or newer, whose `mcp add` takes
  its flags; with OpenCode 1, `connect` says so and goes on with the other tools. Codex's hooks
  stay with `@alexein/cli`, which ships the Node script they run.
- A settings file's `.bak` is the copy of it as you had it: a later `connect` keeps that one.
- Claude Code's and Copilot CLI's plugins sign themselves in (claude-plugins 0.3.0, copilot-plugin
  1.2.0): one browser sign-in, when the tool next starts, for the memory tools and the hooks. So
  `connect` no longer runs `claude mcp login plugin:alexein:alexein` after installing the plugin,
  and says to start a new session (or run `/alexein:sign-in`, or start copilot) instead of `/mcp`.

- `import mem0` and `import supermemory`: everything a Mem0 or Supermemory account holds, read through
  its own API (Mem0's users and their memories; Supermemory's namespaces and their documents and
  memories) and added to memory, an app user for each of its users. Each item keeps its original time
  as `at`, an id made from its own so a second run edits rather than copies, and its source in
  `metadata`. `--from`, `--user`, `--only`, `--dry-run`. The source's key is read from `MEM0_API_KEY`
  or `SUPERMEMORY_API_KEY` and never printed; a 429 is waited out as its `Retry-After` asks.
  Supermemory memories learned from an imported document, or inferred and never confirmed, are left
  out unless `--only memories`; Mem0 memories with an agent, an app or a run and no user are left
  out; each is counted. A Supermemory item keeps its own `metadata` and adds `imported_from`. A stop
  names the user it stopped at.

## 0.4.0 - 2026-11-27

- `install` puts the `alexein` command on PATH for good, with `uv tool install alexein-cli`, and
  `uv tool update-shell` where uv's folder for commands is not on PATH. `login`, `connect`, `init`
  and `create` offer it once, when they run at a terminal and `alexein` is not on PATH; a no is kept
  in `~/.config/alexein/state.json`. uvx's own copy, which uvx puts on PATH while it runs, is not
  taken for an installed one.
- A step whose word is nine letters long (`signed in`, `installed`) no longer runs into its text.
- Memory from the shell: `search`, `latest`, `open`, `subject`, `summary`, `history`, `add`, `status`,
  `forget` and `export`, each one route of the memory API, printed to read or with `--json` as the API
  answered. `forget` asks first unless `--yes`; `export` writes JSON lines, to a file only its owner
  can read with `--out`.
- `login`, `logout` and `whoami`: `login` checks a key and keeps it in the system's keychain (macOS's
  `security`, Linux's `secret-tool`), else in `~/.config/alexein/credentials.json` with mode 0600;
  `--insecure-storage` asks for the file. Both Alexein CLIs read and write the same login. The key is
  `--key`, `ALEXEIN_API_KEY` or the login's; the app user is `--user`, `ALEXEIN_USER`, the login's,
  or `me` - the person's own memory - for a personal key.
- `skill` prints a guide for an AI agent to use these commands, to keep as its skill.
- Needs `alexein` 0.3.3 or newer, for `subject` and `add`'s `id`.
- `connect` adds Alexein AI's memory server to the AI tools on this computer - Claude Code, Cursor,
  VS Code, GitHub Copilot CLI, Codex, Gemini CLI, Antigravity and Devin Desktop - as
  `@alexein/cli connect` does, tool for tool, so it needs no Node. `--only`, `--no-plugin`,
  `--list`, `--key`, `--force`, `--dry-run` and `--yes` as there.
- `connect --remove` takes out what `connect` added: through each tool's own command, at the scope
  `connect` uses (Claude Code's and Copilot CLI's plugin or server, Codex's and Gemini CLI's server,
  Antigravity's plugin, Devin Desktop's server), and by taking the `alexein` entry out of Cursor's and
  VS Code's files, with a `.bak` copy kept. A server named anything but `alexein`, or added to
  Antigravity without its plugin, is left, with a line saying to take it out in the tool's settings.
  Memory and the tools' sign-ins are untouched.
- `doctor --json` and `connect --list --json` give the same as one JSON object, for CI and agents;
  the exit codes are unchanged.
- `--key -` reads the key from stdin, so it is in no shell's history.
- The command is also installed as `alexein`, beside `alexein-cli`; `uvx alexein-cli` is unchanged.

## 0.3.1 - 2026-11-20

- The key check says when the key is a personal key, and that each user id names a collection in one
  person's memory, not an app user - the same line `@alexein/cli` prints.

## 0.3.0 - 2026-11-04

Renamed from `twinmemory-cli`: the package is `alexein-cli` (`uvx alexein-cli ...`), the module
`alexein_cli`. The version follows the API's, as every Alexein package's does.

- `init langgraph | openai-agents | crewai` writes a short `memory.py` the developer owns: the
  settings (`FAST`, `STRICT`, `MAX_CHARS`, `TIMEOUT`), one configured `AlexeinMemory`, and the
  names the graph, agent or crew uses - everything else imported from the `alexein` client's
  `alexein.langgraph`, `alexein.openai_agents` and `alexein.crewai`. Importing it needs no key.
  It adds `alexein[<framework>]>=0.3` to the project, with the project's own tool, where the
  project does not depend on it already.
- One file serves nodes and tools, sync and async: `--async`, `--nodes-only` and `--tools-only`
  are gone. `--fast` stays.
- LangGraph 1.2 or newer is needed (its runtime carries the thread what is saved belongs to);
  the OpenAI Agents SDK 0.24 or newer.
- `create langgraph | openai-agents | crewai <name>` makes the same projects as before, on the
  thin file.
- `doctor` checks `ALEXEIN_API_KEY` and `ALEXEIN_API_URL` in `.env` and the environment, the key
  with `memory.me()`, that the client is a dependency with the framework's extra, and that the
  integration module imports in the project's own Python.

## 0.1.0 - unreleased

First release, moved here from the client, where it was its `init` command: `init`, `create` and
`doctor` for LangGraph, CrewAI and the OpenAI Agents SDK, writing the memory code itself into
the project.
