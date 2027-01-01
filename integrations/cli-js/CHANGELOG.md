# Changelog

## 0.13.2 - 2027-01-01

- The memory skill `connect` installs is the current one: search before answering, save in the same turn, related
  details saved together, and a shared draft saved whole.
- The hooks `connect` installs are the current ones too. With saving turned off, every tool that writes is now left
  out, and offering to a team, which these agents do not have yet, is no longer listed.

## 0.13.1 - 2026-12-31

- The hooks `connect` installs take out passwords given after a short flag, such as `mysql -p`, `docker login -p`,
  `redis-cli -a` and `curl -u name:password`, before anything is saved.

## 0.13.0 - 2026-12-26

- `fast` is renamed `check`, and turned the right way round: `init` and `create` write `CHECK = false` and pass
  `check: CHECK`, and `--check` writes `CHECK = true`, each memory a search finds checked against the question, at
  one paid model call a search. `search --check` sends `check: true`. `--fast`, the old flag, is still taken and
  hidden (`CHECK = false`; `search --fast` sends `check: false`). The written file needs `@alexein/sdk` 0.3.12.
- The hooks' search before each prompt no longer sends `fast`: the API's search is free and not checked by default.

## 0.12.0 - 2026-12-26

- Searches are free by default, as the API's are now: `init` and `create` write `FAST = true`, and `search` leaves
  `fast` to the API's default. `--check` asks for the relevance check instead (`FAST = false`, or `fast: false`; one
  paid model call a search). `--fast` is still taken, and sends `fast: true`.

## 0.11.1 - 2026-12-23

- The memory skill `connect` installs calls the writing style tool by its new name, `memory_writing_style`.

## 0.11.0 - 2026-12-23

- The memory skill `connect` installs tells the assistant to suggest how you want a repeated job done, with
  `memory_suggest_procedure`. It waits for your yes, on a card in apps that show one or at the link the assistant
  gives you.
- `"tools_save": false` keeps that tool from saving too.

## 0.10.0 - 2026-12-21

- Running `connect` again updates Alexein where it is in, instead of saying it is there already.
  Where a tool has Alexein AI's plugin, `connect` asks, then runs the tool's own update: Claude Code
  `claude plugin marketplace update alexein` and `claude plugin update alexein@alexein`; Copilot CLI
  `copilot plugin marketplace update alexein-ai` and `copilot plugin update alexein-ai@alexein-ai`;
  OpenCode `opencode plugin update @alexein/opencode`; OpenClaw `openclaw plugins update alexein`,
  in the terminal; Grok Build terminal `grok plugin update alexein`, as before. Each says
  `updated`, and the run ends by asking for a new session in each. Codex gets the hooks script and
  the memory skill this version ships, and Muse Code the memory skill. Antigravity's CLI has no
  command that updates a plugin, so `connect` says to run `agy plugin uninstall alexein-ai`, then
  `connect` again. `--force` updates an installed plugin too, rather than installing it twice.
  First installs, `--remove`, `--no-plugin`, `--key` and a tool with the server alone are as
  before.
- Claude Code and Copilot CLI: where their `plugin marketplace add` declared Alexein's marketplace
  in their user settings, `connect` sets `"autoUpdate": true` on that `extraKnownMarketplaces`
  entry, at install and at update, so later releases arrive by themselves when a session starts.
  A value you set either way is kept.
- The hooks script `connect` gives Codex is the plugins' 0.3.9.

## 0.9.0 - 2026-12-11

- `connect` takes the tools after it: `npx @alexein/cli connect claude-code`, several as
  `connect claude-code cursor` (commas work too). `--only` still works for now, but is left out of the help and the
  README, and goes in a later release;
  `alexein import`'s own `--only` (Supermemory's documents or memories) is unchanged.

## 0.8.2 - 2026-12-10

- `connect` sees Codex's Alexein AI plugin (its server, `alexein-ai`, in `codex mcp list`), as
  `alexein-cli` does: Codex shows as having Alexein, and `connect`, `--force` too, adds no second
  server and second hooks beside the plugin, which saved every reply twice. `--remove` takes out
  what `connect` added before and says the plugin stays.
- Two runs at once no longer drop the person's other servers. Every file `connect` edits is read
  and written under a lock beside it (`<file>.alexein-lock`, the same one `alexein-cli` takes), and
  replaced whole through a file renamed over it, so no run reads it half-written. A symlink stays a
  symlink, its target written even where it is not there yet; a hard-linked file is written in
  place, so every name keeps it; a file keeps its mode, and a read-only file is left as it is, with a message.
- Grok Build's, VS Code's and Devin Desktop's settings are read and edited as JSON with comments, like
  Zed's: `--list` and `--remove` see Alexein in a VS Code `mcp.json` with comments, `connect` adds
  to a commented Grok Build file, an empty one included, and the rest of each file keeps its layout.
- Where Claude Code's plugin does not install (no git, GitHub out of reach), the server alone goes
  in, with `claude mcp add`, and `connect` says why in git's own words (`fatal: unable to access
...`) rather than the last line of its advice. A server `connect` added before is taken out when
  the plugin goes in. For Copilot CLI and Antigravity it says to run again with `--no-plugin`.
- Codex's sign-in over SSH, or with no display: `connect` shows the address the sign-in printed and
  no longer says it opened in the browser.
- With `--key`, a settings file the key is written into is made readable by its owner alone, also
  one that was there before at 0644, and so is the file Gemini CLI, Qwen Code or Cline wrote the key
  into with its own command (`~/.gemini/settings.json` and the like).
- A run through `npx` at a terminal says when the `alexein` command installed with `install` is an
  older version, and how to update it. A copy of alexein-cli (PyPI) is not compared: its versions are its own.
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

- `connect` adds Alexein to ten more agents, each signed in through its own browser sign-in, or
  with `--key` sent as a header:
  - Grok Build's terminal app (`grok`): `grok mcp add --transport http alexein <url>`.
  - Kiro: `kiro-cli mcp add --name alexein --url <url> --scope global`; with `--key`, or with the
    Kiro IDE alone, the entry goes in `~/.kiro/settings/mcp.json`.
  - Zed: the entry in `context_servers` of `~/.config/zed/settings.json`.
  - Cline: `cline mcp add alexein <url> --transport http --yes`.
  - Muse Code: the entry in `mcp_servers` of `~/.config/muse/settings.json` (`streamable_http`, with
    `"schema_version": 1` when the file has none), Codex's memory skill in
    `~/.agents/skills/alexein-memory/`, and the sign-in with `muse mcp login alexein`.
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
- `--version` says 0.7.0: it said 0.6.1 since 0.7.0. A test keeps it in step with `package.json`.
- With `--key`, a settings file `connect` makes is readable by its owner alone (mode 600); a file
  that is there keeps its mode, and its `.bak` copy the same. A failed command's last line, which
  `connect` shows, has the key masked, as `--dry-run` masks it.
- OpenCode's `opencode.json` is read as JSON with comments: a commented file no longer stops the
  plugin's install, and the server an earlier `connect` added is taken out of it with the comments
  kept.
- Muse Code's memory skill goes in after its settings are edited, so a settings file `connect`
  cannot edit leaves no skill behind. `--remove --dry-run` names Qwen Code's settings file.
- On Windows, a tool installed as an npm `.cmd` shim is run through `cmd.exe` with each argument
  quoted for it, so `--header "Authorization: Bearer ..."` and the JSON `openclaw mcp set` and
  `code --add-mcp` take arrive whole; an `.exe` is run as it is, with no shell.
- Gemini CLI's id is `gemini-cli`; `gemini` still works.
- Cursor's sign-in line points at Customize in the sidebar, where Grok Build's desktop app (as
  Cursor now is) manages its servers.
- `--dry-run` names the settings file it would edit.

## 0.7.0 - 2026-12-09

- `init langchain`, `init mastra` and `init ai-sdk`: memory for LangChain's `createAgent`, a Mastra
  agent and the AI SDK's `generateText` and `streamText`, as a short `memory.ts` on
  `@alexein/sdk/langchain`, `@alexein/sdk/mastra` and `@alexein/sdk/ai-sdk`. Each is found from the
  project's dependencies or imports, its file goes beside the code that builds the agent (or calls
  the model), and `doctor` checks its packages and versions. The files need `@alexein/sdk` 0.3.8,
  which `init` adds. `create` stays LangGraph's and the OpenAI Agents SDK's; for the others it says
  to `init` a project you have.
- `doctor` with no memory file names `init` for the frameworks the project uses, and counts a
  middleware or Mastra's output processors as code that saves, for a key that only reads.

## 0.6.2 - 2026-12-08

- Codex's hooks start each session with what memory always holds about the person, its profile at
  about 2,000 tokens, after the lines on how memory is used: the hooks script is claude-plugins'
  with the session profile (`ALEXEIN_SESSION_PROFILE=0` turns it off). It waits at most 2 seconds
  and is free on every plan.

## 0.6.1 - 2026-12-05

- Codex's hooks look up a later message on a new topic too, and send a reply that ends by asking
  something memory may hold back once to look first: the hooks script is claude-plugins 0.3.1's,
  where both are on by default (`ALEXEIN_RECALL_EVERY_PROMPT=0` and `ALEXEIN_ASK_CATCH=0` turn them
  off). The search before a file's first edit stays off unless `ALEXEIN_RECALL_BEFORE_EDIT=1`.
- `connect` gives Codex the Claude Code plugin's memory skill, in
  `~/.agents/skills/alexein-memory/SKILL.md`: when to search, which memory tool reads what, and what
  to save. A skill of your own under that name is left as it is; `connect --remove` takes out the
  one `connect` put there.

## 0.6.0 - 2026-12-01

- `connect` adds Alexein to OpenCode (`opencode mcp add --global`, then `opencode mcp auth alexein`)
  and OpenClaw (`openclaw mcp set`, signed in with `openclaw mcp login alexein`). `--remove` takes
  the `alexein` server out of OpenCode's global `opencode.json` (OpenCode has no command for it; a
  `.jsonc` file is left, with a line saying so) and runs `openclaw mcp unset alexein`.
- Codex gets Alexein's hooks: what memory holds for a session's first message, and the session saved
  to memory, as the plugins do in Claude Code, Copilot, Cursor and Antigravity. `connect` keeps the
  plugins' hooks script, shipped in this package, in `~/.alexein/hooks/` and adds its hooks to
  `~/.codex/hooks.json`, beside any others, with a `.bak` copy. The memory tools are that script's
  local server (`codex mcp add alexein -- node ...`), so one browser sign-in serves the hooks and
  the tools; `connect` opens it. `--remove` takes out the hooks and the server. With `--key`, Codex
  is still skipped. A Codex that 0.5.0 connected (the server alone) shows as found, not as having
  Alexein, and `connect` gives it the hooks and replaces its server with the script's.
- OpenCode needs version 2 or newer, whose `mcp add` takes its flags; with OpenCode 1, `connect`
  says so and goes on with the other tools.
- A settings file's `.bak` is the copy of it as you had it: a later `connect` keeps that one.
- The script needs Node.js 20 or newer, which `npx` already has; no Python.
- The script removes Alexein keys of either prefix, `tm_` and the newer `ax_`, from what it saves.
- Claude Code's and Copilot CLI's plugins sign themselves in (claude-plugins 0.3.0, copilot-plugin
  1.2.0): one browser sign-in, when the tool next starts, for the memory tools and the hooks. So
  `connect` no longer runs `claude mcp login plugin:alexein:alexein` after installing the plugin,
  and says to start a new session (or run `/alexein:sign-in`, or start copilot) instead of `/mcp`.
  The server alone (`--no-plugin`, `--key`) signs in as before.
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

## 0.5.0 - 2026-11-27

- Fix: a key typed or pasted at the terminal, when `init`, `create` or `login` asks for it, is no
  longer shown as it is typed. On recent Node versions readline ignored the way the prompt hid it; the
  terminal is now read in raw mode, with nothing echoed.
- `install` puts the `alexein` command on PATH for good, with `npm install -g @alexein/cli`, and says
  how to put npm's folder on PATH where it is not. `login`, `connect`, `init` and `create` offer it
  once, when they run at a terminal and `alexein` is not on PATH; a no is kept in
  `~/.config/alexein/state.json`. npx's own copy, which npx puts on PATH while it runs, is not taken
  for an installed one.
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
- Needs `@alexein/sdk` 0.3.3 or newer, for `subject` and `add`'s `id`.
- `connect --remove` takes out what `connect` added: through each tool's own command, at the scope
  `connect` uses (Claude Code's and Copilot CLI's plugin or server, Codex's and Gemini CLI's server,
  Antigravity's plugin, Devin Desktop's server), and by taking the `alexein` entry out of Cursor's and
  VS Code's files, with a `.bak` copy kept. A server named anything but `alexein`, or added to
  Antigravity without its plugin, is left, with a line saying to take it out in the tool's settings.
  Memory and the tools' sign-ins are untouched.
- `doctor --json` and `connect --list --json` give the same as one JSON object, for CI and agents;
  the exit codes are unchanged.
- `--key -` reads the key from stdin, so it is in no shell's history.
- The command is also installed as `alexein`, beside `alexein-cli`. `npx @alexein/cli` is unchanged:
  both names run the same file, which npx runs whichever it picks.
- `alexein-cli` (Python) has `connect` too, tool for tool the same.

## 0.4.1 - 2026-11-20

- The key check names the key as the console does, by its organisation's and project's names (their ids
  when it has none), the same line `alexein-cli` prints. A personal key says it is one, and that each user
  id names a collection in one person's memory, not an app user.
- `connect` signs Claude Code in to the plugin's server, `plugin:alexein:alexein`. It ran
  `claude mcp login alexein`, which only names the server `--no-plugin` adds, so after the plugin
  went in, the sign-in failed with `No MCP server named "alexein"`.
- Antigravity's sign-in line says what agy itself says: `/plugin`, expand alexein-ai, Sign in.

## 0.4.0 - 2026-11-17

- `connect` adds Alexein AI's memory server to the AI tools on this computer: Claude Code, Cursor,
  VS Code, GitHub Copilot CLI, Codex, Gemini CLI, Antigravity and Devin Desktop. Each is told
  through its own command where it has one (`claude mcp add`, `code --add-mcp`, ...); Cursor's
  `mcp.json`, and Devin Desktop's file when its CLI is not installed, get the `alexein` entry alone,
  with a copy of the file kept. Claude Code, Copilot CLI and Antigravity get Alexein AI's plugin,
  which carries the guidance on when to search and save (`--no-plugin` for the server alone).
- The tools sign in to Alexein themselves, so no key is written. `--key` sends one in a header
  instead, for CI. `--only`, `--list`, `--dry-run` and `--force` as their names say; a tool that
  has Alexein already is left as it is.

## 0.3.1 - 2026-11-04

- Published through npm's trusted publishing from GitHub Actions, with no token: the provenance on npm is
  GitHub's alone. The CLI is the same as 0.3.0.

## 0.3.0 - 2026-11-04

Renamed from `twinmemory-cli` to `@alexein/cli`, and `TWIN_MEMORY_API_KEY` / `TWIN_MEMORY_BASE_URL` to `ALEXEIN_API_KEY` / `ALEXEIN_API_URL`.

Run it as `npx @alexein/cli` (the command it installs is `alexein-cli`). 0.3.0 is the version every
Alexein package starts from.

- `init` writes a short `memory.ts` on `@alexein/sdk` instead of a ~300-line copy of the memory
  logic: the settings (`FAST`, `STRICT`, `MAX_CHARS`, `TIMEOUT`) and one configured
  `AlexeinMemory`, re-exporting what the graph or agent is built with. Its client is made on first
  use, so importing the file needs no key. Recall, remember, the prompt
  block and the tools come from `@alexein/sdk/langgraph` and `@alexein/sdk/openai-agents`, so they
  are fixed and improved by upgrading a dependency, not by regenerating a file.
- The wiring is `memory.recall`, `memory.remember`, `memory.prompt(state)` and
  `memory.tools({ write })` (`memory_search`, `memory_open`, `memory_add`, on the v2 API), with
  `MemoryAnnotation` / `MemoryState` / `MemoryContext` for LangGraph.js.
- `init` and `create` add `@alexein/sdk` to the project's dependencies, with the packages its
  integration needs: LangGraph.js 1.0 and LangChain core 1.0, or `@openai/agents` 0.21 and zod 4.
- The key and address are `ALEXEIN_API_KEY` and `ALEXEIN_API_URL`, in `.env`, the created
  projects and every message.
- `doctor` checks `@alexein/sdk` is declared and installed, says where `ALEXEIN_API_KEY` and
  `ALEXEIN_API_URL` come from (`.env` or the environment), and checks the key with `memory.me()`
  (`GET /v2/me`). A read-only key is called out when the project's code saves.

## 0.1.0 - unreleased

First release, for LangGraph.js and the OpenAI Agents SDK: `init`, `create` and `doctor`.
