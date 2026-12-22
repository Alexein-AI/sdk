# Changelog

## Unreleased

- Suggest how the person wants a job done as you save their words: `{ text, role: "user", author: { self: true }, procedure: { when, steps } }`.
  It waits in the person's rules, with who suggested it and what they said, until they say yes. The add answers
  `rule` and `review` on the item: the id it waits under and, only in a person's own memory, a link that opens it in the
  Alexein app for them to answer. A `Rule` has `when`,
  `steps`, `by` and `said`, and opening a procedure's ref answers an `OpenedProcedure`.
- `user.rules()`: what the person taught their assistants, those they said yes to and those waiting for their answer.
  `user.answerRule(rule, keep)` keeps their yes or no. An assistant is given a rule only after a yes.
  `answerRule(rule, true, { procedure: { when, steps } })` keeps it in the words the person put right, under the id the answer gives.
  A yes ends an earlier one for the same job: a waiting rule names it in `replaces`, so the person can see it first, and the
  answer in `replaced`. On a person's own memory, a key cannot say yes to words it sent itself: they answer in the Alexein app.
- `howTheyWork()` is how the person writes: the API no longer counts routines, so `procedures` is always empty and no card
  is a `routine`. The lessons for a task are those the person said yes to.
- `user.procedures(job)`: the steps the person wants for a kind of job, by its name: the five closest of the procedures they said yes
  to, nearest first. `profile`, `summary` and `search` no longer return procedures.

## 0.3.9 - 2026-12-15

- The package's description on npm, in Alexein's new words. No code changes.

## 0.3.8 - 2026-12-09

- `@alexein/sdk/mastra`: `AlexeinMemory`, memory for Mastra agents. Put it in an agent's `inputProcessors` and
  `outputProcessors`: before the model, what memory holds for the user's latest message is added as a system
  message of its own, never saved to the thread; after the turn, the user's message and the final answer are
  saved under the agent's name, in the thread's session. `memory.tools()` gives `memory_search` and
  `memory_open` (`{ write: true }` adds `memory_add`) as Mastra tools. Whose memory is read is the run's
  resource: `MASTRA_RESOURCE_ID_KEY` in the request context, else the call's `memory.resource`. Fails open unless
  `strict`. Needs `@mastra/core` 1.11 or later, an optional peer dependency.
- `@alexein/sdk/ai-sdk`: `alexeinTools(memory, { userId })`, the same three tools as AI SDK `tool()`s for
  `generateText`, `streamText` or a `ToolLoopAgent`, for the `userId` your code passes (`memory_add` with
  `write: true`). `ai` 7 is now an optional peer dependency of this entry point, which imports `tool` from it.
- `@alexein/sdk/langchain`: `alexeinMiddleware()` for LangChain.js 1's `createAgent`. Once a run it adds what
  memory holds for the user's latest message to the system prompt of each model call, quoted and never in the
  messages; after the run it saves the user's message and the final answer; and it gives the model
  `memory_search`, `memory_open` and, with `write: true`, `memory_add`. The user comes from the run's
  `context.user_id`. `langchain` (1.2.28 or later) is a new optional peer dependency.

## 0.3.7 - 2026-12-02

- `user.profile({ maxTokens })`: what is true about the user now, as `text` to put in a
  system prompt within `maxTokens` tokens (400 by default), and the known lines it holds. Free: never counted
  as a search. Empty until what was added is processed, usually minutes.
- On a search, a known line has its `section` and `ref`, and a fact the `date` it was said, as on `facts()`.
  `Known` gains `section` and `ref`: code that builds known lines, such as a test's mock, sets them (each may
  be `null`).

## 0.3.6 - 2026-11-30

- `export()` and `iterExport()` read the page under `entries`, as the API answers it from 2026-11-30, and still under `records`,
  as it answered before: both keep working through the change. The page's property stays `records`.

## 0.3.5 - 2026-11-26

- `@alexein/sdk/wrap`: `wrapAnthropic(client, memory, { userId })` and `wrapOpenAI(...)`; `@alexein/sdk/ai-sdk`: `alexeinMiddleware(memory, { userId })` for `wrapLanguageModel`: automatic memory. Before each call, what memory holds about the user's latest message
  goes into the system prompt as quoted data, within a time budget and a token cap; after it, the message and
  the reply are saved in the background, a stream's when it ends. Memory being slow or down never stops a call.
  Options: `session`, `author`, `recall`, `save`, `budget`, `maxTokens`, `fast`, `redact`, `beforeSave`.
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

The same version as `alexein` on PyPI, which has the same changes.

- `add(text, { id: "diet" })` is typed now, and names the one item added. With several items it is a
  `RangeError`: before, every item was sent with the same id, so they were edits of one another.
- `SearchResult.searchId`, and `user.feedback(resultOrSearchId, "wrong" | "missing" | "ok", { note })` to
  say how a search went.
- The API's other routes: `user.subject(name, { limit })`, `user.related(ref)`,
  `user.howTheyWork({ who, surface })`, `user.lessons(task)` and `user.refresh()`, answering `Subject`,
  `Related`, `Ways`, `Lessons` and `Refreshed`.
- `context()` keeps each memory on one line: an excerpt's text is its header, a blank line, then what was
  said, so its line breaks are made spaces. The memory itself keeps them.

## 0.3.2 - 2026-11-17

- `QuotaExceededError`: a 402, when the organisation has used this month's events (on an add) or retrievals
  (on a search; every other read is free). Never retried, and not an outage, so a `failOpen` client throws
  it too. Carries `limit`, `used`, `included`, `resetsAt` and `upgrade`. A 403 is also an organisation that is closed.
- A list line from `grep` or `latest` with no `type` is an excerpt, and one with no `roles` is `["other"]`:
  the API sends `roles` only when the person or an assistant spoke. Before, such a line was skipped, so
  both reads could come back empty.

## 0.3.1 - 2026-11-04

- Published through npm's trusted publishing from GitHub Actions, with no token: the provenance on npm is
  GitHub's alone. The client is the same as 0.3.0. A patch release is the package's own; any 0.3.x speaks
  the API's 0.3.

## 0.3.0 - 2026-11-04

Renamed from `twinmemory` to `@alexein/sdk`, rebuilt on the API's `/v2` surface, and numbered as
the API is (`0.3.0`), as the Python client is.

- **Renamed.** The package is `@alexein/sdk`; the base error is `AlexeinError`. The key is read from
  `ALEXEIN_API_KEY` and the host from `ALEXEIN_API_URL`; the User-Agent is `alexein-js/0.3.0`.
- **`/v2`.** Every request goes to `/v2` and names its app user with `X-Alexein-User`. A base URL
  given with a trailing `/` or `/v2` means the same host.
- **Refs, not paths.** Memories come back as known lines, facts and excerpts, told apart by
  `type`; facts and excerpts carry a `ref`, which `open`, `around`, `forget` and `correct` take.
  `read`, `ls`, `overview` and `lineage` are gone: `open` and `summary` replace them.
- **New methods:** `open`, `summary`, `facts`, `openItems`, `sources`, `items`, `item`, `export`,
  `delete`, `memory.users()`, and `iterFacts`, `iterItems`, `iterExport`, `iterUsers` as async
  iterables over every page.
- **Results** are camelCase and keep the API's JSON as `.raw`. `SearchResult.context()` writes the
  notes, a blank line, then each memory on a line, the same text as the Python client.
- **Errors:** every 5xx is a `ServiceUnavailableError`; any other 4xx an `InvalidRequestError`;
  each error has `detail` as a string, `errors` (a 422's fields), `requestId` and `outage`. An app
  user id is checked before any request (a `RangeError`).
- **Integrations**, as their own entry points over optional peer dependencies:
  `@alexein/sdk/langgraph` (LangGraph.js: `AlexeinMemory` with `recall`, `remember`, `prompt` and
  `tools`, `MemoryAnnotation`, `MemoryContext`) and `@alexein/sdk/openai-agents` (the OpenAI Agents
  SDK: `recall` as a `callModelInputFilter`, `remember`, `tools`). The main entry imports no
  framework.
- Still no runtime dependencies; ESM and CommonJS with types, Node 20 or newer, edge runtimes.
- Every call sends an `X-Request-Id` of its own (`req_...`), kept across its retries, and every error
  carries it as `requestId` - even a 500 a proxy answered, or no answer at all - so it can be found in
  the console's request logs.

## 0.1.0

First release, over the API's earlier routes, under the old package name.
