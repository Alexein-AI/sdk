# 21. An option that was renamed is still taken under its old name

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The option `fast` became `check`, with the opposite meaning, on 2026-12-26. Applications in use have the old name in
their code, and n8n workflows have it in their saved values. If the old name were dropped, those calls would fail or
would quietly stop asking for the check.

## Decision

Every place that took `fast` still takes it, and `fast=False` still asks for the check. Only `check` is sent to the
API. In the n8n node the old field stays in the description but is hidden, because n8n keeps only values that a node
describes. Tests hold the old name in each integration.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_memory.py`

- `recall_fast: bool | None = None,`: the old names, the other way round: still taken

### `integrations/n8n/nodes/Alexein/fields.ts`

- `{`: The old name, before Check Each Memory: never shown, here only so n8n keeps the value a workflow saved with it (Fast off asked for the check), which `request` still reads.

### `integrations/n8n/nodes/Alexein/requests.ts`

- `check: get('check', false) === true || get('fast', true) === false || undefined,`: A workflow saved before the rename, with Fast off, still asks for the check. Sent only when on: the API's search is free and not checked by default.

### `integrations/n8n/test/node.test.mjs`

- `const properties = new node.Alexein().description.properties;`: n8n keeps only the parameters a node describes: `fast` stays, hidden, so a saved value is read.

### `integrations/n8n/test/requests.test.mjs`

- `['search', { query: 'Where?', fast: false }, 'search', { query: 'Where?', check: true }],`: A workflow saved before Fast was renamed Check Each Memory: Fast off still asks for the check.

### `python/src/alexein/_async_user.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/_user.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/agent_framework.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/agno.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/crewai.py`

- `if "fast" in fields:`: `fast`, the old name for `check` the other way round, is still taken.

### `python/src/alexein/google_adk.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/langchain.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/langgraph.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/llama_index.py`

- `if "fast" in fields:`: `fast`, the old name for `check` the other way round, is still taken.

### `python/src/alexein/openai_agents.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/pydantic_ai.py`

- `fast: InitVar[bool | None] = None`: the old name for `check`, the other way round: still taken

### `python/src/alexein/strands.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken

### `python/src/alexein/wrap.py`

- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken
- `fast: bool | None = None,`: the old name for `check`, the other way round: still taken
- `check = given["check"] or given["fast"] is False`: `fast=False`, the old way to ask for the check, still asks for it.

### `python/tests/test_agent_framework.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_agno.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_crewai.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_google_adk.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_llama_index.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_openai_agents.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_pydantic_ai.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_requests.py`

- `(lambda u: u.search("q", fast=False), "search", {"query": "q", "check": True}),`: `fast`, the old name for `check` the other way round: still taken, never sent.

### `python/tests/test_strands.py`

- `@pytest.mark.parametrize(`: `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.

### `python/tests/test_wrap.py`

- `@pytest.mark.parametrize("checked", [{"check": True}, {"fast": False}])`: `fast=False`, the old way to ask for the check, still asks for it.

### `typescript/src/calls.ts`

- `check: o.check ?? (o.fast === undefined ? undefined : !o.fast),`: Only `check` is sent: the old `fast` is turned into it.

### `typescript/src/integrations/shared.ts`

- `export function checkOf(settings: { check?: boolean; fast?: boolean }): boolean {`: `check` as given, or as the old `fast: false` asked for it; `check` wins where both are.
