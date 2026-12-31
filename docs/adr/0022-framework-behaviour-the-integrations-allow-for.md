# 22. The integrations follow what each framework does, not only what its documentation says

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

Each framework has behaviour that its types do not show. LiveKit gives the instructions a time within a millisecond of
the user's words. CrewAI hides an error raised in memory and gives its answer inside a longer text. LlamaIndex and
Pydantic AI can run each call on an event loop of its own, and an async client belongs to the loop it first ran on.

## Decision

Voice recall is placed by position and not by time, and there is one client for each event loop. For Agno and Strands
the docstring of a tool is written for the model, because they send it. For Mastra, the user and thread that the
application's middleware sets win over the call's options, as they do in Mastra itself. Code that looks odd is usually
one framework's behaviour, and it stays until the oldest supported version no longer needs it.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_recall.py`

- `at = items.index(said)`: By place, not by time: LiveKit 1.5 stamps the instructions within a millisecond of the user's words, and inserting by time put memory ahead of the system prompt. The time given keeps the list in order for whatever sorts it later.
- `recalled = llm.ChatMessage(`: As the assistant, as LiveKit's own retrieval example does: on several providers a system message after the first reaches the model as user-written <instructions>.

### `integrations/livekit/tests/test_session.py`

- `switching = session._update_activity_atask  # pyright: ignore[reportPrivateUsage]`: The switch runs as a task; a turn sent before it ends would meet the closing agent.

### `integrations/n8n/credentials/AlexeinApi.credentials.ts`

- `test: ICredentialTestRequest = {`: GET /v2/me names no app user, so it checks the key before the node has one. The Base URL is the host: a trailing `/` or `/v2` is dropped, as the node drops it.

### `python/src/alexein/agno.py`

- `def describe(`: Agno reads a tool's description, and its argument's, from the docstring.

### `python/src/alexein/crewai.py`

- `log.warning(message)`: CrewAI swallows the error below
- `expected = content.find("\nExpected result:")`: CrewAI writes "...\nExpected result: ...\nResult: <the answer>"; the answer is what follows the first "Result:" after that line, whatever the answer says.

### `python/src/alexein/llama_index.py`

- `_made: weakref.WeakKeyDictionary[`: The clients made on first use, one per event loop: an async client belongs to the loop it first ran on, and LlamaIndex's sync methods may run each call on a loop of its own.

### `python/src/alexein/pydantic_ai.py`

- `_made: weakref.WeakKeyDictionary[`: The clients made on first use, one per event loop: an async client belongs to the loop it first ran on, and `run_sync` from another thread runs on another loop.
- `return None`: takes a client, so not built from an agent spec

### `python/src/alexein/strands.py`

- `def made(func: Callable[..., str], said: str, arg: str, about: str) -> AgentTool:`: Strands reads a tool's description, and its argument's, from the docstring.

### `python/tests/test_google_adk.py`

- `assert "Dana lives in Lisbon." in told(model.calls[0]) + sent(model.calls[0])`: In the conversation since ADK 2.6 or so, in the instructions before.

### `python/tests/test_langgraph.py`

- `state = {"messages": [HumanMessage("Hi", id=None), AIMessage("Hello.", id=None)]}`: Without an id (langchain-core 1.9 gives each message one unless told not to).

### `typescript/src/mastra/index.ts`

- `const RESOURCE_KEY = "mastra__resourceId";`: `MASTRA_RESOURCE_ID_KEY` and `MASTRA_THREAD_ID_KEY`, which your auth middleware sets in the request context: they win over the call's options, as they do for Mastra.

### `typescript/src/wrap/index.ts`

- `this.#answer().catch(() => {});`: Sent at once, as the library's own call is, awaited or not; a failure is the awaiter's.
- `if (prop === "_client") return client();`: The libraries' stream helpers call `create` on this resource, or on its `_client`: both answer the wrapped ones, so a helper's stream has memory too.

### `typescript/test/integrations/mastra.ts`

- `export async function rejection(run: Promise<unknown>): Promise<any> {`: What a run threw from memory: Mastra wraps a processor's error in errors of its own and copies it, as a plain object with its `name` and fields, to the end of their `cause` chain. Mastra logs it too, which is kept out of the test output.
