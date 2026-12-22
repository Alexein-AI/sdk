# Alexein for Go

Long-term memory for your app users and agents. Add what they say; search it later in plain
language.

```bash
go get github.com/Alexein-AI/sdk/go
```

Go 1.22 or newer. The standard library only: no dependencies. It is the same client as the Python
(`alexein`) and TypeScript (`@alexein/sdk`) ones: the same methods, results and errors, in Go's
terms.

The full guide is at [docs.alexein.ai](https://docs.alexein.ai/sdks/go).

## Quickstart

```go
package main

import (
	"context"
	"fmt"
	"log"

	alexein "github.com/Alexein-AI/sdk/go"
)

func main() {
	ctx := context.Background()
	client, err := alexein.New() // reads ALEXEIN_API_KEY
	if err != nil {
		log.Fatal(err)
	}
	dana, err := client.User("dana") // your own id for one of your app users
	if err != nil {
		log.Fatal(err)
	}
	_, err = dana.Add(ctx, "I moved to Lisbon for the job at Acme.", &alexein.AddOptions{
		ID:      "move", // sent again, it edits this item, never copies it
		Role:    "user",
		Author:  &alexein.Author{Name: "Dana", Self: true}, // Dana's own words, and her name
		Session: "onboarding",
		Wait:    true, // searchable once it returns
	})
	if err != nil {
		log.Fatal(err)
	}
	result, err := dana.Search(ctx, "Where does Dana live?", nil)
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(result.Context()) // ready to paste into a prompt
}
```

`Wait: true` returns once the item is stored, so the search right after it finds it. Every call takes a
`context.Context` first; pass `nil` for options you do not need. Options left at their zero value are not
sent, so the API's defaults apply.

Make a key in the [console](https://app.alexein.ai/console/keys), under API keys. An app user id is the id your
app already has, such as a UUID or an email address: up to 128 characters, no control characters, no space at
either end, ASCII only. `client.User` returns an error matching `alexein.ErrInvalidArgument` for any other,
before a request is made.

## Settings

| Setting     | Option                    | Environment variable | Default                  |
| ----------- | ------------------------- | -------------------- | ------------------------ |
| API key     | `alexein.WithAPIKey`      | `ALEXEIN_API_KEY`    | required                 |
| Base URL    | `alexein.WithBaseURL`     | `ALEXEIN_API_URL`    | `https://api.alexein.ai` |
| Timeout     | `alexein.WithTimeout`     |                      | 60 s per attempt         |
| Retries     | `alexein.WithMaxRetries`  |                      | 2                        |
| Fail open   | `alexein.WithFailOpen`    |                      | `false`                  |
| Integration | `alexein.WithIntegration` |                      | none                     |
| Logger      | `alexein.WithLogger`      |                      | `slog.Default()`         |
| HTTP        | `alexein.WithHTTPClient`  |                      | a client of its own      |

```go
client, err := alexein.New(
	alexein.WithTimeout(5*time.Second),
	alexein.WithFailOpen(true),
	alexein.WithIntegration("my-app"),
)
```

The base URL is the API's host: the client adds `/v2`, so `https://api.alexein.ai/v2/` means the same as
`https://api.alexein.ai`. Without a key, `alexein.New` returns an `*alexein.AlexeinError` that names
`ALEXEIN_API_KEY`. `WithIntegration("my-app")` adds one lowercase word to the `User-Agent`
(`alexein-go/<version> my-app`), so the console's request logs show where requests came from. The timeout is
per attempt; a deadline on the `context.Context` you pass bounds the whole call, retries included.

## Adding

`Add` takes one text; `AddItems` takes items. The options fill in what an item leaves out.

```go
_, err := dana.AddItems(ctx, []alexein.Item{
	{Text: "Can you book the same hotel as last time?", Role: "user"},
	{Text: "Booked the Memmo Alfama again for 3-5 May.", Role: "assistant"},
}, &alexein.AddOptions{Session: "trip-may"})
_, err = dana.Add(ctx, "Moving house on 1 December.", &alexein.AddOptions{Kind: "note", Expires: "2026-12-31"})
_, err = dana.Add(ctx, "Vegetarian, allergic to peanuts.", &alexein.AddOptions{ID: "diet", Kind: "note"})
```

An item's fields are `Text` (required), `Kind`, `ID`, `Session`, `Role`, `Author`, `Title`, `About`, `At`,
`Expires` and `Metadata`; `LiftExpiry: true` lifts an expiry an earlier version of the item set. The same `ID`
again is an edit of that item. As an option, `ID` names the one item added: with several items it is an error
before sending, so give each item its own `ID`. `Redact: true` replaces phone numbers, card numbers, keys and
the like before memory keeps any copy. More than 500 items go in batches, and every request carries an
`Idempotency-Key` that its retries send again, so a retried add never saves an item twice.

`Add` answers an `*AddResult`: `Items` (each `ID`, `Status` - `stored` or `queued` - and `Redacted`),
`Waiting`, how many are not searchable yet, `Failed`, and `IDs()`.

## Searching

```go
result, err := dana.Search(ctx, "What should I avoid cooking for Dana?", &alexein.SearchOptions{Fast: true})
result.Memories   // []alexein.MemoryEntry: known lines, then facts, then excerpts
result.Known()    // result.Facts(), result.Excerpts(): the memories of one type
result.Notes      // guidance for the model reading the answer
result.Answerable // *bool: false when memory does not seem to hold the answer; nil when not checked
result.Refs()     // the ref of every fact and excerpt, in order
result.SearchID   // for Feedback
result.Context()  // the text for a prompt; ContextMax(n) for at most n characters
```

Each memory is an `alexein.Known`, an `alexein.Fact` or an `alexein.Excerpt`; tell them apart with a type
switch:

```go
for _, m := range result.Memories {
	switch m := m.(type) {
	case alexein.Fact:
		fmt.Println(m.Ref, m.Text)
	case alexein.Excerpt:
		fmt.Println(m.Ref, m.Date, m.Text)
	case alexein.Known:
		fmt.Println(m.Text)
	}
}
```

`dana.Open(ctx, ref)` reads one whole: an excerpt in full, or a fact with the excerpts it was learned from.
When an answer from memory was wrong or incomplete, say so, and memory answers questions like it better:

```go
_, err = dana.Feedback(ctx, result.SearchID, alexein.VerdictWrong, &alexein.FeedbackOptions{Note: "Dana moved to Porto."})
```

## Everything else

| Method | Route |
| --- | --- |
| `client.Me(ctx)` | GET `/me` |
| `client.Users(ctx, &PageOptions{Limit, Cursor})` / `client.IterUsers(ctx, limit)` | `users` |
| `user.Grep(ctx, pattern, &GrepOptions{...})` | `grep` |
| `user.Latest(ctx, &LatestOptions{...})` | `latest` |
| `user.Around(ctx, ref, &AroundOptions{Width})` | `around` |
| `user.Open(ctx, ref)` | `open` |
| `user.Subject(ctx, name, &SubjectOptions{Limit})` | `subject` |
| `user.Related(ctx, ref)` | `related` |
| `user.HowTheyWork(ctx, &HowTheyWorkOptions{Who, Surface})` | `how_they_work` |
| `user.Lessons(ctx, task)` | `lessons` |
| `user.Procedures(ctx, job)` | `procedures` |
| `user.Rules(ctx)` | `rules` |
| `user.AnswerRule(ctx, rule, keep, &AnswerRuleOptions{Procedure})` | `rules/answer` |
| `user.History(ctx, subject, &HistoryOptions{Attribute})` | `history` |
| `user.Summary(ctx)` | `summary` |
| `user.Profile(ctx, &ProfileOptions{MaxTokens})` | `profile` |
| `user.Facts(ctx, &PageOptions{...})` / `user.IterFacts(ctx, limit)` | `facts` |
| `user.OpenItems(ctx, &OpenItemsOptions{...})` | `open_items` |
| `user.Sources(ctx)` | `sources` |
| `user.Items(ctx, &ItemsOptions{...})` / `user.IterItems(ctx, limit, filters)` | `items` |
| `user.Item(ctx, itemID)` | `item` |
| `user.Status(ctx, ids)` | `status` |
| `user.Forget(ctx, alexein.ForgetOptions{Items, Sessions, Refs})` | `forget` |
| `user.Correct(ctx, ref, replacement)` | `correct` |
| `user.Feedback(ctx, searchID, verdict, &FeedbackOptions{Note})` | `feedback` |
| `user.Refresh(ctx)` | `refresh` |
| `user.Versions(ctx, itemID)` | `versions` |
| `user.Export(ctx, &PageOptions{...})` / `user.IterExport(ctx, limit)` | `export` |
| `user.Delete(ctx)` | `users/delete` |

`user.Item` answers `nil` with no error for an id memory does not hold. `user.Forget` naming nothing is an
error before sending. `OpenItemsOptions.Mine` is a `*bool`, since its default is true: `alexein.Bool(false)`
for everyone's.

Results are structs, and each keeps the JSON the API sent as `Raw`, so a field this version does not name yet
is still there. A string the API left out or sent as null is `""`. A list route answers one page, with `Next`
for the `Cursor` of the page after; each `Iter` method walks every entry, page after page:

```go
facts := dana.IterFacts(ctx, 0)
for facts.Next() {
	fmt.Println(facts.Value().Text)
}
if err := facts.Err(); err != nil {
	log.Fatal(err)
}
```

## Errors

Every error from a request is an `*alexein.AlexeinError`, or one of the types below, each of which unwraps to
one, so `errors.As(err, &alexeinErr)` matches them all. It has `Status` (0 when no answer came), `Detail` (the
API's words), `Errors` (on a 422, each field as `{Field, Message}`), `RequestID` (the request's
`X-Request-Id`: quote it when you ask for help) and `Outage()`: whether memory is unavailable rather than the
request or the key being wrong.

| Error | When |
| --- | --- |
| `*AuthenticationError` | 401: no key, or one the service did not issue |
| `*PermissionDeniedError` | 403: the key reads, and the call writes |
| `*NotFoundError` | 404: a ref memory did not give, or history/status for an empty app user |
| `*InvalidRequestError` | 400, 413, 422 and any other 4xx: the request itself is wrong |
| `*QuotaExceededError` | 402: the month's events or retrievals are used; `Limit`, `Used`, `Included`, `ResetsAt`, `Upgrade` |
| `*RateLimitError` | 429, after retries |
| `*ServiceUnavailableError` | 5xx, after retries |
| `*APIConnectionError` | the service could not be reached, after retries |
| `*APITimeoutError` | an `*APIConnectionError`: the service did not answer in time |

```go
var notFound *alexein.NotFoundError
if errors.As(err, &notFound) {
	// nothing has been remembered for this user yet
}
```

A mistake in the arguments, caught before any request, matches `alexein.ErrInvalidArgument` with `errors.Is`.
A `context.Context` that ends stops the call, retries included; an attempt it cuts short ends in an
`*APITimeoutError` (deadline) or `*APIConnectionError` (cancelled) that also matches `context.DeadlineExceeded`
or `context.Canceled` with `errors.Is`.

A 429, a 503, a timeout and a failed connection are tried up to `WithMaxRetries` more times: after the
`Retry-After` header's seconds when it says 60 or fewer (more, and the error is returned at once), else after
0.5 s, then 1 s, and so on, with jitter. Nothing else is retried.

## Failing open

Memory being down should cost a reply its memory, not the reply. With `alexein.WithFailOpen(true)`, an outage -
memory unreachable, timing out, or answering 429 or 5xx after its retries - does not fail `Search` or `Add`:
`Search` answers an empty result with `Failed` set, `Add` saves nothing and answers `Failed`, and each logs one
warning on the logger. Every other method still returns its error, and so does every other error: a wrong key or
request, a `*QuotaExceededError`, or a call whose context you cancelled (`errors.Is(err, context.Canceled)`). Pair it with a short `WithTimeout` where a reply cannot wait.

## License

MIT
