# alexein-cli

Memory from [Alexein](https://alexein.ai) in a LangGraph, LangChain, CrewAI, OpenAI Agents SDK,
Google ADK, Pydantic AI, LlamaIndex, Agno, Strands Agents or Microsoft Agent Framework project, as a
short file you own: one command writes `memory.py` - your settings and the memory, configured,
wired from the [`alexein`](https://docs.alexein.ai/sdks/python) client's integration for your
framework - and adds `alexein[<framework>]` to your project.

```bash
uvx alexein-cli init langgraph                 # a LangGraph project you have
uvx alexein-cli init crewai                    # a crew you have
uvx alexein-cli init openai-agents             # an OpenAI Agents SDK project you have
uvx alexein-cli init langchain                 # ... or langchain, google-adk, pydantic-ai,
                                               # llama-index, agno, strands, agent-framework
uvx alexein-cli create langgraph my-agent      # a new one, with memory wired in
uvx alexein-cli create crewai my-crew
uvx alexein-cli create openai-agents my-agent
uvx alexein-cli doctor                         # is it all set up?
uvx alexein-cli connect                        # Alexein AI in Claude Code, Grok Build, VS Code, ...
uvx alexein-cli connect --remove               # ... and out of them again
uvx alexein-cli connect                        # again: updates Alexein where it is in
uvx alexein-cli search "where does dana live"  # memory itself, once you have logged in
uvx alexein-cli import mem0                    # a Mem0 or Supermemory account, moved in
uvx alexein-cli install                        # alexein on your PATH: type alexein ... from then on
```

The command it installs is `alexein-cli`, also called `alexein`.

The file is yours: edit the settings, rename things, move it. What it imports - recall, saving,
the tools, failing open - comes from the client's module for the framework (`alexein.langgraph`,
`alexein.openai_agents`, `alexein.crewai`, ...), and an upgrade of `alexein` reaches it. Importing it needs no key: the client
is made on the first call to memory, from `ALEXEIN_API_KEY` and `ALEXEIN_API_URL`.

## `init`

Before it writes anything, `init` checks that it is in a Python project, that the project uses
the framework (it asks before going on in one that does not; `--yes` goes on without asking),
that what is installed is new enough (LangGraph 1.2, LangChain 1.0, the OpenAI Agents SDK 0.24,
CrewAI 1.15; and for the others, below, what the client's extra for each needs), and where the
file goes: beside the graph `langgraph.json` names (asking when there are several, or
`--graph NAME`), beside the file that builds your agent, or beside your crew.
Any of these can stop it, and then nothing has changed. An existing `memory.py` is replaced only
with `--force`.

Then it writes `memory.py`, adds `alexein[langgraph]>=0.3.13` (or `[openai-agents]`, `[crewai]`,
the extra named for each framework)
where the project does not depend on it with that extra yet - with the project's own tool: uv,
poetry, pdm, or a line in `requirements.txt` - and sets up the key: `--key ax_...`, or asked for
at a terminal. Enter skips it, and an empty `ALEXEIN_API_KEY=` waits in `.env`. `--key -` reads it
from stdin (`op read op://dev/alexein/key | uvx alexein-cli init langgraph --key - --yes`), so it is
never in your shell's history; an `ALEXEIN_API_KEY` already in the environment is used as it is. A
key it is given is checked, and a key that only reads is called out.

| Flag                         | What it does                                                 |
| ---------------------------- | ------------------------------------------------------------ |
| `--check`                    | `CHECK = True`: each memory checked against the question, paid |
| `--key`, `--base-url`        | the key and memory's address, written into `.env`            |
| `--key -`                    | the key from stdin, kept out of your shell's history         |
| `--skip-key`                 | do not ask for a key                                         |
| `--dir`, `--file`, `--graph` | where the file goes, and what it is called                   |
| `--force`                    | replace a file already there                                 |
| `--no-install`               | print the install command instead of running it              |
| `--dry-run`                  | make every check, say what would happen, change nothing      |
| `--yes`                      | ask nothing - not for the key either: give it with `--key`   |

Every file holds the same four settings, at the top:

| Setting     | Default | What it does                                                        |
| ----------- | ------- | ------------------------------------------------------------------- |
| `CHECK`     | `False` | `True` checks each memory a search finds against the question, at one paid model call |
| `STRICT`    | `False` | `True` raises when memory is down, where by default a turn goes on without it |
| `MAX_CHARS` | `4000`  | how much of what memory holds goes into a prompt                    |
| `TIMEOUT`   | `10.0`  | seconds each attempt at a call may take                             |

A wrong key raises whatever `STRICT` says: that is a mistake to fix, not an outage to ride out.
Memory being down is logged on the `alexein` logger.

### LangGraph

`init langgraph` writes `memory`, with `MemoryState` and `MemoryContext`:

```python
from app.memory import MemoryContext, MemoryState, memory

builder = StateGraph(MemoryState, context_schema=MemoryContext)
builder.add_node("recall", memory.recall)  # what memory holds, into state["memory"]
builder.add_node("agent", agent)  # yours: memory.prompt(state) in its prompt
builder.add_node("remember", memory.remember)  # save the turn
builder.add_edge(START, "recall")
builder.add_edge("recall", "agent")
builder.add_edge("agent", "remember")
graph = builder.compile()

graph.invoke(
    {"messages": [HumanMessage("Where do I live?")]},
    config={"configurable": {"thread_id": "t-1"}},
    context={"user_id": "dana"},
)
```

Or give the model tools to call when it decides to:
`create_agent(model, tools=memory.tools(), context_schema=MemoryContext)` offers `memory_search`
and `memory_open`; `memory.tools(write=True)` adds `memory_add`. The nodes and tools run under
`invoke` and `ainvoke`; `memory.arecall` and `memory.aremember` are the nodes' async
counterparts.

Whose memory is read comes from the run's `context`, never from the model. A LangGraph thread is
a memory session.

### The OpenAI Agents SDK

`init openai-agents` writes `memory`, with `MemoryContext`, beside the file that builds your
`Agent` (asking when there are several, or `--dir`; with none, into the project's package):

```python
from app.memory import MemoryContext, memory

agent = Agent(name="Assistant", tools=memory.tools())
result = await Runner.run(
    agent,
    "Where do I live?",
    context=MemoryContext(user_id="dana", session_id="conv-7"),
    run_config=RunConfig(call_model_input_filter=memory.recall),
)
await memory.remember(result)  # for run_streamed, once its events are consumed
```

`memory.recall` searches once a turn and adds what it finds to the instructions of every model
call in the turn, so it is never written into a `Session`, the Conversations API or
`to_input_list()`. Any context with a `user_id` will do.

### CrewAI

`init crewai` writes `alexein_memory` - CrewAI's own memory, kept in Alexein - and `whose`,
beside a classic crew (`@CrewBase` in `src/<pkg>/crew.py`) or a JSON one (`crew.jsonc`). Flows
are not supported yet.

```python
from my_crew.memory import alexein_memory, whose


@CrewBase
class MyCrew:
    memory = alexein_memory

    @before_kickoff
    def whose_memory(self, inputs):
        return whose(inputs)

    @crew
    def crew(self) -> Crew:
        return Crew(agents=self.agents, tasks=self.tasks, memory=self.memory)


MyCrew().crew().kickoff(inputs={"user_id": "dana", "topic": "..."})
```

A JSON crew points `crew.jsonc` at the same two names:

```jsonc
"memory": {"python": "memory.alexein_memory"},
"before_kickoff_callbacks": [{"python": "memory.whose"}]
```

CrewAI then recalls the user's memory before every task, saves what each task learned, and gives
every agent its memory tools. Every kickoff names its user in `inputs["user_id"]`; the key is
checked at kickoff, once per process. `whose` is a function in the file rather than
`alexein_memory.whose` because CrewAI keeps only module-level callbacks when it restores a
checkpoint. Without CrewAI's memory: `Agent(..., tools=alexein_memory.tools("dana"))`, and
`alexein_memory.save_result("dana", output)` after the run.

### LangChain, Google ADK, Pydantic AI, LlamaIndex, Agno, Strands and Agent Framework

`init <framework>` finds the framework from the project's dependencies or imports, checks what is
installed against what `alexein[<framework>]` needs, and writes `memory.py` beside the file that
builds the agent (asking when there are several, or `--dir`; with none, into the project's
package). Whose memory is read is always your code's choice, never the model's.

- `init langchain` (`langchain` 1.2.11): `memory`, an `AlexeinMiddleware`, and `MemoryContext`.
  `create_agent(model, middleware=[memory], context_schema=MemoryContext)`, run with
  `context={"user_id": "dana"}`.
- `init google-adk` (`google-adk` 1.26): `memory`, ADK's own memory service.
  `LlmAgent(before_model_callback=memory.recall, after_agent_callback=memory.remember)` and
  `Runner(..., memory_service=memory)`; the user is the one the session runs for.
- `init pydantic-ai` (`pydantic-ai-slim` 2.77): `memory`, a capability, and `MemoryDeps`.
  `Agent(model, deps_type=MemoryDeps, capabilities=[memory])`, run with
  `deps=MemoryDeps(user_id="dana")`.
- `init llama-index` (`llama-index-core` 0.14.12): `memory_block(user_id)`, a memory block for
  one app user. `Memory.from_defaults(memory_blocks=[block])` and
  `FunctionAgent(..., tools=block.tools())`.
- `init agno` (`agno` 3): `memory`. `Agent(instructions=memory.instructions("..."),
  tools=[memory.tools()], pre_hooks=[memory.recall], post_hooks=[memory.remember])`, run with
  `user_id="dana"`.
- `init strands` (`strands-agents` 1.62): `memory`, hooks. `Agent(hooks=[memory],
  tools=memory.tools())`, invoked with `invocation_state={"user_id": "dana"}`.
- `init agent-framework` (`agent-framework-core` 1.15): `memory`, a context provider.
  `Agent(client, context_providers=[memory], tools=memory.tools())`, with
  `session.state["user_id"]` set on each user's session.

Each recalls what memory holds for the user's message before the model, saves the turn after it,
and gives the model `memory_search` and `memory_open` (and `memory_add` with `write=True`). The
file's docstring shows the wiring, and `init` prints it.

## `create`

`create <framework> <name>` makes a uv project with memory wired in, and `memory.py` as `init`
writes it, for LangGraph, the OpenAI Agents SDK and CrewAI (for the others, `init` a project you
have):

- `create langgraph` - a graph that recalls, searches and remembers, a terminal chat
  (`uv run -m <package>.chat --user dana`, where `<package>` is the name in lower case with `-`
  as `_`), and `langgraph.json` for `uv run langgraph dev`. `--model` names the model by
  `init_chat_model`'s name (default `anthropic:claude-sonnet-5-5`), whose LangChain package it
  adds.
- `create openai-agents` - an agent and a terminal chat. `--model` names the model (`MODEL` in
  `.env`); without it, the SDK's default.
- `create crewai` - a classic crew with one assistant agent and `uv run run_crew --user dana
  "..."`. `--model` takes CrewAI's `provider/model` name (default `anthropic/claude-sonnet-5-5`)
  and adds the CrewAI extra that provider needs.

It takes `init`'s `--check` and key flags.

## `doctor`

Checks the memory file, that `alexein` is a dependency with the framework's extra, the installed
versions, that the integration module imports in the project's own `.venv`, `ALEXEIN_API_KEY`
and `ALEXEIN_API_URL` (in `.env` or the environment), the key (with `memory.me()`, which is free)
and that `.env` is not committed. Each failure says how to fix it.

`doctor --json` gives the same checks as one JSON object, for CI or an agent to read:
`{"ok": false, "root": "...", "checks": [{"ok": false, "what": "...", "fix": "..."}]}`. A check's
`ok` is `null` when it could not be made. The exit code is the same: 0 when all pass.

## `connect`

Alexein AI in the AI tools you already use, in one command - the same as `npx @alexein/cli
connect`, with no Node needed:

```bash
uvx alexein-cli connect
```

It finds Claude Code, Grok Build (formerly Cursor), VS Code, GitHub Copilot CLI, Codex, Gemini CLI, Antigravity, Devin
Desktop, OpenCode, OpenClaw, Grok Build terminal, Kiro, Zed, Cline, Muse Code, Amp, Factory Droid, Kilo Code,
Junie and Qwen Code on this computer, says which have Alexein already, and asks before adding it to
the rest. Each tool is told through its own command where it has one (`claude mcp add`, `code
--add-mcp`, `codex mcp add`, `opencode mcp add --global`, `openclaw mcp set`, `kiro-cli mcp add`,
`cline mcp add`, `droid mcp add`, `qwen mcp add`, ...), so it writes its own settings. The others get the `alexein` entry alone in their settings file, everything else kept,
and a copy of the file beside it (`.bak`): Grok Build's `~/.cursor/mcp.json`, Zed's
`~/.config/zed/settings.json`, Muse Code's `~/.config/muse/settings.json`, Amp's
`~/.config/amp/settings.json`, Kilo Code's `~/.config/kilo/kilo.jsonc`, Junie's
`~/.junie/mcp/mcp.json`, and Devin Desktop's and Kiro's (`~/.kiro/settings/mcp.json`) when their CLI
is not installed. A settings file with comments keeps them, VS Code's `mcp.json` too: only the
`alexein` entry changes. Two runs at once on one computer wait for each other, so neither loses
what the other wrote.
Claude Code, Copilot CLI, Antigravity, OpenCode, OpenClaw and Grok Build terminal get Alexein AI's plugin,
which adds the same server and tells the agent when to search and save (OpenCode: `opencode plugin
add @alexein/opencode`; OpenClaw: `openclaw plugins install npm:@alexein/openclaw`, which asks you
to review its access to your conversations; Grok Build terminal: `grok plugin install --trust
Alexein-AI/claude-plugins#plugins/alexein`, where `--trust` approves the plugin's hooks for you,
since it asks for that before it installs a plugin, and `connect` says so). A server `connect`
added to OpenCode, OpenClaw or Grok Build terminal before goes first, as the plugin brings its own; `connect
opencode openclaw grok --force` moves an earlier setup to the plugins. Where a plugin does not install, the tool gets the server
alone instead (`claude mcp add` for Claude Code, `grok mcp add` for Grok Build terminal), and `connect` says
why; for Copilot CLI and Antigravity it says to run it again with `--no-plugin`. The plugins sign themselves
in: for Claude Code, Copilot CLI, OpenCode and Grok Build terminal, once, the next time the tool starts (or
run `/alexein:sign-in` in Grok Build terminal); in OpenClaw, send `/alexein sign-in` to your agent. Codex
and Muse Code get the server and a skill that tells them how to use it, in
`~/.agents/skills/alexein-memory/` (Muse Code's once its settings are edited); `npx @alexein/cli
connect` also gives Codex Alexein's hooks, which need Node.js. Where Codex has Alexein AI's plugin
already (`codex plugin add alexein@alexein`), `connect` adds nothing beside it.

To update, run `connect` again. Where a tool has Alexein AI's plugin, `connect` updates it with the
tool's own command, and asks first: Claude Code `claude plugin marketplace update alexein`, then
`claude plugin update alexein@alexein`; Copilot CLI `copilot plugin marketplace update alexein-ai`,
then `copilot plugin update alexein-ai@alexein-ai`; OpenCode `opencode plugin update
@alexein/opencode`; OpenClaw `openclaw plugins update alexein`; Grok Build terminal `grok plugin
update alexein`. It puts in the Codex's and Muse Code's memory skill this version ships, unless you made the skill your own.
Antigravity's CLI has no command that updates a plugin: `connect` says to run `agy plugin uninstall
alexein-ai`, then `connect` again. Start a new session in each tool updated. For Claude Code and
Copilot CLI, `connect` also turns on auto-update for Alexein's marketplace (`"autoUpdate": true` on
its entry under `extraKnownMarketplaces` in the tool's user settings, unless you set it either way),
so later releases arrive by themselves when a session starts. A tool that has the server alone is
left as it is.

Then you sign in to Alexein from each tool, and keep **Read and save** so it can save: `connect`
says where, and starts the sign-in itself where a tool can from the terminal (Codex, Muse Code,
Factory Droid, and the servers added with `--no-plugin` to Claude Code, OpenCode and OpenClaw).
No key is written anywhere. With `--key`, a settings file `connect` writes the key into, and the one Gemini CLI, Qwen Code or Cline
writes it into, is made readable by you alone,
a failed command's output is shown with the key masked, and Kilo Code's entry turns its own
sign-in off (`"oauth": false`). claude.ai, Claude Desktop and ChatGPT are added from the app: see
the [docs](https://docs.alexein.ai/mcp).

`connect --remove` takes out what `connect` added, through each tool's own command and at the scope
it was added at (`claude plugin uninstall`, `claude mcp remove --scope user`, `copilot plugin
uninstall`, `codex mcp remove`, `gemini mcp remove --scope user`, `agy plugin uninstall`, `devin mcp
remove -s user`, `openclaw mcp unset`, `opencode plugin remove`, `openclaw plugins uninstall`, `grok
plugin uninstall`, `grok mcp remove`, `kiro-cli mcp remove --scope global`, `cline mcp remove`,
`droid mcp remove`), and by taking the `alexein` entry out of the files it edited and out of VS
Code's, Qwen Code's and OpenCode's (OpenCode has no command for it), with the object it was in
where nothing else is left in that, and a `.bak` copy kept; and the hooks `npx @alexein/cli connect`
gave Codex. It leaves a server named anything but `alexein`, and a server added to Antigravity without
its plugin, and says to take those out in the tool's own settings, as it does for Codex's plugin.
Your memory is untouched, and so
is each tool's sign-in: disconnect a tool in My memory to end that too.

| Flag             | What it does                                                                                        |
| ---------------- | --------------------------------------------------------------------------------------------------- |
| `[tools]`        | just these, named after `connect` (`connect claude-code cursor`): `claude-code`, `cursor`, `vscode`, `copilot`, `codex`, `gemini-cli`, `antigravity`, `devin`, `opencode`, `openclaw`, `grok`, `kiro`, `zed`, `cline`, `muse`, `amp`, `droid`, `kilo`, `junie`, `qwen` |
| `--no-plugin`    | the server alone, not the plugin                                                                    |
| `--list`         | which tools are here and which have Alexein; change nothing                                         |
| `--json`         | with `--list`: the same as JSON, `{"tools": [{"id", "name", "found", "added"}]}`                    |
| `--remove`       | take out what `connect` added; goes with the tools named, `--dry-run` and `--yes`                          |
| `--key <key>`    | send this key in a header instead of signing in, for CI; no plugins. `--key -` reads it from stdin  |
| `--force`        | add it again where Alexein is already; where its plugin is in, it is updated either way             |
| `--dry-run`      | say what it would run or write, change nothing                                                      |
| `--yes`          | ask nothing                                                                                         |

## Memory from the shell

The memory itself, from a terminal or an AI agent's shell: search it, save to it, read one memory
whole, forget, export. `uvx alexein-cli <command>` runs them, and so does `alexein <command>` once
the command is installed. `uvx alexein-cli install` puts it on your PATH, with
`uv tool install alexein-cli`; `login`, `connect`, `init` and `create` offer to, once, the first time they
run at a terminal.
Upgrade it with `uv tool upgrade alexein-cli`: a run of `uvx alexein-cli` at a terminal says when the installed one is older.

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

| Command                | What it does                                                                                          |
| ---------------------- | ----------------------------------------------------------------------------------------------------- |
| `search <question>`    | what memory holds for a question; `--after`, `--before`, `--provider`, `--source`, `--check`          |
| `latest`               | the most recent memories, newest first; `--limit`                                                     |
| `open <ref>`           | one memory whole: an excerpt in full, or a fact and what it came from                                 |
| `subject <name>`       | one person or thing: its values, facts and relations                                                  |
| `summary`              | what this memory holds, in brief                                                                      |
| `history <subject>`    | every value it was said to have, and since when                                                       |
| `add <text>`, `add -`  | save something, `-` from stdin; `--id`, `--session`, `--role`, `--author`, `--self`, `--kind`, `--wait` |
| `status <item id>...`  | how far added items have got                                                                          |
| `forget`               | erase `--item`, `--session` or `--ref` for good; it asks first, or takes `--yes`                      |
| `export`               | everything, as JSON lines; `--out <file>` writes a file only you can read                             |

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
uvx alexein-cli import mem0 --dry-run   # read it all, show the first item, add nothing
uvx alexein-cli import mem0             # then add it
uvx alexein-cli import supermemory --from user_123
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

## License

MIT
