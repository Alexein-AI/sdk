# 4. A retry never saves twice, and only an outage is ridden out

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A request can reach the service and lose its answer on the way back, so a client that tries again could save the same
thing twice. An application that uses memory must also be able to go on when memory is down, without hiding a wrong key or
a wrong request.

## Decision

Each batch of an add has one idempotency key, which every retry sends again. Waits follow the service's own answer or
grow with a random part, so clients that failed together do not come back together. With fail-open on, only an outage is
turned into an empty answer: a mistake, or a call that the caller cancelled, still returns its error. A check of a key is
not retried, because a person is waiting for it. Every attempt carries an id that can be quoted, even when a proxy
answered.

## Where it applies

### `go/items.go`

- `func batches(items []Item, opts *AddOptions) ([]batch, error) {`: batches are the requests an add is: one per 500 items, each keyed "<one uuid for the call>-<index>", so a retried batch is the same items again, never a second copy. None for no items.

### `go/retries_test.go`

- `_, _ = io.Copy(io.Discard, r.Body)`: Read to the end first: only then does the server notice the client hang up.

### `go/transport.go`

- `func requestID() string {`: requestID is an id for one call, sent as X-Request-Id on each attempt of it. The API logs it and answers with it, so an error can always be quoted and found in the console's request logs - even one a proxy answered, which carries no id of the service's own.
- `backoff := 0.5 * math.Pow(2, float64(attempt)) * (0.75 + mathrand.Float64()*0.5)`: 0.5 s, then 1 s, ..., each a quarter either way, so clients that failed together do not all come back together.

### `go/user.go`

- `func (u *User) rideOut(err error, what string) error {`: rideOut is nil when this client fails open and err is an outage: then it logs it, and the caller answers empty. Memory being down costs a reply its memory, not the reply. A call the caller cancelled is not an outage: its error comes back, so the caller sees its own cancel.

### `integrations/cli-js/src/env.ts`

- `export const check: Checker = async (key, baseUrl) => {`: Try a key with `memory.me()`: one free request, `GET /v2/me`, which says what the key is and whether it writes. No retries, and ten seconds at most: a check should answer, not wait.

### `integrations/n8n/nodes/Alexein/Alexein.node.ts`

- `function idempotencyKey(context: IExecuteFunctions, sent: unknown, batch: number): string `: An add's Idempotency-Key: the same for the same items sent again in the same execution, as Retry On Fail sends them, so a retry never saves an item twice; a new one in the next execution.

### `python/src/alexein/_http.py`

- `DEFAULT_TIMEOUT = 60.0`: Long enough for the slowest search and for an add that waits for its items to be stored; a person-facing caller that cannot wait sets its own.
- `_RETRIED = {429, 503}`: What the API asks to be retried: too many requests in flight, or the service busy.
- `return 0.5 * 2**attempt * random.uniform(0.75, 1.25)`: 0.5 s, then 1 s, each with up to a quarter either way, so clients that failed together do not come back together.

### `typescript/src/items.ts`

- `export function batches(items: Adding, options: AddOptions): Batch[] {`: The requests an add is: one per `BATCH` items, each keyed `<one uuid for the call>-<index>`, so a retried batch is the same items again, never a second copy. None for an empty list.

### `typescript/src/transport.ts`

- `const RETRIED = new Set([429, 503]);`: What the API asks to be retried: too busy (429) and briefly unavailable (503).
- `function requestId(): string {`: An id for one call, sent as `X-Request-Id` on each attempt of it. The API logs it and answers with it, so an error can always be quoted and found in the console's request logs - even one a proxy answered, which carries no id of the service's own.
- `return 500 * 2 ** attempt * (0.75 + Math.random() * 0.5);`: 0.5 s, then 1 s, ..., each a quarter either way, so clients that failed together do not all come back together.
