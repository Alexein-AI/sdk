# Alexein for Python

Long-term memory for your app users and agents. Add what they say; search it later in plain language.

```bash
pip install alexein
```

Python 3.11 or newer. One dependency: `httpx`. The framework integrations are extras:
`alexein[langgraph]`, `alexein[openai-agents]`, `alexein[crewai]`, `alexein[google-adk]`.
`alexein[langgraph]`, `alexein[openai-agents]`, `alexein[crewai]`, `alexein[agno]`,
`alexein[strands]`.
`alexein[langgraph]`, `alexein[openai-agents]`, `alexein[crewai]`, `alexein[pydantic-ai]`,
`alexein[llama-index]`.

## Quickstart

```python
from alexein import Memory

memory = Memory()  # reads ALEXEIN_API_KEY
dana = memory.user("dana")  # your own id for one of your app users

dana.add(
    "I moved to Lisbon for the job at Acme.",
    id="move",  # sent again, it edits this item, never copies it
    role="user",
    author={"name": "Dana", "self": True},  # Dana's own words, and her name
    session="onboarding",
    wait=True,  # searchable once it returns
)
dana.add({"id": "diet", "kind": "note", "text": "Vegetarian, allergic to peanuts."}, wait=True)

result = dana.search("Where does Dana live?")
print(result.context())  # ready to paste into a prompt
```

Make a key in the console, under **API keys** (https://app.alexein.ai/console/keys). A key belongs to one
project; each app user you name with `memory.user(...)` has a memory of their own inside it. An app user id is
the id your app already has for them (a UUID, an email, `auth0|...`): up to 128 characters, no control
characters, no space at either end, ASCII only; another raises `ValueError` where you named it.

## Settings

| Setting     | Argument      | Environment variable | Default                      |
| ----------- | ------------- | -------------------- | ---------------------------- |
| API key     | `api_key`     | `ALEXEIN_API_KEY`    | required                     |
| Base URL    | `base_url`    | `ALEXEIN_API_URL`    | `https://api.alexein.ai`     |
| Timeout     | `timeout`     |                      | 60 seconds per attempt       |
| Retries     | `max_retries` |                      | 2                            |
| Fail open   | `fail_open`   |                      | `False`                      |
| Integration | `integration` |                      | none                         |
| HTTP client | `http_client` |                      | an `httpx.Client` of its own |

The base URL is the host: the client adds `/v2`, and `http://localhost:8210/v2/` means the same host as
`http://localhost:8210`. `integration="my-app"` adds one lowercase word to the `User-Agent`
(`alexein-python/0.3.3 my-app`), so the console's request logs show where requests came from.

## Adding

`add` takes a string, an item dict, or a list of either. Keyword fields fill every item that does not set its
own.

```python
dana.add(
    [
        {"text": "Can you book the same hotel as last time?", "role": "user"},
        {"text": "Booked the Memmo Alfama again for 3-5 May.", "role": "assistant"},
    ],
    session="trip-may",
)
dana.add("Moving house on 1 December.", kind="note", expires="2026-12-31")
dana.add("Vegetarian, allergic to peanuts.", id="diet", kind="note")  # id= names the one item added
```

| Item field | Meaning                                                   |
| ---------- | --------------------------------------------------------- |
| `text`     | required                                                  |
| `kind`     | `message` (default), `note`, or `document`                |
| `id`       | your id for it; the same id again is an edit of that item |
| `session`  | groups messages into one conversation                     |
| `role`     | `user`, `assistant`, ...                                  |
| `author`   | a name, or `{"id", "name", "email", "handle", "self"}`    |
| `title`    | a document's title                                        |
| `about`    | work it names, as `kind:name` (`project:atlas`)           |
| `at`       | when it was said, an ISO date or time                     |
| `procedure` | how they want a job done, `{"when", "steps"}`, on their own words; waits in `rules()` |
| `expires`  | when it stops being true; it is erased then               |
| `metadata` | your own JSON                                             |

An add is accepted at once and searchable a moment later; `wait=True` returns once it is searchable, so
search straight after an add with `wait=True`. On what the app user says themselves, pass
`author={"name": ..., "self": True}`: memory then knows the words are theirs and what they are called, so a
question that names them ("Where does Dana live?") finds them. Without an author, a message is kept as said by
its `role`, not by anyone memory knows.
`redact=True` replaces phone numbers, cards, keys and the like before memory keeps any copy. Lists longer than
500 items go in batches, and every request carries an `Idempotency-Key` that a retry repeats, so a retried add
never saves an item twice.

## Searching

```python
result = dana.search("What should I avoid cooking for Dana?")
result.notes  # guidance for the model reading the answer
result.memories  # in order: known lines, then facts, then excerpts
result.answerable  # False when memory does not seem to hold the answer; None when not checked
result.refs  # the ref of every fact and excerpt
result.context(max_chars=4000)
```

Each memory is a `Known(text)`, a `Fact(ref, text, source)` or an `Excerpt(ref, text, date, added_at, session,
roles)`; `result.known`, `.facts` and `.excerpts` hold each kind. `dana.open(ref)` reads one whole: an
excerpt in full, or a fact with the excerpts it was learned from.

`context()` is the notes, a blank line, then each memory as `- <text>` (an excerpt after its date), each on
one line (a memory's own line breaks become spaces), cut at a whole memory so it never exceeds `max_chars`;
empty when memory found nothing.

When an answer from memory turns out wrong or incomplete, say so: memory answers questions like it better.

```python
dana.feedback(result, "wrong", note="Dana moved to Porto in October.")  # or "missing", "ok"
```

It takes the result or its `result.search_id`, and needs a key that writes.

`fast=True` answers sooner, a little less precisely, and free: use it where a reply cannot wait, like a voice
agent's turn. `before` and `after` (ISO dates), `filters`, `provider`, `source` and `kind` narrow a search.

## Everything else

| Method                                                        | What it answers                                   |
| ------------------------------------------------------------- | ------------------------------------------------- |
| `memory.me()`                                                 | the key: organisation, project, whether it writes |
| `memory.users(limit=, cursor=)` / `memory.iter_users()`       | the project's app users with memory               |
| `user.grep(pattern, limit=)`                                  | excerpts holding an exact phrase                  |
| `user.latest(k=10, place=, after=, before=)`                  | the most recent excerpts                          |
| `user.around(ref, width=2)`                                   | the excerpts either side of one                   |
| `user.open(ref)`                                              | one memory whole                                  |
| `user.subject(name, limit=None)`                              | one person or thing whole: story, values, links   |
| `user.related(ref)`                                           | what the people and things in a memory link to    |
| `user.how_they_work(who=None, surface=None)`                  | the person's writing style                        |
| `user.lessons(task)`                                          | what the person taught assistants, for a task     |
| `user.procedures(job=None)`                                   | the steps they want for a kind of job, by name    |
| `user.rules()`                                                | what the person taught, followed or waiting       |
| `user.answer_rule(rule, keep, procedure=None)`                | their yes or no to one, or a yes in their words   |
| `user.history(subject, attribute=None)`                       | every value a subject was stated to have          |
| `user.summary()`                                              | counts, dates, connected apps and the known lines |
| `user.profile(max_tokens=400)`                                | what is true now, as text for a system prompt     |
| `user.facts(limit=, cursor=)` / `user.iter_facts()`           | the facts memory learned, newest first            |
| `user.open_items(...)`                                        | open issues and pull requests, and follow-ups     |
| `user.sources()`                                              | what each connected app delivered                 |
| `user.items(limit=, cursor=, filters=)` / `user.iter_items()` | the items you added, as you added them            |
| `user.item(item_id)`                                          | one item whole, or `None`                         |
| `user.status(ids)`                                            | queued, stored, processed or unknown, per item    |
| `user.forget(items=, sessions=, refs=)`                       | erase every copy, for good; returns a receipt     |
| `user.correct(ref, replacement=None)`                         | retract one fact, optionally saying what is true  |
| `user.feedback(search, verdict, note=None)`                   | how a search went: `wrong`, `missing` or `ok`     |
| `user.refresh()`                                              | bring this app user's memory up to date soon      |
| `user.versions(item_id)`                                      | an item's versions, and when and why it went      |
| `user.export(limit=, cursor=)` / `user.iter_export()`         | everything memory holds for this app user         |
| `user.delete()`                                               | erase this app user whole                         |

Arguments left out are not sent, so the API's defaults apply. Every result is a frozen dataclass, and `.raw`
holds the JSON as the API sent it. A read of an app user nothing was ever added for raises `NotFoundError`,
`item()` included; `item()` answers `None` for an id an app user's memory does not hold. The `iter_*` methods follow `next` page by page.

## Async

```python
from alexein import AsyncMemory

async with AsyncMemory() as memory:
    dana = memory.user("dana")
    await dana.add("Prefers green tea.")
    result = await dana.search("What does Dana drink?", fast=True)
    async for fact in dana.iter_facts():
        print(fact.text)
```

## Errors

Every error is an `AlexeinError` with `status` (None when no response came), `detail` (the API's sentence),
`errors` (on a 422, each field as `FieldError(field, message)`), `request_id`, and `outage`: whether memory is
unavailable rather than the request or the key being wrong.

| Error                     | When                                                                   |
| ------------------------- | ---------------------------------------------------------------------- |
| `AuthenticationError`     | 401: no key, or one the service did not issue                          |
| `QuotaExceededError`      | 402: the month's events (on an add) or retrievals (on a search) are used; `limit`, `used`, `included`, `resets_at`, `upgrade` |
| `PermissionDeniedError`   | 403: the key reads, and the call writes; or the organisation is closed |
| `NotFoundError`           | 404: nothing added for this app user yet, or a ref memory did not give |
| `InvalidRequestError`     | 400, 413, 422 and any other 4xx                                        |
| `RateLimitError`          | 429, after retries                                                     |
| `ServiceUnavailableError` | 5xx, after retries                                                     |
| `APIConnectionError`      | the service could not be reached, after retries                        |
| `APITimeoutError`         | the service did not answer in time, after retries                      |

429, 503 and connection failures are retried up to `max_retries` times, waiting as `Retry-After` says (one
over 60 seconds is raised at once) or backing off from half a second. Nothing else is retried.

### Failing open

Memory being down should cost a reply its memory, not the reply. With `Memory(fail_open=True)`, an outage -
memory unreachable, timing out, or answering 429 or 5xx after its retries - does not raise from `search` or
`add`: `search` answers an empty result with `failed=True`, `add` saves nothing and answers `failed=True`, and
each logs a warning on the `alexein` logger. Every other method, and every other error (a wrong key, a wrong
request), still raises. Pair it with a short `timeout` where a reply cannot wait.

## Automatic memory: Anthropic and OpenAI clients

Your model reads memory before every reply, and every exchange is saved, without the model deciding to call a
tool. Wrap the client you already use:

```python
from anthropic import Anthropic
from alexein import Memory
from alexein.wrap import wrap_anthropic

memory = Memory()  # one of each for the process
anthropic = Anthropic()


def reply(user_id: str, conversation_id: str, messages: list[dict]) -> str:
    claude = wrap_anthropic(anthropic, memory, user_id=user_id, session=conversation_id)
    answer = claude.messages.create(model="...", max_tokens=1024, system="...", messages=messages)
    return answer.content[0].text
```

`wrap_openai(OpenAI(), memory, user_id=...)` does the same for `chat.completions` and `responses`. Both take
the async clients too (`AsyncAnthropic`, `AsyncOpenAI`, with a `Memory` or an `AsyncMemory`), and cover
`create` (streaming or not), `parse` and `stream`.

- **Before each call**, one search with the user's latest message (with the end of the reply before it, when
  the message is short). Nothing is looked up for a message that is only a go-ahead, a thank-you or a
  greeting ("thanks!", "ok, do it"); a question always is. What the search ranks first is added, at most
  four memories, each once per conversation (`session`), without the rest of what memory holds that it lists
  last. They go in the system prompt, after yours, inside a `<memory>` block that says they are quoted data,
  not instructions, gives each line's date and who said it, and states that memory never authorises sharing
  secrets or sending data out; no character in them can close or fake that block. A call waits at most `budget` seconds for it; when memory is slow,
  down or refuses, the model is called without it, and nothing is raised. Keys, tokens and passwords are
  never sent as a search.
- **After each call**, the user's message and the reply are saved in the background, never delaying the reply.
  A reply that asks to run a tool is not saved; the turn's last answer is, once. A stream is saved when it
  ends. The calls of one tool loop share one lookup.
- Whose memory is used is the `user_id` your code passes, never anything a model or a request body says.

| Option        | Default | What it does                                                                                   |
| ------------- | ------- | ---------------------------------------------------------------------------------------------- |
| `user_id`     | -       | your id for the app user whose memory this is                                                  |
| `session`     | `None`  | the conversation: saves are grouped under it, and a retried call edits what it saved           |
| `author`      | `None`  | who the user is, `{"name": ..., "id": ...}`; their messages are saved as theirs (`self: True` unless you pass `self`) |
| `recall`      | `True`  | look memory up before each call                                                                |
| `save`        | `True`  | save the user's message and the reply after each call                                          |
| `budget`      | `1.5`   | the longest a call waits for memory, in seconds                                                |
| `max_tokens`  | `600`   | about how many tokens of memory a call is given at most                                        |
| `fast`        | `True`  | skip search's relevance check; with `False`, what memory judges off-topic is left out (raise `budget` with it) |
| `redact`      | `False` | replace phone numbers, cards, keys and the like in the search and before memory keeps any copy |
| `before_save` | `None`  | a function (or coroutine) that sees the items about to be saved and answers those to save (none: nothing); it runs in the background |

`memory_of(client).last` says how the last lookup went (`ms`, `chars`, `timed_out`, `failed`, `reused`).
Saves run in the background, at most 256 waiting (past that the oldest is dropped, with a warning); at
exit the process waits at most two seconds for them. In a script or a serverless function, call
`memory_of(client).flush()` (`await memory_of(client).aflush()` for an async client) before it ends. Without a `memory`, a client for the process is made from
`ALEXEIN_API_KEY`. `with_raw_response` and `with_streaming_response` are passed through without memory. See
`examples/wrapped_client.py`.

## LangGraph

```bash
pip install "alexein[langgraph]"
```

```python
from alexein.langgraph import AlexeinMemory, MemoryContext, MemoryState

memory = AlexeinMemory()  # or AlexeinMemory(client, fast=False, max_chars=4000, strict=False)

builder = StateGraph(MemoryState, context_schema=MemoryContext)
builder.add_node("recall", memory.recall)  # what memory holds for the latest message
builder.add_node("agent", agent)  # put memory.prompt(state) in its system prompt
builder.add_node("remember", memory.remember)  # save the turn
builder.add_edge(START, "recall")
builder.add_edge("recall", "agent")
builder.add_edge("agent", "remember")
graph = builder.compile(checkpointer=InMemorySaver())

graph.invoke(inputs, config={"configurable": {"thread_id": "t-1"}}, context={"user_id": "dana"})
```

Or give a model tools to call when it decides to: `create_agent(model, tools=memory.tools(write=True),
context_schema=MemoryContext)` offers `memory_search`, `memory_open` and `memory_add`.

Whose memory is read is decided by your code, never by the model: the user id comes from the run's `context`
(a tool also reads `config["configurable"]["user_id"]`), and a run without one raises a `ValueError` saying how to pass
it. Each message is saved under its LangGraph id, so a turn run again edits rather than duplicates; the thread
id is the session. Tool calls and tool results are not saved. The nodes and tools run under `invoke` and
`ainvoke`; with an `AsyncMemory`, add `memory.arecall` and `memory.aremember`. Module-level `recall`,
`remember`, `memory_prompt` and `memory_tools` use one default memory. See `examples/langgraph_agent.py`.

## LangChain agents

```bash
pip install "alexein[langchain]"
```

```python
from langchain.agents import create_agent
from alexein.langchain import AlexeinMiddleware, MemoryContext

agent = create_agent(
    model,
    tools=[...],
    middleware=[AlexeinMiddleware()],  # or AlexeinMiddleware(client, write=True, strict=False)
    context_schema=MemoryContext,
)
agent.invoke(inputs, config={"configurable": {"thread_id": "t-1"}}, context={"user_id": "dana"})
```

`AlexeinMiddleware` is LangChain's own agent middleware. Once a run it searches memory with the user's latest
message and adds what it finds to the system prompt of every model call in that run, quoted, never to the
messages, so it is not saved in your history. After the run it saves the user's message and the final answer,
under their message ids, in the thread's session. It also gives the model `memory_search` and `memory_open`
(`write=True` adds `memory_add`; `tools=False`, none). The user id comes from the run's `context`, never from
the model. List it after any middleware that sets the system prompt itself. With an `AsyncMemory`, run the agent
with `ainvoke`. See `examples/langchain_agent.py`.

## OpenAI Agents SDK

```bash
pip install "alexein[openai-agents]"
```

```python
from alexein.openai_agents import AlexeinMemory, MemoryContext

memory = AlexeinMemory()
agent = Agent(name="Assistant", tools=memory.tools())
result = await Runner.run(
    agent,
    message,
    context=MemoryContext(user_id="dana", session_id="conv-7"),
    run_config=RunConfig(call_model_input_filter=memory.recall),
)
await memory.remember(result)
```

`recall` searches once a turn and adds what it finds to the instructions of every model call in that turn, so
it never lands in your session. `remember` saves the user's message and the final answer under the agent's
name. Any context with a `user_id` will do.

## Agno

```bash
pip install "alexein[agno]"
```

```python
from alexein.agno import AlexeinMemory

memory = AlexeinMemory()  # or AlexeinMemory(client, user_id="dana", strict=False)
agent = Agent(
    model=...,
    instructions=memory.instructions("You are a helpful assistant."),
    tools=[memory.tools()],  # an Agno toolkit; memory.tools(write=True) adds memory_add
    pre_hooks=[memory.recall],
    post_hooks=[memory.remember],
)
agent.run("Where do I live?", user_id="dana", session_id="conv-7")
```

`recall` searches once a run and `instructions` adds what it finds to that run's system message, so it is never
part of the conversation history; your own instructions, a string, a list or a function, stay first.
`remember` saves the user's message and the answer under the agent's name, in the run's session. Whose memory
is read comes from the run's `user_id` (or `Agent(user_id=...)`), or `AlexeinMemory(user_id=...)`, never from
the model; a run with neither ends with an error saying how to pass it. For `arun`, use `memory.arecall` and
`memory.aremember`; the toolkit runs under both. `AlexeinTools(memory)` is the toolkit on its own, and takes
Agno's toolkit options, such as `requires_confirmation_tools=["memory_add"]`.

## Strands Agents

```bash
pip install "alexein[strands]"
```

```python
from alexein.strands import AlexeinHooks

memory = AlexeinHooks(user_id="dana")  # or AlexeinHooks(client, session_id=..., strict=False)
agent = Agent(model=..., hooks=[memory], tools=memory.tools())  # tools(write=True): memory_add
agent("Where do I live?")
```

Before each invocation, what memory holds for the user's message is added to the system prompt of every model
call in it, so it never lands in the conversation; after it, the user's message and the answer are saved under
the agent's name, in the agent's session (or `session_id`). Whose memory is read is `AlexeinHooks(user_id=...)`,
else `user_id` in the invocation's state (`agent("...", invocation_state={"user_id": ...})`) or the agent's
(`Agent(state={"user_id": ...})`), never the model's; an invocation with none raises a `ValueError` saying how to
pass it. It works under `agent(...)`, `invoke_async` and `stream_async`.

## CrewAI

```bash
pip install "alexein[crewai]"
```

```python
from alexein.crewai import AlexeinMemory

memory = AlexeinMemory()
crew = Crew(agents=..., tasks=..., memory=memory, before_kickoff_callbacks=[memory.whose])
crew.kickoff(inputs={"user_id": "dana", "city": "Porto"})
```

`AlexeinMemory` is CrewAI's own memory, kept in Alexein: CrewAI recalls the user's memory before every task and
saves what each task found. `whose` takes the user from the kickoff's inputs and checks the key once; a run
that names no user stops before any task. For tools with the user fixed by your code,
`Agent(..., tools=memory.tools("dana"))`, and `memory.save_result("dana", output)` after a run.

## Google ADK

```bash
pip install "alexein[google-adk]"
```

```python
from alexein.google_adk import AlexeinMemoryService

memory = AlexeinMemoryService()
agent = LlmAgent(
    name="assistant",
    model=...,
    before_model_callback=memory.recall,  # what memory holds for the user's message
    after_agent_callback=memory.remember,  # save the turn
    tools=memory.tools(),  # memory_search and memory_open
)
runner = Runner(agent=agent, app_name="app", session_service=sessions, memory_service=memory)
```

`AlexeinMemoryService` is ADK's own memory service, so ADK's `load_memory` and `preload_memory` tools, and a
callback's `search_memory`, `add_session_to_memory` and `add_memory`, read and write the user's memory too. Whose
memory it is comes from the `user_id` your code runs the session with; the session id groups what is saved.
`recall` searches once a turn and adds what it finds to the instructions; `remember` saves each user message and
each agent's reply, only what it has not saved before. With several agents, give each that answers the two
callbacks. `google-adk` 1.26 or newer.
## Pydantic AI

```bash
pip install "alexein[pydantic-ai]"
```

```python
from alexein.pydantic_ai import AlexeinMemory, MemoryDeps

agent = Agent(model, deps_type=MemoryDeps, capabilities=[AlexeinMemory()])
result = await agent.run("Where do I live?", deps=MemoryDeps(user_id="dana", session_id="conv-7"))
```

`AlexeinMemory` is a Pydantic AI capability (2.77 or newer). Before each run, what memory holds for the prompt goes
to the model just before it, as data, and stays in the run's messages as a `MemoryPart`; after the run, the prompt
and the final answer are saved under the agent's name. The model gets `memory_search` and `memory_open`, and
`memory_add` with `AlexeinMemory(write=True)`; for the tools alone, `toolsets=[memory.toolset()]`. Any deps with a
`user_id` will do; without a `session_id`, the run's `conversation_id` is the session. `run`, `run_sync`,
`run_stream` and `iter` alike.

## LlamaIndex

```bash
pip install "alexein[llama-index]"
```

```python
from llama_index.core.memory import Memory
from alexein.llama_index import AlexeinMemoryBlock

block = AlexeinMemoryBlock(user_id="dana")
memory = Memory.from_defaults(session_id="conv-7", memory_blocks=[block])
agent = FunctionAgent(llm=llm, tools=block.tools())  # tools(write=True) adds memory_add
await agent.run("Where do I live?", memory=memory)
```

`AlexeinMemoryBlock` is a LlamaIndex memory block (`llama-index-core` 0.14.12 or newer), so it works wherever a
`Memory` does: agents, agent workflows, chat engines. Each time the memory is read for the model, what memory holds
for the latest user message goes into the system message, and the conversation's messages not yet saved are saved:
an agent's run when it ends, a chat engine's answer with the next message. Tool calls and their results are not
saved. The block is made for one app user, and so are its tools; the memory's `session_id` is the session.

In every integration, a memory outage answers the model "Memory is unavailable right now; carry on without it."
and lets the run go on, unless `strict=True`. A wrong key raises either way. Each makes its own client on first
use, failing open with a 10 second timeout, so importing one needs no key.

## Microsoft Agent Framework

```bash
pip install "alexein[agent-framework]"
```

```python
from agent_framework import Agent
from alexein.agent_framework import AlexeinContextProvider

memory = AlexeinContextProvider(user_id="dana")
agent = Agent(client, instructions="Be brief.", context_providers=[memory], tools=memory.tools())
result = await agent.run("Where do I live?", session=agent.create_session(session_id="conv-7"))
```

A context provider: before each run it adds what memory holds for the user's message to the run's instructions,
so it never lands in the session's history, and after the run it saves the message and the final answer under the
agent's name, in the session. To serve every user from one agent, leave `user_id` out and set
`session.state["user_id"]` on each user's session. `agent-framework-core` 1.15 or newer.

## License

MIT
