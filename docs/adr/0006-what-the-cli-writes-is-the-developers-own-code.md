# 6. What the CLI writes is the developer's own code

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A generated file that the tool changes again later cannot be edited safely. People stop using a command that installs or
changes things they did not ask for. A developer's project also has its own framework, versions and settings.

## Decision

`init` and `create` write a short memory file that the developer owns, and nothing goes back into it later. The CLI
installs only the packages that the file imports, never writes a key it was not given, and changes only the lines of
`.env` that it knows. It does not import any framework itself. The lowest versions it asks for are the first ones that
have what the file uses, so they are raised together with the file.

## Where it applies

### `integrations/cli-js/src/cli.ts`

- `import { readFileSync } from "node:fs";`: `@alexein/cli` (the `alexein-cli` command), in the manner of shadcn: what it writes is the developer's own code from then on, readable and editable, and nothing in this package reaches back into it. The memory itself comes from `@alexein/sdk`, which the written file imports. npx @alexein/cli init langgraph memory for a LangGraph.js project you have npx @alexein/cli init openai-agents ... or an OpenAI Agents SDK one npx @alexein/cli init langchain ... or a LangChain, Mastra or AI SDK one npx @alexein/cli create <framework> X a new project with memory wired in npx @alexein/cli doctor whether a project is set up for memory npx @alexein/cli connect Alexein AI in the AI tools on this computer npx @alexein/cli connect --remove ... and out of them again alexein search "where does dana live" memory itself: search, add, forget, export ... alexein import mem0 a Mem0 or Supermemory account, moved into memory Node's standard library and `@alexein/sdk` only. Never an installer of anything but the packages the written files import, and never a writer of a key it was not given.
- `const FLAGS = {`: `sdk` is for development only: it installs @alexein/sdk from a path or tarball instead of npm, and `--help` leaves it out. Its note sits here, not beside it, so the bundle does not carry it.

### `integrations/cli-js/src/env.ts`

- `import { existsSync, readFileSync, writeFileSync } from "node:fs";`: The project's `.env`: the key and the address memory is reached at, read and set one line at a time so every other line in the file stays exactly as it was. And the check that a key works. Not a dotenv parser: `KEY=value` lines, optionally quoted, are all it reads, which is all it ever writes.

### `integrations/cli-js/src/project.ts`

- `export function agentDirs(root: string, framework = "openai-agents"): string[] {`: The directories of the project's files that import the framework and build its agent, in order. A memory file this CLI wrote is not one, though its comment shows a `new Agent(...)`.

### `integrations/cli-js/src/render.ts`

- `import { readFileSync } from "node:fs";`: Templates into source: the parts a preset leaves out cut away, and the values filled in. A template marks each optional part with a pair of comment lines, `// >>> nodes` and `// <<< nodes`, around whole lines; what is not asked for is dropped with its markers, and the markers of what is kept are dropped too, so the written file carries none of this. Values are `{name}` placeholders, filled by plain replacement, since the code around them is full of braces of its own.

### `integrations/cli-js/src/scaffold.ts`

- `export const MINIMUMS: Record<string, Record<string, string>> = {`: What each framework's file needs, at least: `@alexein/sdk` 0.3.12, the first whose integrations take `check`, which every file passes; and the peer dependencies those import - LangGraph.js 1 and LangChain core 1; the OpenAI Agents SDK 0.21 and zod 4, which it asks for; LangChain 1.2.28; Mastra 1.11; the AI SDK 7.

### `integrations/cli-python/pyproject.toml`

- `dependencies = ["alexein>=0.3.13", "httpx>=0.28"]`: The client, for the key's check; everything else is the standard library, and httpx, which the client is built on, to read Mem0 and Supermemory for `import`: 0.28 or newer, which sends JSON as compact UTF-8, as `import` measures a request. The CLI never imports a framework: the files it writes do, through the client's extras.

### `integrations/cli-python/src/alexein_cli/project.py`

- `_IMPORTED_AS = {`: What each framework's package is imported as, and the distributions that declare it: a project may depend on `pydantic-ai` or on `pydantic-ai-slim`, which it brings.

### `integrations/cli-python/src/alexein_cli/scaffold.py`

- `CLIENT = "alexein"`: The client the written file imports: 0.3.13, the first whose integrations take `check`.
- `MINIMUMS = {`: What each framework's file needs installed, at least - the client, and the framework as the client's extra for it requires it. LangGraph's: 1.2, whose runtime carries the thread a node runs in (the session what is saved belongs to). The OpenAI Agents SDK's: 0.24. CrewAI's: nothing beyond CrewAI, which the crew has already and `crews.py` checks. The others: what the client's extra for each asks for.
