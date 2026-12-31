# 9. Each AI tool is set up in the way that tool documents

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

About twenty tools can use Alexein, and no two are set up alike. Some have a command to add a server and none to remove
it, some ask questions at the terminal, some refuse to install a plugin twice, and some take every word after a flag as
its value. These rules belong to the tools and change with their versions.

## Decision

`connect` uses a tool's own command where there is one, so the tool writes its own settings. It edits a settings file
only where the tool documents the file and no command. The order of the steps and of the arguments follows each tool's
rules, and an older server is removed first where a plugin brings its own. A command is run without a shell, and on
Windows each argument is quoted, so a header or a JSON argument arrives whole. One common way for all tools was turned
down, because it would rely on files that some tools do not document.

## Where it applies

### `integrations/cli-js/src/connect.ts`

- `export function windowsCommand(`: How Windows runs `file` with `args`, with no shell joining them unquoted: an `.exe` as it is, Node quoting each argument; a `.cmd` or `.bat` (npm's shims) through cmd.exe, each argument in double quotes, a quote in it doubled and `%` kept from expanding, so a header or a JSON argument arrives whole - as cross-spawn does, and as Rust does since BatBadBut. The last item: the line is passed as it is.
- `const opencodeSettings = (host: Host) =>`: OpenCode's global settings, which `opencode mcp add --global` writes and has no command to undo.
- `const dropOpencodeServer = (host: Host) =>`: The `alexein` server taken out of OpenCode's settings, which may hold comments, in its version 2 place (`mcp.servers`) or its version 1 one (`mcp`), with a copy kept; undefined when it has none by that name.
- `const openclawServer = (o: ConnectOptions): Plan => ({`: OpenClaw's server alone: `mcp set` saves the definition as given, with no probe that would need the sign-in first.
- `plan: (host, o) => {`: The plugin, or the server alone where it does not install (no git, GitHub out of reach). A server at the user scope goes first: the plugin brings its own, and with --force Claude Code will not add a name it holds, so a new key could not take the old one's place.
- `...(o.key ? headerFlags("--header", o.key) : []),`: After the name and address: Claude Code's --header takes every value after it.
- `update: (host, o) =>`: Its marketplace first: `plugin update` reads the catalog as it was last fetched.
- `login: (o) => (o.plugins && !o.key ? undefined : ["claude", ["mcp", "login", NAME]]),`: The plugin signs itself in, for its hooks and its memory tools alike: there is no server sign-in to run for it.
- `signIn: "open Customize in the sidebar and sign in to alexein there",`: Grok Build's desktop app, as Cursor is now: its servers are managed from Customize.
- `unwrite: (host) => dropCommented(vscodeSettings(host), ["servers"]),`: `code` adds a server but has no command that takes one out: its file is edited instead, in its text, as it may hold comments.
- `...(o.key ? headerFlags("--header", o.key) : []),`: After the name and address, as for Claude Code: --header takes every value after it.
- `removal: (host) =>`: The plugin's server goes with the plugin: `mcp remove` refuses it.
- `removal: () => ({`: The user scope `plan` adds it at: without one, `gemini mcp remove` looks in the project's.
- `update: (host, o) =>`: Its CLI documents no command that updates a plugin, nor reinstalling as the way to.
- `removal: (host) =>`: The plugin, by its name. A server alone is taken out in Antigravity's settings: its CLI documents no command for that.
- `removal: (host) =>`: Its CLI where it has it, at the user scope `plan` adds it at: that writes the file `present` reads, which is edited instead without the CLI.
- `refused: (host) =>`: OpenCode 1 asks its `mcp add` questions at the terminal instead of taking the flags.
- `install: (host, o) =>`: The server an earlier `connect` added goes first: the plugin brings its own, which signs in with its hooks. If the plugin does not install, the fallback adds the server again.
- `unwrite: (host) => dropOpencodeServer(host),`: OpenCode has no command that takes a server out: its global settings are edited instead.
- `plan: (host, o) =>`: The plugin's install asks the person to review its access to conversations, so it runs in the terminal where there is one. A server `connect` set before goes first: it would take the place of the plugin's.
- `update: (host, o) =>`: In the terminal where there is one, as the install: it asks to confirm a package that differs from what npm lists.
- `plan: (host, o) =>`: A server `connect` added before goes first: the plugin brings its own, by the same name. The install asks to trust the plugin's hooks, which `--trust` answers, so it runs where nobody is there to answer; the line it adds says so.
- `update: (host, o) =>`: With no fallback: Grok refuses to install it twice, and a failed update leaves it in place.
- `id: "kiro",`: Its CLI where it has it, at the global scope; the IDE alone, or a key (which `kiro-cli mcp add` takes no header for), gets the entry in its global mcp.json.
- `id: "zed",`: Zed's settings hold comments: the entry is written into the text, the rest kept as it is.
- `id: "muse",`: Muse Code has no command that adds a server: its settings get the entry, with the `schema_version` they need, and the memory skill goes where it reads skills.
- `id: "amp",`: `amp mcp add` documents neither the file it writes nor a command to take a server out: the entry goes in Amp's user settings, which it documents.
- `id: "kilo",`: Kilo documents its settings, not a command that adds a server to them.
- `{`: With a key, its own sign-in off: Kilo starts one for a server that offers it.
- `id: "junie",`: Junie documents its settings, not a command that adds a server to them.
- `unwrite: (host) => dropCommented(qwenSettings(host), ["mcpServers"]),`: `qwen mcp remove` documents no scope: the user settings `plan` writes are edited instead.

### `integrations/cli-js/test/connect.test.ts`

- `const installed = new Computer(["grok"], { "grok plugin": "alexein-68617f37: alexein [git]`: An installed plugin is updated, since Grok refuses to install it twice, and taken out again. An update that fails leaves it as it was, with no server beside it.

### `integrations/cli-python/src/alexein_cli/connect.py`

- `server: Step = ("claude", [*add, NAME, _at(o), *header_flags("--header", o.key)])`: After the name and address: Claude Code's --header takes every value after it.
- `add = ["mcp", "add", "--transport", "http", NAME, _at(o), *header_flags("--header", o.key)`: After the name and address, as for Claude Code: --header takes every value after it.
- `login=lambda o: None if _with_plugin(o) else ("claude", ["mcp", "login", NAME]),`: The plugin signs itself in, once, for its hooks and the memory tools (claude-plugins 0.3.0): there is no sign-in to run for it.
- `sign_in="open Customize in the sidebar and sign in to alexein there",`: Grok Build's desktop app, as Cursor is now: its servers are managed from Customize.
- `unwrite=lambda host: drop_commented(vscode_settings(host), ["servers"]),`: `code` adds a server but has no command that takes one out: its file is edited instead, in its text, as it may hold comments.
- `refused=lambda host: (`: OpenCode 1 asks its `mcp add` questions at the terminal instead of taking the flags.
- `unwrite=_drop_opencode_server,`: OpenCode has no command that takes a server out: its global settings are edited instead.
- `id="zed",`: Zed's settings hold comments: the entry is written into the text, the rest kept.
- `id="amp",`: `amp mcp add` documents neither the file it writes nor a command to take a server out: the entry goes in Amp's user settings, which it documents.
- `id="kilo",`: Kilo documents its settings, not a command that adds a server to them.
- `id="junie",`: Junie documents its settings, not a command that adds a server to them.
- `unwrite=lambda host: drop_commented(qwen_settings(host), ["mcpServers"]),`: `qwen mcp remove` documents no scope: the user settings `plan` writes are edited instead.

### `integrations/cli-python/tests/test_connect.py`

- `listed = {"grok plugin": "alexein-68617f37: alexein [git]"}`: An installed plugin is updated, since Grok refuses to install it twice, and taken out again. An update that fails leaves it as it was, with no server beside it.
