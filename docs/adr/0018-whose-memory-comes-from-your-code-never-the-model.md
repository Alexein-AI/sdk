# 18. Whose memory is used comes from the application's code, never from the model

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

One agent often serves many people at the same time. A model can be talked into writing any value in a tool's
arguments, so a user id that the model fills in would open another person's memory. In a call, the name that a
participant gives is also not proof of who they are.

## Decision

The user is read from the run's context, the binding or the node's field that the application sets, and tools do not
show it to the model. A run with no user stops with an error before the model is called. In the voice package a
participant's identity gets a namespace of its own, so a caller named like one of the application's users never reads
that user's memory, while an id that the backend wrote is used as it is. The rule for which identities are used
unchanged stays as it was when it was first released, although the API now takes more, because a change would move
people away from the memory they have.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_identity.py`

- `_USABLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,34}")`: Which identities are used as they are: 1 to 35 letters, digits, `.`, `_` and `-`, starting with a letter or digit - the rule app user ids had until 2026-11-23. The API now takes any id up to 128 characters, but this stays as it was, so every identity keeps the memory it has always had. One that passes is used as it is, the same memory your backend writes to; any other is hashed.
- `_MADE = re.compile(r"lk-[0-9a-f]{24}")`: What this module makes: an identity that already looks like one is hashed again, so nobody can pick an identity that lands in somebody else's memory.
- `return found if _USABLE.fullmatch(found) else app_user_id(found)`: Your backend wrote it, so an id it already holds - one this module made included - is kept.

### `integrations/livekit/tests/test_parts.py`

- `uuid = "6f1c2b9e-3d4a-4e5f-8a7b-9c0d1e2f3a4b"`: A UUID with its dashes is 36 characters, one more than `_USABLE` takes: hashed, as it always was, so its memory stays where it is (the API takes it as it is since 2026-11-23).
- `assert from_participant(dana) == participant_id("dana") != "dana"`: Apart from the ids a backend writes: a caller named "dana" never reads user "dana"'s memory.
- `forged = _participant(participant_id("dana"), rtc.ParticipantKind.PARTICIPANT_KIND_STANDAR`: A forged namespace id is hashed again, so it names nobody else's memory.

### `integrations/n8n/credentials/AlexeinApi.credentials.ts`

- `export class AlexeinApi implements ICredentialType {`: An API key from the Alexein console. The app user is not part of the credential: it changes per item, so it is a field on the node.

### `python/src/alexein/agent_framework.py`

- `@tool(name="memory_search", description=shared.SEARCH_DESCRIPTION)`: `ctx` is filled in by the agent and never shown to the model.

### `python/src/alexein/agno.py`

- `user_id = self._whose(run_context)`: first: a run with no user says so
- `memory = self.memory`: `run_context` is filled in by Agno and never shown to the model.

### `python/src/alexein/crewai.py`

- `_user: ContextVar[tuple[object, str] | None] = ContextVar("alexein_user", default=None)`: The user is held per run, not on the memory, so one memory serves every run - concurrent runs for different users too: each kickoff has a context of its own, and CrewAI saves in a copy of it. The user is tied to the kickoff that named it, so a later crew on the same memory that skips `whose` never inherits it.
- `alexein_memory = AlexeinMemory()`: One memory for every run - it holds no user - and for a JSON crew to point at: `"memory": {"python": "alexein.crewai.alexein_memory"}`.

### `python/src/alexein/google_adk.py`

- `async def memory_search(query: str, tool_context: ToolContext) -> str:`: ADK fills in `tool_context` and never shows it to the model.

### `python/src/alexein/langgraph.py`

- `user_id = _user_id(context, config)`: first: a run with no user says so
- `def found(answer: SearchResult) -> str:`: `runtime` is filled in by LangGraph and never shown to the model.

### `python/src/alexein/openai_agents.py`

- `def tool(description: str) -> Any:`: The context is filled in by the Runner and never shown to the model.

### `python/src/alexein/pydantic_ai.py`

- `user = self.user(ctx.deps)`: a run with no user stops here, before the model

### `python/src/alexein/strands.py`

- `user = self.user(event.agent, event.invocation_state)`: a run with no user stops here
- `def found(answer: SearchResult) -> str:`: `tool_context` is filled in by Strands and never shown to the model.
- `memory_hooks = AlexeinHooks()`: One provider for every agent - it holds no user of its own - reading the user from each agent's or invocation's state.

### `typescript/src/ai-sdk/tools.ts`

- `import { type Tool, tool } from "ai";`: Memory as tools for the Vercel AI SDK: `memory_search`, `memory_open` and `memory_add`, for `generateText`, `streamText` or a `ToolLoopAgent` - the model calls them when it decides to. Whose memory they read is the `userId` your code passes; no tool takes a user, so a model cannot ask for anybody else's.

### `typescript/src/langchain/index.ts`

- `userIdOf(run);`: first: a run with no user says so, whatever else is missing

### `typescript/src/langgraph/index.ts`

- `const user = this.user(config);`: first: a run with no user says so, whatever else is missing

### `typescript/src/mastra/index.ts`

- `const user = this.userOf(runOwner(requestContext, messageList));`: first: no user says so

### `typescript/src/openai-agents/tools.ts`

- `import { type FunctionTool, type RunContext, tool } from "@openai/agents";`: The tools an agent is given: `memory_search`, `memory_open` and `memory_add`. The run context is filled in by the runner and never shown to the model, so a model cannot ask for anybody else's memory.
