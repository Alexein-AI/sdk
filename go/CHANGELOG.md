# Changelog

## 0.3.3 - 2026-12-26

- `SearchOptions.Fast` is renamed `Check`, and turned the right way round: `Check: alexein.Bool(true)` asks for the
  check, each memory checked against the question and `Answerable` said, at one paid model call; nil, a search is
  free and not checked. `Fast` is the old name, deprecated and still taken: `Fast: alexein.Bool(false)` is sent as
  `check: true`. Only `check` is sent.

## 0.3.2 - 2026-12-26

- A search is free by default, as the API's is now. `SearchOptions.Fast` is a `*bool`: `alexein.Bool(false)` asks
  for the check, each memory checked against the question and `Answerable` said, at one paid model call. Before,
  `fast: false` could not be sent. Nil leaves it to the API; `Fast: true` is now `Fast: alexein.Bool(true)`.

## 0.3.1 - 2026-12-23

- Removed: `Lessons` is gone, and the types it answered with. The API no longer offers lessons for an app user: it answers an
  earlier version of this client with an empty list.
- `HowTheyWork` is how the person writes: the API no longer counts routines, so `Procedures` is always empty and no card
  is a `routine`.

## 0.3.0 - 2026-12-09

The first release of the Go client, `github.com/Alexein-AI/sdk/go`: the same client as `alexein` on PyPI and
`@alexein/sdk` on npm, speaking API 0.3. Go 1.22 or newer, the standard library only.

- `alexein.New(opts...)` with `WithAPIKey`, `WithBaseURL`, `WithTimeout`, `WithMaxRetries`, `WithFailOpen`,
  `WithIntegration`, `WithLogger` and `WithHTTPClient`; `ALEXEIN_API_KEY` and `ALEXEIN_API_URL` from the
  environment. `client.Me`, `client.Users` / `IterUsers`, and `client.User(id)` for one app user's memory.
- Every route the other clients have, each taking a `context.Context` first: `Add` / `AddItems` (batches of
  500, an `Idempotency-Key` per batch, `Wait`, `Redact`), `Search` with `Context()`, `Grep`, `Latest`,
  `Around`, `Open`, `Subject`, `Related`, `HowTheyWork`, `Lessons`, `History`, `Summary`, `Profile`, `Facts`,
  `OpenItems`, `Sources`, `Items`, `Item`, `Status`, `Forget`, `Correct`, `Feedback`, `Refresh`, `Versions`,
  `Export` and `Delete`; `IterFacts`, `IterItems` and `IterExport` across pages.
- Typed results that keep the API's JSON as `Raw`; error types for `errors.As`, each unwrapping to
  `*AlexeinError`; retries of 429, 503, timeouts and unreached connections, after `Retry-After` or with
  backoff; failing open for `Search` and `Add`.
