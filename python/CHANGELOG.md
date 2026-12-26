# Changelog

## 0.3.13 - 2026-12-26

- `fast` is renamed `check`, and turned the right way round: `check=True` asks for the check, each memory checked
  against the question and `answerable` said, at one paid model call; unset, a search is free and not checked.
  The same in every integration (`check=False` by default, sent only when true) and in `wrap_anthropic` and
  `wrap_openai`. `fast` is the old name, still accepted: `fast=False` is `check=True`. Only `check` is sent.

## 0.3.12 - 2026-12-26

- A search is free by default, as the API's is now. `search()` sends `fast` only when you set it, so unset it
  takes the API's default, as the TypeScript and Go clients do; every integration defaults to `fast=True`, as
  `wrap_*` already did. `fast=False` asks for the check, each memory checked against the question and
  `answerable` said, at one paid model call. Before, `fast=False` was never sent, so neither `search()` nor
  `wrap_*` could ask for it.

## 0.3.11 - 2026-12-23

- Removed: `user.lessons()` is gone, and the types it answered with. The API no longer offers lessons for an app user: it answers an
  earlier version of this client with an empty list.
- `how_they_work()` is how the person writes: the API no longer counts routines, so `procedures` is always empty and no card
  is a `routine`.

## 0.3.10 - 2026-12-15

- The package's description on PyPI, in Alexein's new words. No code changes.

## 0.3.9 - 2026-12-09

The first release on PyPI since 0.3.7: it carries 0.3.8 below, which was not published on its own.

- `alexein.agent_framework`: memory for Microsoft Agent Framework (`pip install "alexein[agent-framework]"`,
  `agent-framework-core` 1.15 or newer). `AlexeinContextProvider(user_id="dana")` goes in an agent's
  `context_providers`: before each run what memory holds for the user's message is added to the run's
  instructions, and after it the message and the final answer are saved in the session. `memory.tools()` gives
  the model `memory_search` and `memory_open`, and `memory_add` with `write=True`. Without a `user_id`, each run
  reads `session.state["user_id"]`, so one agent serves every user.
- `alexein.google_adk` (`pip install "alexein[google-adk]"`, `google-adk` 1.26 or newer): `AlexeinMemoryService`, ADK's
  own memory service, kept in Alexein. Given to a `Runner` as `memory_service`, ADK's `load_memory` and
  `preload_memory` tools and a callback's `search_memory`, `add_session_to_memory`, `add_memory` and
  `delete_memory` reach the app user the session runs for. `recall` as a `before_model_callback` searches once a
  turn and adds what it finds to the instructions, `remember` as an `after_agent_callback` saves what is new in
  the session, and `tools(write=False)` gives `memory_search`, `memory_open` and `memory_add`.
- `alexein.langchain` (`pip install "alexein[langchain]"`): `AlexeinMiddleware` for LangChain 1's
  `create_agent`. Once a run it adds what memory holds for the user's latest message to the system prompt of each
  model call, quoted and never in the messages; after the run it saves the user's message and the final answer;
  and it gives the model `memory_search`, `memory_open` and, with `write=True`, `memory_add`. The user comes from
  the run's `context`. Needs `langchain` 1.2.11 or later.
- `alexein.agno` (`pip install "alexein[agno]"`, Agno 3): memory for Agno agents. `memory.recall` as a
  pre-hook and `memory.instructions(...)` put what memory holds about the user's message into the run's system
  message; `memory.remember` as a post-hook saves the user's message and the answer; `memory.tools()` is a
  toolkit with `memory_search`, `memory_open` and, with `write=True`, `memory_add`. The app user is the run's
  `user_id` or `AlexeinMemory(user_id=...)`, never the model's. `arecall` and `aremember` for `arun`.
- `alexein.strands` (`pip install "alexein[strands]"`, strands-agents 1.62 or newer): memory for Strands
  Agents. `Agent(hooks=[AlexeinHooks(user_id=...)], tools=memory.tools())`: before each invocation, what memory
  holds about the user's message goes into the system prompt of its model calls, never into the conversation;
  after it, the user's message and the answer are saved. The app user is set by code: the hooks, the
  invocation's state or the agent's.
- `alexein.pydantic_ai` (`pip install "alexein[pydantic-ai]"`, Pydantic AI 2.77 or newer): memory for a Pydantic AI
  agent as one capability, `Agent(model, capabilities=[AlexeinMemory()])`. Before a run, what memory holds for the
  prompt goes to the model just before it, as data; after it, the prompt and the final answer are saved; the model
  gets `memory_search`, `memory_open` and, with `write=True`, `memory_add`. The user comes from the run's `deps`.
- `alexein.llama_index` (`pip install "alexein[llama-index]"`, `llama-index-core` 0.14.12 or newer):
  `AlexeinMemoryBlock(user_id=...)`, a memory block for LlamaIndex's `Memory`, so any agent or chat engine
  recalls what memory holds for the latest user message and saves the conversation's messages; `block.tools()`
  gives an agent `memory_search`, `memory_open` and, with `write=True`, `memory_add` for that user.

## 0.3.8 - 2026-12-07

- Python 3.11 or newer. Python 3.10 reached its end of life in October 2026, and the fixed releases of
  libraries the integrations bring in (pillow through CrewAI, filelock) no longer install on it. On
  3.10, pip keeps installing 0.3.7, which works as before.

## 0.3.7 - 2026-12-02

- `User.profile(max_tokens=None)` (and `AsyncUser`): what is true about the user now, as `text` to put in a
  system prompt within `max_tokens` tokens (400 by default), and the known lines it holds. Free: never counted
  as a search. Empty until what was added is processed, usually minutes.
- On a search, a known line has its `section` and `ref`, and a fact the `date` it was said, as on `facts()`.
  `Known` gains `section` and `ref`: code that compares known lines whole, or builds them in tests, sees the
  new fields.

## 0.3.6 - 2026-11-30

- `export()` and `iter_export()` read the page under `entries`, as the API answers it from 2026-11-30, and still under `records`,
  as it answered before: both keep working through the change. The page's property stays `records`.

## 0.3.5 - 2026-11-26

- `alexein.wrap`: `wrap_anthropic(client, memory, user_id=...)` and `wrap_openai(...)`: automatic memory. Before each call, what memory holds about the user's latest message
  goes into the system prompt as quoted data, within a time budget and a token cap; after it, the message and
  the reply are saved in the background, a stream's when it ends. Memory being slow or down never stops a call.
  Options: `session`, `author`, `recall`, `save`, `budget`, `max_tokens`, `fast`, `redact`, `before_save`.
- Nothing is looked up for a message that is only a go-ahead, a thank-you or a greeting; a question always
  is. What the search ranks first is added, at most four memories, each once per conversation, without what
  memory lists after the excerpts. Keys, tokens and passwords never go into a
  search, and `redact` covers the search too. An `author` with `self` is saved as given. No character in a
  memory can close or fake the `<memory>` block.

## 0.3.4 - 2026-11-24

- `memory.user(id)` takes what the API takes since 2026-11-23: the id your app already has (a UUID, an email,
  `auth0|...`), up to 128 characters with no control character, no space at either end, ASCII only. Before:
  1 to 35 letters, digits, `.`, `_` and `-`.

## 0.3.3 - 2026-11-20

The same version as `@alexein/sdk`, which has the same changes.

- `add(text, id="diet")`: `id` is a keyword, as Add's other fields are, and names the one item added, so
  sending it again edits it. With several items it is a `ValueError`: give each its own `id`.
- `SearchResult.search_id`, and `user.feedback(result_or_search_id, "wrong" | "missing" | "ok", note=...)`
  to say how a search went.
- The API's other routes: `user.subject(name, limit=)`, `user.related(ref)`,
  `user.how_they_work(who=, surface=)`, `user.lessons(task)` and `user.refresh()`, answering `Subject`,
  `Related`, `Ways`, `Lessons` and `Refreshed`.
- `context()` keeps each memory on one line: an excerpt's text is its header, a blank line, then what was
  said, so its line breaks are made spaces. The memory itself keeps them.
- `AppUser` has `raw`, as every result does.

## 0.3.1 - 2026-11-17

- `QuotaExceededError`: a 402, when the organisation has used this month's events (on an add) or retrievals
  (on a search; every other read is free). Never
  retried, and not an outage, so a `fail_open` client raises it too. Carries `limit`, `used`, `included`,
  `resets_at` and `upgrade`. A 403 is also an organisation that is closed.
- An excerpt with no `roles` from `grep` or `latest` is `["other"]`: the API sends `roles` only when the
  person or an assistant spoke.

## 0.3.0 - 2026-11-04

The client is `alexein` now (`pip install alexein`, `import alexein`), at the API's own version, and speaks
its `/v2` API.

- Renamed from `twinmemory`. The key is read from `ALEXEIN_API_KEY` and the host from `ALEXEIN_API_URL`; every
  error is an `AlexeinError`; the logger is `alexein`; the `User-Agent` is `alexein-python/0.3.0`.
- The `/v2` API: an app user is named by `X-Alexein-User`, and every memory has a ref. Search answers
  `memories` in order (`Known`, `Fact`, `Excerpt`), `notes` and `answerable`; `open(ref)` reads one whole,
  where `read`, `ls` and `lineage` were; `summary()` replaces `overview()`; `forget` takes `refs`;
  `correct` takes a ref; `status` answers queued, stored, processed or unknown.
- New: `facts`, `items`, `item`, `open_items`, `sources`, `export`, `delete`, and `memory.users()`, with
  `iter_facts`, `iter_items`, `iter_export` and `iter_users` to follow every page; `add(redact=True)`.
- A 422 names each field it refused in `AlexeinError.errors`; every 5xx is a `ServiceUnavailableError`.
- A base URL given with a trailing `/` or `/v2` names the same host.
- Integrations, as extras: `alexein.langgraph` (`alexein[langgraph]`), `alexein.openai_agents`
  (`alexein[openai-agents]`) and `alexein.crewai` (`alexein[crewai]`), each offering a model `memory_search`,
  `memory_open` and `memory_add`. `import alexein` imports none of them.
- Every call sends an `X-Request-Id` of its own (`req_...`), kept across its retries, and every error
  carries it as `request_id` - even a 500 a proxy answered, or no answer at all - so it can be found in
  the console's request logs.

## 0.2.0 - unreleased

- `Memory(fail_open=True)`: an outage - memory unreachable, timing out, or answering 429 or 5xx after
  retries - answers `search` empty and skips `add`, with `failed=True` and a warning logged, instead of
  raising. A wrong key or request still raises.
- `outage` on every error: whether it means memory is unavailable.
- `Memory(integration=...)`: a word added to the `User-Agent`, counted in the request log.
- The default base URL is `https://api.alexein.ai`.

## 0.1.0 - unreleased

First release: `Memory` and `AsyncMemory`, typed results, one error class per failure, retries on 429 and 503
honouring `Retry-After`, and an `Idempotency-Key` on every add.
