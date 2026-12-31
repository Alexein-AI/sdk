# 2. Each framework is tested for real, in an environment of its own

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The integrations and the files the CLIs write run inside frameworks that cannot be installed together. CrewAI and the
OpenAI Agents SDK need different major versions of `openai`, Pydantic AI needs a newer `pydantic` than CrewAI, and Mastra
and the AI SDK need a newer Node.js than the packages do. A stand-in for a framework would not show when the framework
changes.

## Decision

Every framework has its own dependency group and its own CI job, and its tests run the framework itself. Only the
model, the network and what a framework would download are stood in for. The oldest supported version is tested where a
package names one. Test files that write to disk each use a folder of their own, inside the package so that its
dependencies resolve, because they run in parallel. One environment for everything was turned down, because it cannot be
installed.

## Where it applies

### `.github/workflows/cli-python-ci.yml`

- `group: ["crewai", "openai-agents", "langchain", "google-adk", "pydantic-ai", "llama-index"`: CrewAI and the OpenAI Agents SDK need different majors of openai, and Pydantic AI a newer pydantic than CrewAI: each framework's templates run in an environment of their own.

### `.github/workflows/livekit-ci.yml`

- `- run: uv run --with "livekit-agents==1.5.1" pytest -q`: The oldest LiveKit Agents it supports, as pyproject's floor says.

### `.github/workflows/python-ci.yml`

- `group: ["crewai", "openai-agents", "langchain", "google-adk", "pydantic-ai", "llama-index"`: CrewAI and the OpenAI Agents SDK need different majors of openai, and Pydantic AI a newer pydantic than CrewAI: each framework's tests run in an environment of their own.

### `.github/workflows/typescript-ci.yml`

- `if [ "${{ matrix.node }}" != "20" ]; then`: Mastra needs Node 22.13 or newer.

### `integrations/cli-js/test/agents.ts`

- `import {`: A stand-in for the model an OpenAI Agents SDK agent talks to, of which the SDK for JavaScript has none: it answers each call with the next step of a script.
- `const id = responseId ?? "";`: The protocol's output type is narrower than the runner's; the items are the same.

### `integrations/cli-js/test/create.test.ts`

- `const GENERATED = ALL_GENERATED + "create/";`: This file's own corner, so files running in parallel never remove each other's.

### `integrations/cli-js/test/frameworks-cli.test.ts`

- `const GENERATED = ALL_GENERATED + "frameworks-cli/";`: This file's own corner, so files running in parallel never remove each other's.

### `integrations/cli-js/test/frameworks-template.test.ts`

- `import { execFileSync } from "node:child_process";`: The `memory.ts` that `npx @alexein/cli init langchain | mastra | ai-sdk` writes, imported as written - its client made from its own settings - and run inside the framework: LangChain's `createAgent` with its fake chat model, a Mastra `Agent` and the AI SDK's `generateText` with the AI SDK's mock model, through the real `@alexein/sdk`, against a recorded memory API. And checked as a developer's project would check it: strict TypeScript, and prettier at its defaults. Mastra and the AI SDK 7 need Node 22: on Node 20 their runs are skipped, and their files are still type-checked.
- `const GENERATED = ALL_GENERATED + "frameworks-template/";`: This file's own corner, so files running in parallel never remove each other's.

### `integrations/cli-js/test/helpers.ts`

- `export const GENERATED = fileURLToPath(new URL("./.generated/", import.meta.url));`: Inside the package, so what is written there resolves this package's dependencies.

### `integrations/cli-js/test/openai-agents-cli.test.ts`

- `const GENERATED = ALL_GENERATED + "openai-agents-cli/";`: This file's own corner, so files running in parallel never remove each other's.

### `integrations/cli-js/test/openai-agents-template.test.ts`

- `const GENERATED = ALL_GENERATED + "openai-agents-template/";`: This file's own corner, so files running in parallel never remove each other's.

### `integrations/cli-js/test/template.test.ts`

- `const GENERATED = ALL_GENERATED + "template/";`: This file's own corner, so files running in parallel never remove each other's.
- `execFileSync(`: --ignore-path: this package's own .prettierignore skips test/.generated, which would pass the check without making it.

### `integrations/cli-python/pyproject.toml`

- `dev = [`: The frameworks only to run the written files in tests; the CLI never imports them. CrewAI 1.15 needs openai<3 and the OpenAI Agents SDK since 0.21 needs openai>=3, so the two are groups that never share an environment: CI runs the tests once with each (`--group crewai`, `--group openai-agents`). The SDK's 0.24 for its scripted model, `agents.testing`. python-dotenv, which the projects `create` makes load .env with: the framework groups bring it to some environments, not all.
- `langchain = ["langchain>=1.2.11", "langgraph>=1.2"]`: The frameworks the client's later integrations are for, each in an environment of its own, as the client's tests run them. Pydantic AI needs a newer pydantic than CrewAI 1.15.
- `[tool.uv.sources]`: The client from this repository while developing, so the CLI is tested against the alexein it ships beside. A published build depends on alexein from PyPI, as `dependencies` says.
- `filterwarnings = ["ignore::DeprecationWarning"]`: The frameworks' own deprecations are theirs, not this package's.

### `integrations/cli-python/src/alexein_cli/crews.py`

- `CREWAI_MINIMUM = "1.15"`: `alexein.crewai` subclasses CrewAI's `Memory`, which CrewAI does not document as a place to extend: it was verified against 1.15, and a newer CrewAI is used with a warning, not refused.

### `integrations/cli-python/tests/test_agent_framework_template.py`

- `"""The 'memory.py' that 'alexein-cli init agent-framework' writes, given to Microsoft Agen`: Microsoft Agent Framework is installed only with its group: these run with `uv sync --no-default-groups --group dev --group agent-framework`.

### `integrations/cli-python/tests/test_agno_template.py`

- `"""The 'memory.py' that 'alexein-cli init agno' writes, wired into Agno's own 'Agent' - wi`: Agno is installed only with its group: these run with `uv sync --no-default-groups --group dev --group agno`.

### `integrations/cli-python/tests/test_create_crewai.py`

- `"""'alexein-cli create crewai <name>': a classic crew with memory wired in - its files, wh`: CrewAI and the OpenAI Agents SDK are never installed together (see pyproject.toml).

### `integrations/cli-python/tests/test_crewai_template.py`

- `"""The 'memory.py' that 'alexein-cli init crewai' writes, run inside real CrewAI crews - C`: CrewAI and the OpenAI Agents SDK are never installed together (see pyproject.toml).

### `integrations/cli-python/tests/test_google_adk_template.py`

- `"""The 'memory.py' that 'alexein-cli init google-adk' writes, wired into ADK's own 'Runner`: Google ADK is installed only with its group: these run with `uv sync --no-default-groups --group dev --group google-adk`.

### `integrations/cli-python/tests/test_langchain_template.py`

- `"""The 'memory.py' that 'alexein-cli init langchain' writes, given to LangChain's own`: LangChain comes with the dev group; `--group langchain` holds it at 1.2.11 or newer, as `alexein[langchain]` does.

### `integrations/cli-python/tests/test_llama_index_template.py`

- `"""The 'memory.py' that 'alexein-cli init llama-index' writes, its block given to LlamaInd`: These run where LlamaIndex is installed: `uv sync --no-default-groups --group dev --group llama-index`.
- `memory = Memory.from_defaults(`: A word count stands in for LlamaIndex's tokenizer, which downloads its tables on first use.

### `integrations/cli-python/tests/test_openai_agents_cli.py`

- `"""'alexein-cli init openai-agents', 'create openai-agents' and 'doctor' on what they make`: CrewAI and the OpenAI Agents SDK are never installed together (see pyproject.toml).

### `integrations/cli-python/tests/test_openai_agents_template.py`

- `"""The 'memory.py' that 'alexein-cli init openai-agents' writes, run inside the OpenAI Age`: CrewAI and the OpenAI Agents SDK are never installed together (see pyproject.toml).

### `integrations/cli-python/tests/test_pydantic_ai_template.py`

- `"""The 'memory.py' that 'alexein-cli init pydantic-ai' writes, given to Pydantic AI's own `: Pydantic AI and CrewAI are never installed together (see pyproject.toml): these run with `uv sync --no-default-groups --group dev --group pydantic-ai`.

### `integrations/cli-python/tests/test_strands_template.py`

- `"""The 'memory.py' that 'alexein-cli init strands' writes, given to a Strands 'Agent' - wi`: Strands Agents is installed only with its group: these run with `uv sync --no-default-groups --group dev --group strands`.

### `integrations/livekit/e2e/room.py`

- `warnings.filterwarnings("ignore", message="The HMAC key")`: the 6-byte dev secret
- `await lk.room.create_room(`: departure_timeout 5 s: the job ends soon after we leave (server default is 20 s)
- `deadline = time.monotonic() + 120`: a first run after install can take ~80 s to import
- `os._exit(rc)`: skip interpreter teardown: livekit.rtc's FfiHandle.__del__ asserts noisily (and harmlessly) when Room handles are collected after the FFI server has gone

### `integrations/livekit/pyproject.toml`

- `dependencies = ["alexein>=0.3.13", "livekit-agents>=1.5.1,<2"]`: 1.5.1 is the oldest LiveKit Agents the tests pass on (CI runs it); 2.0 is a beta with a new API.

### `python/pyproject.toml`

- `dev = [`: The frameworks, to run the integrations in tests. CrewAI 1.15 needs openai<3 and the OpenAI Agents SDK since 0.21 needs openai>=3, so the two are groups that never share an environment: the tests run once with each (`crewai`, a default group, and `openai-agents`). The SDK's 0.24 for its scripted model, `agents.testing`. Pydantic AI needs pydantic>=2.14 on Python 3.15 and CrewAI 1.15 pydantic<2.13, so the `pydantic-ai` group never shares an environment with `crewai` either. The model clients `alexein.wrap` wraps, to run it against the real ones: openai comes with both framework groups.
- `agent-framework = ["agent-framework-core>=1.15"]`: Microsoft Agent Framework: its core alone, which holds the agent, the context provider and the tools; the tests drive it with a scripted chat client of their own.
- `google-adk = ["google-adk>=1.26"]`: Google ADK installs beside either, but is tested in an environment of its own, as they are.

### `python/tests/test_llama_index.py`

- `return Memory.from_defaults(`: A word count stands in for LlamaIndex's tokenizer, which downloads its tables on first use.

### `typescript/test/integrations/agents.ts`

- `import {`: A stand-in for the model an OpenAI Agents SDK agent talks to, of which the SDK for JavaScript has none: it answers each call with the next step of a script.

### `typescript/vitest.config.ts`

- `const [major = 0, minor = 0] = process.versions.node.split(".").map(Number);`: Mastra runs on Node 22.13 or later: on older Node its tests are left out.
