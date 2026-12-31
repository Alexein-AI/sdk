# 12. An import can be run again and copies nothing twice

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

An import from Mem0 or Supermemory can take a long time and stop in the middle, because of a rate limit or the network.
The two services shape their answers in their own ways. They give whole addresses for the next page, and they list
memories that were learned from a document beside the document itself.

## Decision

Every item keeps an id made from its first one, so a second run edits what the first one added. Requests stay under the
API's limits of 500 items and 1,000,000 bytes, with room to spare. The other service's key goes only to that service's own
address, and only the query of a next-page address is used. A memory that was learned from an imported document is left
out, because Alexein reads the same document. What cannot be imported is counted and said.

## Where it applies

### `integrations/cli-js/src/import.ts`

- `import { createHash } from "node:crypto";`: `alexein import mem0` and `alexein import supermemory`: everything a Mem0 or Supermemory account holds, read through its own API and added to Alexein, one app user for each of its users. Mem0: every user `GET /v1/entities/` lists, and each one's memories from `POST /v3/memories/`, paged. Supermemory: every namespace `GET /namespaces` lists, and each one's documents (with their text) and memories from `POST /ns/{namespace}/list/{type}`, paged by cursor; a memory Supermemory learned from a document imported here, or inferred and never confirmed, is left out. Mem0 memories with an agent and no user are counted, not imported. Both keys are read from the environment, `MEM0_API_KEY` and `SUPERMEMORY_API_KEY`, as their own SDKs read them, and neither is ever printed. Every item keeps its original id (`mem0-<id>`, `supermemory-doc-<id>`, `supermemory-mem-<id>`), so a second run edits the items the first one added and never copies them, and its original time as `at`. A rate limit (429, with or without `Retry-After`) and a passing failure are waited out.
- `const BATCH = 500;`: The most one add takes: 500 items in a body of at most 1,000,000 bytes, with room to spare.
- `function itemId(prefix: string, id: string): string {`: An item id from the source's own: the same on every run, and within the API's 512.
- `export class Reader {`: The source's API, read with its key. A 429, a 408 and a 5xx are tried again after the `Retry-After` the answer gives, else after 1, 2, 4 ... seconds; an answer that asks for more than two minutes ends the import, which a second run picks up.
- `async json(url: URL, body?: Json, missing = false): Promise<unknown> {`: The JSON at `url`, always one `url()` made: only the source's own address is sent the key. With `missing`, a 404 answers undefined instead of ending the import.
- `const next = nonEmpty(record(body).next);`: `next` is a whole URL; only its query is taken, so the key goes nowhere but Mem0's address.
- `async leftOut(read) {`: What an assistant said is kept under its agent_id with no user_id, and an app or a run can hold memories of its own: no user's import reads them, so they are counted here, once each.
- `const answer = record(`: A 404 is a document gone since it was listed: it taught nothing still held.
- `if (!/^[!-~]+$/.test(theirs))`: Checked before it is sent: a header refuses other characters, and its error would show the key.

### `integrations/cli-js/test/rivals.ts`

- `import { readFileSync } from "node:fs";`: Mem0's and Supermemory's APIs as their own references document them, answered through a stubbed global `fetch` beside the memory API, with every request recorded. Nothing here reaches either service. Mem0: `GET /v1/entities/` and `POST /v3/memories/?page=&page_size=` (docs.mem0.ai, API reference: Get Users, Get Memories; the Platform OpenAPI's `entities_list` and `memories_list_v3`): paginated envelopes `{count, next, previous, results}`, `Authorization: Token <key>`, and a 429 with `Retry-After` in seconds. Supermemory v5: `GET /namespaces` and `POST /ns/{namespace}/list/{type}` (supermemory.ai/docs, Content management and Namespaces; the `supermemory` 5.1.2 SDK's `ListResponse` and `ListNamespacesResponse`): `{documents, chunks, memories, pagination}` and `{namespaces, pagination}`, `Authorization: Bearer <key>`, and a 429 with `Retry-After`.
- `next: "http://api.mem0.ai/v1/entities/?page=2",`: As DRF writes it behind a proxy: http, and the whole URL. Only its query is followed.

### `integrations/cli-python/src/alexein_cli/importing.py`

- `BATCH = 500`: The most one add takes: 500 items in a body of at most 1,000,000 bytes, with room to spare.
- `following = _non_empty(_record(body).get("next"))`: `next` is a whole URL; only its query is taken, so the key goes nowhere but Mem0's.
- `answer = _record(read.json(read.url(path, {"include": "memories"}), missing=True))`: A 404 is a document gone since it was listed: it taught nothing still held.
- `if not re.fullmatch(r"[!-~]+", theirs):`: Checked before it is sent: a header refuses any other character, and its error shows the key.
- `linking = len(kinds) > 1`: With documents and memories both, a memory learned from a document imported here is left out: memory learns its own from the same document.

### `integrations/cli-python/tests/test_import.py`

- `"next": "http://api.mem0.ai/v1/entities/?page=2",`: As DRF writes it behind a proxy: http, and the whole URL. Only its query is followed.
