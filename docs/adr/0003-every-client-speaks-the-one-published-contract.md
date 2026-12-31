# 3. Every client speaks the one published contract, and reads answers with tolerance

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

There are clients in Python, TypeScript and Go, two command-line tools and several integrations, and an application can
move between them. The API adds and renames fields while old versions of a client stay in use. An option that customers
have in their code cannot simply disappear.

## Decision

`contract/openapi.json` is the API's own document, and tests hold every method to it, so a renamed or dropped field
fails here before a release. Routes left out on purpose are listed in the test with the reason. A reader never fails
on a field that is missing or new, and a renamed option such as `fast` is still taken and is left out of the help.
Limits that the API sets, such as 500 items in an add, 2,000 characters in a question and an ASCII user id, are
checked before sending. The Go client uses only the standard library.

## Where it applies

### `.github/workflows/go-ci.yml`

- `cache: false`: Standard library only: there is no go.sum to key a cache on.

### `go/client.go`

- `var userID = regexp.MustCompile('^[!-~](?:[ -~]{0,126}[!-~])?$')`: userID is an app user id as the API takes it (any id an app already has, up to 128 characters with no control character and no space at either end), checked before a round trip. ASCII only: the X-Alexein-User header carries no other text faithfully.

### `go/contract_test.go`

- `type schema struct {`: Every method against the API's own contract, contract/openapi.json at the repository's root - the document the Python and TypeScript clients are held to as well. Refresh it with scripts/refresh-openapi.sh; a route or field the API renames or drops then fails here, before a release.
- `var notOffered = map[string]bool{`: notOffered is documented, and left out of the client on purpose, as the Python and TypeScript clients leave it out. events/lookup is the console's: it takes the ingestion service's own event ids, which a customer never holds. search and profile as a GET put their arguments in the address, for a quick look with curl; the client sends the POST, which takes every field and keeps a question out of the URL.

### `go/errors.go`

- `listed = f.list("detail")`: a validator's [{loc, msg}], from a proxy or an older service

### `go/fields.go`

- `type fields map[string]json.RawMessage`: Reading the API's JSON without trusting its shape: each reader answers a value of the type asked for, or the zero value, so a field the API leaves out or changes never fails a call.

### `go/items.go`

- `const batchSize = 500`: batchSize is the most items the API takes in one add; more go in batches of this many.

### `go/memories.go`

- `return parseExcerpt(raw)`: A line from grep or latest carries no type: everything such a list holds is an excerpt.
- `var lineBreak = regexp.MustCompile('[\s\v\x{85}\p{Z}\x{FEFF}]*[\r\n][\s\v\x{85}\p{Z}\x{FEF`: lineBreak is a line break and the spaces around it: an excerpt's text is its header, a blank line, then what was said, often over several lines, and in a prompt each memory is one line.

### `go/requests_test.go`

- `{func() error { _, err := user.Search(bg, "q", &SearchOptions{Fast: Bool(false)}); return `: Fast, the old name for Check the other way round: still taken, sent as Check.

### `integrations/cli-js/src/cli.ts`

- `fast: { type: "boolean" },`: The old flag, for what searches do by default now (CHECK = false), so the help leaves it out; taken, so a script with it runs.

### `integrations/cli-js/src/memory.ts`

- `fast: { type: "boolean", help: "free and not checked: the default", hidden: true },`: The old flag: sends check false, which a search is by default.

### `integrations/cli-js/src/outline.ts`

- `type Json = unknown;`: What the memory commands print for a person to read. Memories - a search's, the latest - as a list: each one's kind, day and ref, then its text. Anything else as an outline of the JSON that came back, every field of it, so a field the API adds later shows without a change here. With `--json` none of this is used: the commands print the API's JSON as it came.

### `integrations/cli-js/test/template.test.ts`

- `const { module: m, sent } = await load();`: The API takes a question of at most 2,000 characters; a pasted email is longer.

### `integrations/cli-python/src/alexein_cli/__init__.py`

- `checked.add_argument("--fast", action="store_true", help=argparse.SUPPRESS)`: The old flag, CHECK = False, what init writes anyway: left out of the help, taken so a script with it runs.

### `integrations/cli-python/src/alexein_cli/memory.py`

- `checked.add_argument("--fast", action="store_true", help=argparse.SUPPRESS)`: the old flag

### `integrations/livekit/tests/fakes.py`

- `known = [] if self.new_user or body.get("filters") else self.known`: A narrowed search (`filters`, `after`, ...) answers facts and excerpts, no known lines.
- `return httpx.Response(422, json={"detail": "an author that says self needs a role"})`: The service's own rule: an author that says self needs a name, an id or a role.

### `integrations/n8n/nodes/Alexein/requests.ts`

- `export const BATCH = 500;`: The API takes at most this many items in one add.
- `const USER_ID = /^[!-~](?:[ -~]{0,126}[!-~])?$/;`: An app user ID, as the API takes it: any ID an app already has, up to 128 characters with no control character and no space at either end; ASCII only, which is all the X-Alexein-User header carries faithfully. Checked before a round trip, so the mistake shows on the item that made it.
- `function present(body: IDataObject): IDataObject {`: Unset fields are left out, so the API applies its own defaults.

### `python/src/alexein/_calls.py`

- `BATCH = 500`: The API takes at most this many items in one add; a longer list is sent in batches.
- `_USER_ID = re.compile(r"[!-~](?:[ -~]{0,126}[!-~])?")`: What the API accepts as an app user id (2026-11-23: any id an app already has, up to 128 characters with no control character and no space at either end), checked here so a mistake fails where it was made. ASCII only: the X-Alexein-User header carries no other text faithfully.

### `python/src/alexein/_errors.py`

- `errors = errors or _errors(cast(object, detail))`: A validation error in FastAPI's own shape, from a proxy or an older service.

### `python/tests/test_contract.py`

- `NOT_OFFERED = {`: Documented, and left out of the client on purpose. `events/lookup` (2026-11-04) takes ids that a customer never holds. The TypeScript client leaves out the same routes (`test/contract.test.ts`). `search` and `profile` as a GET (2026-12-01) put their arguments in the address, for a quick look with curl; the client sends the POST, which takes every field and keeps a question out of the URL.
- `def minor(version: str) -> list[str]:`: A patch release (0.3.1) is the client's own; any 0.3.x speaks the API's 0.3.

### `python/tests/test_requests.py`

- `{`: An item's own fields win, and a null it sets is sent: it clears that field.

### `typescript/src/items.ts`

- `export const BATCH = 500;`: The most items the API takes in one add; a longer list goes in batches of this many.
- `const own = Object.fromEntries(Object.entries(item).filter(([, v]) => v !== undefined));`: An item's own fields win, an explicit null among them (`expires: null` lifts an expiry); a field it leaves unset is filled from the defaults, or not sent at all.

### `typescript/src/json.ts`

- `export type Json = Record<string, unknown>;`: Reading the API's JSON without trusting its shape: each reader answers a value of the type asked for, or the absent value, so a field the API leaves out or changes never throws while parsing.
- `export function compact(body: Json): Json {`: `body` without the fields left unset: the API's defaults apply to those.

### `typescript/src/memories.ts`

- `if (raw.type === "excerpt" || raw.type === undefined) return parseExcerpt(raw);`: A line from grep or latest carries no `type`: everything such a list holds is an excerpt.

### `typescript/src/settings.ts`

- `const USER_ID = /^[!-~](?:[ -~]{0,126}[!-~])?$/;`: An app user id: as the API takes it (any id an app already has, up to 128 characters with no control character and no space at either end), checked before a round trip. ASCII only: the `X-Alexein-User` header carries no other text faithfully.

### `typescript/test/contract.test.ts`

- `import { readFileSync } from "node:fs";`: Every method against the API's own contract, `contract/openapi.json` at the repository's root - the document the Python client is held to as well. Refresh it with `scripts/refresh-openapi.sh`; a route or field the API renames or drops then fails here, before a release.
- `const NOT_OFFERED = new Set([`: Documented, and left out of the client on purpose. `events/lookup` (2026-11-04) takes ids that a customer never holds. The Python client leaves out the same routes (`tests/test_contract.py`). `search` and `profile` as a GET (2026-12-01) put their arguments in the address, for a quick look with curl; the client sends the POST, which takes every field and keeps a question out of the URL.
- `const { VERSION } = await import("../src/index.js");`: A patch release (0.3.1) is the client's own; any 0.3.x speaks the API's 0.3.
