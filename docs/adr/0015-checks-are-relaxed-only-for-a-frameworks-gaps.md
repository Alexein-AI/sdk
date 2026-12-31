# 15. A lint or type rule is turned off only where a framework's own types are missing

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The packages are checked in strict mode. Several frameworks cannot be installed together, so in most environments some
of them are absent and their types are unknown. Others leave their generics without parameters or their events without
types, and strict mode reports each use.

## Decision

The rules about unknown types are turned off at the top of the module for that framework, or in the settings of the
package that needs it, and the other strict rules stay on. The payloads of the wrapped libraries are read field by
field, because their types can change with each release. Warnings that come from a framework are filtered by name.

## Where it applies

### `integrations/livekit/pyproject.toml`

- `"e2e/scenarios.py" = ["RUF001"]`: Words in Urdu, Russian and Chinese, which look like Latin letters to RUF001, are what these test.
- `reportUnknownMemberType = false`: livekit-agents leaves its generics unparameterised (AgentSession, LLM, FunctionTool) and its event emitter untyped, so strict mode reports their Unknowns at every use; the rest of strict stays on.

### `python/pyproject.toml`

- `filterwarnings = [`: The frameworks' own deprecations, and CrewAI's note that a test's bound callbacks are not checkpointed, are theirs, not this package's.

### `python/src/alexein/agent_framework.py`

- `"""Long-term memory for Microsoft Agent Framework: 'pip install "alexein[agent-framework]"`: Microsoft Agent Framework is not in the default test environment (pyproject.toml): where it is not installed, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/agno.py`

- `"""Long-term memory for Agno agents: 'pip install "alexein[agno]"' (Agno 3).`: Agno is installed only with its group (pyproject.toml): where it is not, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/crewai.py`

- `"""Long-term memory for a CrewAI crew: 'pip install "alexein[crewai]"'.`: CrewAI and the OpenAI Agents SDK are never installed together (pyproject.toml): where CrewAI is not, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/google_adk.py`

- `"""Long-term memory for Google's Agent Development Kit: 'pip install "alexein[google-adk]"`: Google ADK is tested in an environment of its own (pyproject.toml): where it is not installed, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/llama_index.py`

- `"""Long-term memory for LlamaIndex: 'pip install "alexein[llama-index]"'. Needs`: LlamaIndex is not installed in every test environment (pyproject.toml): where it is not, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/openai_agents.py`

- `"""Long-term memory for the OpenAI Agents SDK: 'pip install "alexein[openai-agents]"'.`: The OpenAI Agents SDK and CrewAI are never installed together (pyproject.toml): where the SDK is not, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/pydantic_ai.py`

- `"""Long-term memory for Pydantic AI: 'pip install "alexein[pydantic-ai]"'. Needs Pydantic `: Pydantic AI and CrewAI are never installed together (pyproject.toml): where Pydantic AI is not, its types are unknown, and these checks would fail on that alone.

### `python/src/alexein/strands.py`

- `"""Long-term memory for Strands Agents: 'pip install "alexein[strands]"' (strands-agents`: Strands Agents is installed only with its group (pyproject.toml): where it is not, its types are unknown, and these checks would fail on that alone.

### `typescript/src/wrap/index.ts`

- `type Loose = any;`: What the libraries send and answer, read field by field: their types are theirs to change.

### `typescript/test/integrations/agents.ts`

- `const id = responseId ?? "";`: The protocol's output type is narrower than the runner's; the items are the same.
