# @alexein/cli

Memory from [Alexein](https://alexein.ai) in a LangGraph.js, LangChain, OpenAI Agents SDK, Mastra
or AI SDK project, wired in as code you own: one command writes a short `memory.ts` - your settings
and the memory, configured - and adds [`@alexein/sdk`](https://docs.alexein.ai/sdks/typescript),
which does the rest.

```bash
npx @alexein/cli init langgraph                 # a LangGraph.js project you have
npx @alexein/cli init openai-agents             # ... or an OpenAI Agents SDK one
npx @alexein/cli init langchain                 # ... or LangChain's createAgent
npx @alexein/cli init mastra                    # ... or a Mastra agent
npx @alexein/cli init ai-sdk                    # ... or the AI SDK's generateText and streamText
npx @alexein/cli create langgraph my-agent      # a new one, with memory wired in
npx @alexein/cli doctor                         # is it all set up?
npx @alexein/cli connect                        # Alexein AI in Claude Code, Grok Build, Codex, Zed, ...
npx @alexein/cli connect --remove               # ... and out of them again
npx @alexein/cli connect                        # again: updates Alexein where it is in
npx @alexein/cli search "where does dana live"  # memory itself, once you have logged in
npx @alexein/cli import mem0                    # a Mem0 or Supermemory account, moved in
npx @alexein/cli install                        # alexein on your PATH: type alexein ... from then on
```

The command it installs is `alexein-cli`, also called `alexein`.

Node 20 or newer; LangGraph.js 1.0 or newer, `@openai/agents` 0.21, `langchain` 1.2.28, `@mastra/core`
1.11 (Node 22.13) or `ai` 7 (Node 22). For Python, see the
[docs](https://docs.alexein.ai/integrations/langgraph). The OpenAI Agents SDK, LangChain, Mastra and
the AI SDK have their own sections, [below](#the-openai-agents-sdk); everything up to them is
LangGraph's, and what they share - the key, the presets, `doctor` - works the same for each.

## `connect`

Alexein AI in the AI tools you already use, in one command:

```bash
npx @alexein/cli connect
```

It finds Claude Code, Grok Build (formerly Cursor), VS Code, GitHub Copilot CLI, Codex, Gemini CLI, Antigravity, Devin
Desktop, OpenCode, OpenClaw, Grok Build terminal, Kiro, Zed, Cline, Muse Code, Amp, Factory Droid, Kilo Code,
Junie and Qwen Code on this computer, says which have Alexein already, and asks before adding it to
the rest. Each tool is told through its own command where it has one (`claude mcp add`, `code
--add-mcp`, `opencode mcp add` (OpenCode 2 or newer), `openclaw mcp set`, `kiro-cli mcp add`,
`cline mcp add`, `droid mcp add`, `qwen mcp add`, ...), so it writes its own settings. The
others get the `alexein` entry alone in their settings file, everything else kept, and a copy of the
file beside it (`.bak`, the first run's, which a later run keeps): Grok Build's `~/.cursor/mcp.json`,
Zed's `~/.config/zed/settings.json`, Muse Code's `~/.config/muse/settings.json`, Amp's
`~/.config/amp/settings.json`, Kilo Code's `~/.config/kilo/kilo.jsonc`, Junie's
`~/.junie/mcp/mcp.json`, and Devin Desktop's and Kiro's (`~/.kiro/settings/mcp.json`) when their
CLI is not installed. A settings file with comments keeps them, VS Code's `mcp.json` too: only the
`alexein` entry changes. Two runs at once on one computer wait for each other, so neither loses what
the other wrote.
Muse Code also gets the memory skill described below for Codex, once its settings are edited.
Claude Code, Copilot CLI, Antigravity, OpenCode, OpenClaw and Grok Build terminal get Alexein AI's plugin,
which adds the same server and tells the agent when to search and save (OpenCode: `opencode plugin
add @alexein/opencode`; OpenClaw: `openclaw plugins install npm:@alexein/openclaw`, which asks you
to review its access to your conversations; Grok Build terminal: `grok plugin install --trust
Alexein-AI/claude-plugins#plugins/alexein`, where `--trust` approves the plugin's hooks for you,
since it asks for that before it installs a plugin, and `connect` says so). A server `connect`
added to OpenCode, OpenClaw or Grok Build terminal before goes first, as the plugin brings its own; `connect
opencode openclaw grok --force` moves an earlier setup to the plugins. Where a plugin does not install, the tool gets the server
alone instead (`claude mcp add` for Claude Code, `grok mcp add` for Grok Build terminal), and `connect` says
why; for Copilot CLI and Antigravity it says to run it again with `--no-plugin`.

Codex gets what a plugin would bring: Alexein's hooks, in `~/.codex/hooks.json` beside any of yours
(with a `.bak` copy), the memory tools as `alexein` (`codex mcp add`), and a skill that tells Codex
how to use them, in `~/.agents/skills/alexein-memory/`. The hooks start each session with what
memory always holds about you (how you asked to be helped, how you write, what you taught an
assistant, what is true now, up to about 2,000 tokens; `ALEXEIN_SESSION_PROFILE=0` turns it off),
look up what memory holds for a session's first message and for a later message on a new topic, send a reply that ends by asking
you something memory may hold back once to look first, and save your sessions, as the plugins do in
the other tools. `ALEXEIN_RECALL_EVERY_PROMPT=0` or `ALEXEIN_ASK_CATCH=0` in Codex's environment
turns one of those lookups off. They run a script that `connect` keeps in `~/.alexein/hooks/`, on the Node.js that runs
`npx`, and it signs in once, in your browser, for the hooks and the memory tools together. Codex asks
you to trust new hooks before they run: run `/hooks` in Codex and trust Alexein's. To let the
memory tools read but never save, set `"tools_save": false` in `~/.config/alexein/hooks.json` (or
`ALEXEIN_TOOLS_SAVE=false` in Codex's environment). Where Codex has Alexein AI's plugin already
(`codex plugin add alexein@alexein`), `connect` adds nothing beside it.

To update, run `connect` again. Where a tool has Alexein AI's plugin, `connect` updates it with the
tool's own command, and asks first: Claude Code `claude plugin marketplace update alexein`, then
`claude plugin update alexein@alexein`; Copilot CLI `copilot plugin marketplace update alexein-ai`,
then `copilot plugin update alexein-ai@alexein-ai`; OpenCode `opencode plugin update
@alexein/opencode`; OpenClaw `openclaw plugins update alexein`; Grok Build terminal `grok plugin
update alexein`. It puts in the hooks script (Codex's) and the memory skill (Codex's and Muse Code's) this version ships, unless you made the skill your own.
Antigravity's CLI has no command that updates a plugin: `connect` says to run `agy plugin uninstall
alexein-ai`, then `connect` again. Start a new session in each tool updated. For Claude Code and
Copilot CLI, `connect` also turns on auto-update for Alexein's marketplace (`"autoUpdate": true` on
its entry under `extraKnownMarketplaces` in the tool's user settings, unless you set it either way),
so later releases arrive by themselves when a session starts. A tool that has the server alone is
left as it is.

Then you sign in to Alexein from each tool, and keep **Read and save** so it can save: `connect`
says where, and starts the sign-in itself where a tool can from the terminal (Codex, Muse Code,
Factory Droid, and the servers added with `--no-plugin` to Claude Code, OpenCode and OpenClaw).
Alexein AI's plugins sign themselves in: for Claude Code, Copilot CLI, OpenCode and Grok Build terminal the
browser sign-in opens once, when the tool next starts (or run `/alexein-sign-in` in OpenCode,
`/alexein:sign-in` in Grok Build terminal); in OpenClaw, send `/alexein sign-in` to your agent. One sign-in serves the plugin's memory tools and
its hooks alike. No key is written anywhere. With `--key`, a settings file `connect` writes the key
into, and the one Gemini CLI, Qwen Code or Cline writes it into, is made readable by you alone, a failed command's output is shown with the key masked, and Kilo Code's
entry turns its own sign-in off (`"oauth": false`). claude.ai, Claude Desktop and ChatGPT are
added from the app: see the [docs](https://docs.alexein.ai/mcp).

`connect --remove` takes out what `connect` added, through each tool's own command and at the scope
it was added at (`claude plugin uninstall`, `claude mcp remove --scope user`, `copilot plugin
uninstall`, `codex mcp remove`, `gemini mcp remove --scope user`, `agy plugin uninstall`, `devin mcp
remove -s user`, `openclaw mcp unset`, `opencode plugin remove`, `openclaw plugins uninstall`, `grok
plugin uninstall`, `grok mcp remove`, `kiro-cli mcp remove --scope global`, `cline mcp remove`,
`droid mcp remove`), and by taking the `alexein` entry out of the files it edited (and VS Code's,
OpenCode's and Qwen Code's user settings), with the object it was in where nothing else is left
in that, and Alexein's hooks out of Codex's, with a `.bak` copy kept (`uvx alexein-cli connect
--remove` takes them out too). The memory skill goes when neither Codex nor Muse Code has Alexein any more. It leaves a server
named anything but `alexein`, and a server added to Antigravity without its plugin, and says to take
those out in the tool's own settings, as it does for Codex's plugin. Your memory is untouched, and so is each tool's sign-in:
disconnect a tool in My memory to end that too.

| Flag          | What it does                                                                                                                                                                                                                                                           |
| ------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `[tools]`     | just these, named after `connect` (`connect claude-code cursor`): `claude-code`, `cursor`, `vscode`, `copilot`, `codex`, `gemini-cli`, `antigravity`, `devin`, `opencode`, `openclaw`, `grok`, `kiro`, `zed`, `cline`, `muse`, `amp`, `droid`, `kilo`, `junie`, `qwen` |
| `--no-plugin` | the server alone, not the plugin                                                                                                                                                                                                                                       |
| `--list`      | which tools are here and which have Alexein; change nothing                                                                                                                                                                                                            |
| `--json`      | with `--list`: the same as JSON, `{ tools: [{ id, name, found, added }] }`                                                                                                                                                                                             |
| `--remove`    | take out what `connect` added; goes with the tools named, `--dry-run` and `--yes`                                                                                                                                                                                      |
| `--key <key>` | send this key in a header instead of signing in, for CI; no plugins. `--key -` reads it from stdin                                                                                                                                                                     |
| `--force`     | add it again where Alexein is already; where its plugin is in, it is updated either way                                                                                                                                                                                |
| `--dry-run`   | say what it would run or write, change nothing                                                                                                                                                                                                                         |
| `--yes`       | ask nothing                                                                                                                                                                                                                                                            |

## Memory from the shell

The memory itself, from a terminal or an AI agent's shell: search it, save to it, read one memory
whole, forget, export. `npx @alexein/cli <command>` runs them, and so does `alexein <command>` once
the command is installed. `npx @alexein/cli install` puts it on your PATH, with
`npm install -g @alexein/cli`; `login`, `connect`, `init` and `create` offer to, once, the first time they
run at a terminal.
Upgrade it with `npm update -g @alexein/cli`: a run of `npx @alexein/cli` at a terminal says when the installed one is older.

```bash
alexein login                                  # asks for the key; or --key - and pipe it in
alexein whoami                                 # which key, from where, and whose memory
alexein search "where does dana live"
alexein add "I moved to Lisbon." --self --role user
alexein latest --json                          # the API's JSON, as it came
```

`login` checks the key, then keeps it in the system's keychain - macOS's, or the keyring through
`secret-tool` on Linux - and only what is not secret in `~/.config/alexein/credentials.json`. With
no keychain, or with `--insecure-storage`, the key goes in that file, readable only by you. A login
with either Alexein CLI, Python's or TypeScript's, serves both; `logout` takes it out.

The key is `--key`, else `ALEXEIN_API_KEY`, else your login's. Whose memory is `--user`, else
`ALEXEIN_USER`, else the app user you logged in with (`login --user`), else, for a personal key,
`me`: your own memory, the one your connected apps and AI assistants share. A project's key has no
default - its app users are the project's - so name one.

| Command               | What it does                                                                                            |
| --------------------- | ------------------------------------------------------------------------------------------------------- |
| `search <question>`   | what memory holds for a question; `--after`, `--before`, `--provider`, `--source`, `--check`            |
| `latest`              | the most recent memories, newest first; `--limit`                                                       |
| `open <ref>`          | one memory whole: an excerpt in full, or a fact and what it came from                                   |
| `subject <name>`      | one person or thing: its values, facts and relations                                                    |
| `summary`             | what this memory holds, in brief                                                                        |
| `history <subject>`   | every value it was said to have, and since when                                                         |
| `add <text>`, `add -` | save something, `-` from stdin; `--id`, `--session`, `--role`, `--author`, `--self`, `--kind`, `--wait` |
| `status <item id>...` | how far added items have got                                                                            |
| `forget`              | erase `--item`, `--session` or `--ref` for good; it asks first, or takes `--yes`                        |
| `export`              | everything, as JSON lines; `--out <file>` writes a file only you can read                               |

Every command takes `--user`, `--key`, `--base-url` and `--json`; `alexein <command> --help` lists
the rest. It exits 0 when done, 1 when memory refused or could not be reached, 2 when it was given
wrongly.

`alexein skill` prints a guide for an AI agent with a shell - when to search, when to save, what to
leave to you - to keep as its skill:
`mkdir -p ~/.claude/skills/alexein && alexein skill > ~/.claude/skills/alexein/SKILL.md`.

## `import`

A Mem0 or Supermemory account, moved into Alexein in one command: every user it holds becomes an app
user, with what it holds for them.

```bash
export MEM0_API_KEY=...                  # or SUPERMEMORY_API_KEY
npx @alexein/cli import mem0 --dry-run   # read it all, show the first item, add nothing
npx @alexein/cli import mem0             # then add it
npx @alexein/cli import supermemory --from user_123
```

It reads Mem0's users and each one's memories, or Supermemory's namespaces and each one's documents
(with their text) and memories, page by page, and adds them 500 at a time. A Mem0 memory becomes a
`note`; a Supermemory document a `document`, with its title; a Supermemory memory a `note`. Each keeps
its time as `at`, an id made from its own (`mem0-<id>`, `supermemory-doc-<id>`,
`supermemory-mem-<id>`), and where it came from in `metadata`: `source: "mem0"` and `mem0_id` for
Mem0, the source's own `metadata` kept and `imported_from: "supermemory"` and `supermemory_id` added
for Supermemory. Mem0's categories and agent become `about` tags, its run or session the `session`,
its expiry `expires`. Running it again edits the same items, never copies them. When a run stops, it
names the user it stopped at: run it again, with `--from` that user to carry on from there.

Some of what an account holds is left out, and the last line counts each kind: a Supermemory memory
learned from a document the import brought (memory learns its own from that document) or inferred
and never confirmed, and a Mem0 memory with an agent, an app or a run and no user. With
`--only memories`, every Supermemory memory comes across.

A user's id is kept as its app user id when it fits `X-Alexein-User` (1 to 128 ASCII characters,
no space at either end), and replaced with a stable `u_<digest>` when it does not; each line it
prints says which. A personal key imports one user into your own memory, `me`.

| Flag            | What it does                                                         |
| --------------- | -------------------------------------------------------------------- |
| `--from <id>`   | only this Mem0 `user_id` or Supermemory namespace; again for more    |
| `--user <id>`   | the app user to put one source user in                               |
| `--only <type>` | Supermemory: `documents` or `memories` alone (then every memory)     |
| `--dry-run`     | read everything, print the first item as it would be added, add none |

The source's key is read from `MEM0_API_KEY` or `SUPERMEMORY_API_KEY` only, never a flag, and is never
printed; the Alexein key is found as for the memory commands, and must write. A rate limit is waited
out as long as the answer's `Retry-After` asks, up to two minutes. Guides:
[Move from Mem0](https://docs.alexein.ai/guides/migrate-from-mem0),
[Move from Supermemory](https://docs.alexein.ai/guides/migrate-from-supermemory).

## `init`

Before it writes anything, `init` checks that it is in a JavaScript project, that the project uses
LangGraph (it asks before adding LangGraph to one that does not; `--yes` adds it without asking),
that the installed `@langchain/langgraph` and `@langchain/core` are 1.0 or newer, and which graph
the file is for: `langgraph.json`'s, asking when there are several (or `--graph NAME`). Any of these
can stop it, and then nothing has changed. An existing `memory.ts` is replaced only with `--force`.

Then it writes `memory.ts` beside the graph (else into `src/`, else the root), adds `@alexein/sdk`,
`@langchain/langgraph`, `@langchain/core` and `zod` to the project's dependencies where they are
missing, with the project's own tool (npm, pnpm, yarn or bun, by its lock file or
`packageManager`), and sets up the key: `--key ax_...`, or asked for at a terminal - Enter skips it,
and an empty `ALEXEIN_API_KEY=` waits in `.env`. `--key -` reads it from stdin
(`op read op://dev/alexein/key | npx @alexein/cli init langgraph --key - --yes`), so it is never in
your shell's history; an `ALEXEIN_API_KEY` already in the environment is used as it is. A key it is
given is checked, and a key that only reads is called out when the wiring saves.

| Flag                           | What it does                                                 |
| ------------------------------ | ------------------------------------------------------------ |
| `--nodes-only`, `--tools-only` | the wiring uses only recall and remember, or only the tools  |
| `--check`                      | `CHECK = true`: each memory checked against the query, paid  |
| `--key`, `--base-url`          | `ALEXEIN_API_KEY` and `ALEXEIN_API_URL`, written into `.env` |
| `--key -`                      | the key from stdin, kept out of your shell's history         |
| `--skip-key`                   | do not ask for a key                                         |
| `--dir`, `--file`, `--graph`   | where the file goes, and what it is called                   |
| `--force`                      | replace a file already there                                 |
| `--no-install`                 | print the install command instead of running it              |
| `--dry-run`                    | make every check, say what would happen, change nothing      |
| `--yes`                        | ask nothing - not for the key either: give it with `--key`   |

What it writes, all of it yours to edit:

| Name                                      | What it is                                                           |
| ----------------------------------------- | -------------------------------------------------------------------- |
| `CHECK`, `STRICT`, `MAX_CHARS`, `TIMEOUT` | the settings, at the top of the file                                 |
| `memory`                                  | an `AlexeinMemory` from `@alexein/sdk/langgraph`, made with them     |
| `MemoryAnnotation`, `MemoryState`         | the state with a `memory` field, as an Annotation or a `StateSchema` |
| `MemoryContext`                           | the context schema, with `user_id`                                   |

And what `memory` gives your graph:

| Name                            | What it is                                                                                |
| ------------------------------- | ----------------------------------------------------------------------------------------- |
| `memory.recall`                 | a node: searches the user's memory for their latest message, into `memory`                |
| `memory.remember`               | a node: saves the turn, the user's message and the final reply, under their LangGraph ids |
| `memory.prompt(state)`          | what `recall` found, as a block for your system prompt                                    |
| `memory.tools()`                | `memory_search` and `memory_open`, for a model that looks things up itself                |
| `memory.tools({ write: true })` | the same and `memory_add`, to let the model save as well                                  |

```ts
import { memory, MemoryAnnotation, MemoryContext } from "./memory.js";

const graph = new StateGraph(MemoryAnnotation, MemoryContext)
  .addNode("recall", memory.recall)
  .addNode("agent", agent) // yours: put memory.prompt(state) in its system prompt
  .addNode("remember", memory.remember)
  .addEdge(START, "recall")
  .addEdge("recall", "agent")
  .addEdge("agent", "remember")
  .compile();

await graph.invoke(
  { messages: [new HumanMessage("Where do I live?")] },
  { context: { user_id: "dana" }, configurable: { thread_id: "t-1" } },
);
```

Whose memory is read comes from the run's `context` (or `configurable.user_id`), never from the
model: a tool's run config is filled in by LangGraph, and the model does not see it. A LangGraph
thread is a memory session.

`memory` makes its client on first use, from the settings, so importing `memory.ts` needs no key;
`ALEXEIN_API_KEY` must be set by the first run: `langgraph dev` reads `.env` when `langgraph.json`
has `"env": ".env"`, and a script imports `dotenv/config`. `ALEXEIN_API_URL` is the API's address,
`https://api.alexein.ai` unless set.

Memory being down does not take the graph down: with `STRICT = false`, the default, a turn goes
ahead without its memory, a save is skipped, a tool tells the model memory is unavailable, and each
is logged. A wrong key still throws - that is a mistake to fix.

## `create`

`create` makes a new project for LangGraph.js and the OpenAI Agents SDK; for the others, `init` one
you have. `create langgraph <name>` makes an npm project in TypeScript with a graph, a terminal chat
(`npm run chat -- --user dana`), `langgraph.json` for `npm run dev`, and `memory.ts` as `init`
writes it, wired in. It takes `init`'s presets and key flags, and `--model` for the model, by
`initChatModel`'s name (default `anthropic:claude-sonnet-5-5`), whose LangChain package it adds.

## `doctor`

Checks the memory file, that `@alexein/sdk` and the framework's packages are dependencies and
installed new enough, where `ALEXEIN_API_KEY` and `ALEXEIN_API_URL` come from (`.env`, else the
environment), the key itself with `memory.me()` (one free request), and that `.env` is not
committed. Each failure says how to fix it.

`doctor --json` gives the same checks as one JSON object, for CI or an agent to read:
`{ "ok": false, "root": "...", "checks": [{ "ok": false, "what": "...", "fix": "..." }] }`. A
check's `ok` is `null` when it could not be made. The exit code is the same: 0 when all pass.

## The OpenAI Agents SDK

`init openai-agents` makes the same checks - `@openai/agents` is a dependency or imported, 0.21 or
newer - and writes `memory.ts` beside the file that builds your `Agent` (`new Agent(...)` or
`Agent.create(...)`; asking when there are several, or `--dir`; with none, into `src/` or the
root). It adds `@alexein/sdk`, `@openai/agents` and `zod` 4 where they are missing. `--graph` is
LangGraph's and refused here.

The file holds the same settings and a `memory`, an `AlexeinMemory` from
`@alexein/sdk/openai-agents`, and re-exports the `MemoryContext` type, `{ userId, sessionId? }`:

| Name                                              | What it is                                                                                                                                                 |
| ------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `memory.recall`                                   | a `callModelInputFilter`: searches once a turn, with the user's latest message, and adds what it finds to the instructions of every model call in the turn |
| `memory.remember(result)`                         | saves the turn a run answered - the user's message and the final output, under the agent's name                                                            |
| `memory.tools()`, `memory.tools({ write: true })` | `memory_search` and `memory_open`, and `memory_add`: tools that take the user from the run's context                                                       |

```ts
import { memory, type MemoryContext } from "./memory.js";

const agent = new Agent({ name: "Assistant", tools: memory.tools() });
const result = await run(agent, "Where do I live?", {
  context: { userId: "dana", sessionId: "conv-7" } satisfies MemoryContext,
  callModelInputFilter: memory.recall,
});
await memory.remember(result); // for a stream, once `completed` resolves
```

Memory goes into the instructions, not the conversation, so it is never written into a session,
the Conversations API or `result.history`; it works the same with each. A handoff's next agent gets
it too. A wrong key throws.

`create openai-agents <name>` makes an npm project in TypeScript with `src/agent.ts`, a terminal
chat and `memory.ts`. `--model` names the model (`MODEL` in `.env`); without it, the agent uses the
SDK's default.

## LangChain

`init langchain` writes `memory.ts` beside the file that calls `createAgent` (asking when there are
several, or `--dir`; with none, into `src/` or the root), once `langchain` is a dependency or
imported, 1.2.28 or newer. It adds `@alexein/sdk`, `@langchain/core`, `@langchain/langgraph` and
`zod` where they are missing. `memory` is `alexeinMiddleware()` from `@alexein/sdk/langchain`, made
with the settings, beside the `MemoryContext` schema:

```ts
import { memory, MemoryContext } from "./memory.js";

const agent = createAgent({ model, tools, middleware: [memory], contextSchema: MemoryContext });
await agent.invoke(inputs, { context: { user_id: "dana" }, configurable: { thread_id: "t-1" } });
```

Once a run, what memory holds for the user's latest message goes into the system prompt of every
model call, never into the messages; after the run, the user's message and the final answer are
saved. The model gets `memory_search` and `memory_open` (add `write: true` in the file for
`memory_add`); `--nodes-only` writes `tools: false`. `--tools-only` is refused: for the tools alone,
`init langgraph --tools-only` gives tools `createAgent` takes.

## Mastra

`init mastra` writes `memory.ts` beside the file that builds your `new Agent(...)`, once
`@mastra/core` is a dependency or imported, 1.11 or newer. It adds `@alexein/sdk` and `zod` where
they are missing. `memory` is an `AlexeinMemory` from `@alexein/sdk/mastra`, made with the settings:

```ts
import { memory } from "./memory.js";

const agent = new Agent({
  id: "assistant",
  name: "Assistant",
  instructions: "Be brief.",
  model,
  inputProcessors: [memory], // recall, before the model
  outputProcessors: [memory], // remember, after the turn
  tools: memory.tools(), // memory_search, memory_open; { write: true } adds memory_add
});
await agent.generate(message, { memory: { resource: "dana", thread: "conv-7" } });
```

Whose memory is read is the call's resource (or the one your middleware sets in the request
context), never the model's; its thread is the session.

## The AI SDK

`init ai-sdk` writes `memory.ts` beside the file that calls `generateText` or `streamText` (or
builds a `ToolLoopAgent`), once `ai` is a dependency or imported, 7 or newer. It adds `@alexein/sdk`
and `zod` where they are missing. The file makes one client for the process, on first use, and
gives two functions of the app user and the conversation, to call per request:

```ts
import { memoryMiddleware, memoryTools } from "./memory.js";

const model = wrapLanguageModel({ model: yourModel, middleware: memoryMiddleware(userId, chatId) });
const tools = memoryTools(userId, chatId); // memory_search, memory_open
await generateText({ model, tools, messages });
```

`memoryMiddleware` reads memory before each call, within a short budget, and saves the exchange
after it, in the background (in a serverless function, `await middleware.alexein.flush()` before it
returns); it never throws. `memoryTools` takes `CHECK`, `MAX_CHARS` and `STRICT`. `--nodes-only`
writes the middleware alone, `--tools-only` the tools alone, with `memory_add`.

## License

MIT
