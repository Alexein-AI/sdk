# Changelog

## Unreleased

- Suggest how the person wants a job done as you save their words: `Item.Procedure`.
  It waits in the person's rules, with who suggested it and what they said, until they say yes. The add answers
  `Rule` and `Review` on the `AddedItem`: the id it waits under and, only in a person's own memory, a link that opens it in the
  Alexein app for them to answer. A `Rule` has `when`,
  `steps`, `by` and `said`, and opening a procedure's ref answers an `OpenedProcedure`.
- `Rules`: what the person taught their assistants, those they said yes to and those waiting for their answer.
  `AnswerRule` keeps their yes or no. An assistant is given a rule only after a yes.
  `AnswerRule(ctx, rule, true, &AnswerRuleOptions{Procedure: ...})` keeps it in the words the person put right, under the id the answer gives.
  A yes ends an earlier one for the same job: a waiting rule names it in `Replaces`, so the person can see it first, and the
  answer in `Replaced`. On a person's own memory, a key cannot say yes to words it sent itself: they answer in the Alexein app.
- `HowTheyWork` is how the person writes: the API no longer counts routines, so `Procedures` is always empty and no card
  is a `routine`. The lessons for a task are those the person said yes to.
- `Procedures(ctx, job)`: the steps the person wants for a kind of job, by its name: the five closest of the procedures they said yes
  to, nearest first. `profile`, `summary` and `search` no longer return procedures.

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
