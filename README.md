# Alexein SDK

[Alexein](https://alexein.ai) is the self-evolving memory layer for your AI assistants and the agents you build.
This repository gives each of your app's users a memory: the Python, TypeScript and Go clients, and memory for
LangGraph, LangChain, the OpenAI Agents SDK, the Vercel AI SDK, CrewAI, Mastra, Google ADK, Pydantic AI, LlamaIndex,
Agno, Strands Agents, Microsoft Agent Framework, LiveKit and n8n.

```bash
pip install alexein          # Python 3.11+
npm install @alexein/sdk     # Node 20+, Bun, Deno, edge runtimes
go get github.com/Alexein-AI/sdk/go   # Go 1.22+
```

Three calls: add what a user said, search it, and read what is true about them now. Search answers at once;
the profile fills in once what was added is processed, usually within minutes.

```python
from alexein import Memory

dana = Memory().user("dana")  # reads ALEXEIN_API_KEY; "dana" is your own id for the user
dana.add("I moved to Lisbon for the job at Acme.", wait=True)
print(dana.search("Where does Dana live?").context())
print(dana.profile().text)  # for your system prompt: fills in once the message is processed
```

```ts
import { Memory } from "@alexein/sdk";

const dana = new Memory().user("dana");
await dana.add("I moved to Lisbon for the job at Acme.", { wait: true });
console.log((await dana.search("Where does Dana live?")).context());
console.log((await dana.profile()).text); // for your system prompt: fills in once processed
```

Every item field is optional but its text. An `id` makes a retry safe, and `author` says whose words they are:

```python
from alexein import Memory

memory = Memory()                      # reads ALEXEIN_API_KEY
dana = memory.user("dana")             # your own id for one of your app users
dana.add(
    "I moved to Lisbon for the job at Acme.",
    id="move",                              # sent again, it edits this item, never copies it
    role="user",
    author={"name": "Dana", "self": True},  # Dana's own words, and her name
    wait=True,                              # searchable once it returns
)
print(dana.search("Where does Dana live?").context())
```

```ts
import { Memory } from "@alexein/sdk";

const dana = new Memory().user("dana");
await dana.add("I moved to Lisbon for the job at Acme.", {
  id: "move", // sent again, it edits this item, never copies it
  role: "user",
  author: { name: "Dana", self: true }, // Dana's own words, and her name
  wait: true, // searchable once it returns
});
console.log((await dana.search("Where does Dana live?")).context());
```

Make a key in the Console, under **API keys**. Docs: [docs.alexein.ai](https://docs.alexein.ai).

## Memory for agent frameworks

```python
from alexein.langgraph import AlexeinMemory, MemoryState, MemoryContext   # pip install "alexein[langgraph]"

memory = AlexeinMemory()
builder = StateGraph(MemoryState, context_schema=MemoryContext)
builder.add_node("recall", memory.recall)      # what memory holds for the latest message
builder.add_node("agent", agent)               # memory.prompt(state) goes in its system prompt
builder.add_node("remember", memory.remember)  # the turn, saved
```

Or let the CLI wire it into a project you have: `uvx alexein-cli init langgraph`, `npx @alexein/cli init langgraph`.

## Automatic memory

Wrap the model client you already use: memory is read before each call and each exchange saved, with no tool
for the model to decide to call.

```python
from alexein.wrap import wrap_anthropic, wrap_openai

claude = wrap_anthropic(Anthropic(), memory, user_id="dana")   # or wrap_openai(OpenAI(), ...)
```

```ts
import { wrapAnthropic, wrapOpenAI } from "@alexein/sdk/wrap";
import { alexeinMiddleware } from "@alexein/sdk/ai-sdk"; // wrapLanguageModel({ model, middleware })
```

## Packages

| Folder | Package | What it is |
| --- | --- | --- |
| [`python`](python) | [`alexein`](https://pypi.org/project/alexein/) | The Python client, sync and async; `alexein.langgraph`, `alexein.langchain`, `alexein.openai_agents`, `alexein.crewai`, `alexein.google_adk`, `alexein.pydantic_ai`, `alexein.llama_index`, `alexein.agno`, `alexein.strands`, `alexein.agent_framework`, `alexein.wrap` |
| [`typescript`](typescript) | [`@alexein/sdk`](https://www.npmjs.com/package/@alexein/sdk) | The TypeScript client; `@alexein/sdk/langgraph`, `@alexein/sdk/langchain`, `@alexein/sdk/openai-agents`, `@alexein/sdk/mastra`, `@alexein/sdk/wrap`, `@alexein/sdk/ai-sdk` |
| [`go`](go) | `github.com/Alexein-AI/sdk/go` | The Go client, standard library only |
| [`integrations/cli-python`](integrations/cli-python) | `alexein-cli` | `uvx alexein-cli init langgraph \| langchain \| crewai \| openai-agents \| google-adk \| pydantic-ai \| llama-index \| agno \| strands \| agent-framework`, `create`, `doctor`, `import mem0 \| supermemory` |
| [`integrations/cli-js`](integrations/cli-js) | `@alexein/cli` | `npx @alexein/cli init langgraph \| langchain \| openai-agents \| mastra \| ai-sdk`, `create`, `doctor`, `import mem0 \| supermemory` |
| [`integrations/livekit`](integrations/livekit) | `alexein-livekit` | Memory for LiveKit voice agents: recalled before each reply, every turn saved |
| [`integrations/n8n`](integrations/n8n) | `@alexein/n8n-nodes-alexein` | An n8n community node, usable as an AI agent's tool |

## In this repository

- [`docs/DESIGN.md`](docs/DESIGN.md) - the one surface both clients and every integration implement.
- [`contract/openapi.json`](contract/openapi.json) - the API's public contract (`/v2/openapi.json`), which every
  client's contract tests read. `scripts/refresh-openapi.sh [base-url]` pins it again from a running API.
- Each package has its own README, CHANGELOG, tests and CI workflow (`.github/workflows/<package>-*.yml`), and
  releases on its own tag: `python-v*`, `typescript-v*`, `cli-python-v*`, `cli-js-v*`, `livekit-v*`, `n8n-v*`,
  and `go/v*` for Go, whose module proxy reads the tag itself: no workflow publishes it.

This repository joins what were `twin-memory-python`, `twin-memory-js` and `twin-memory-integrations`, with
their history.

MIT licensed.
