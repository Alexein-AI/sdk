"""`alexein import mem0` and `alexein import supermemory`: everything a Mem0 or Supermemory account
holds, read through its own API and added to Alexein, one app user for each of its users. The
TypeScript CLI's `import` is the same, request for request and item for item.

Mem0: every user `GET /v1/entities/` lists, and each one's memories from `POST /v3/memories/`,
paged. Supermemory: every namespace `GET /namespaces` lists, and each one's documents (with their
text) and memories from `POST /ns/{namespace}/list/{type}`, paged by cursor; a memory Supermemory
learned from a document imported here, or inferred and never confirmed, is left out. Mem0 memories
with an agent and no user are counted, not imported. Both keys are read
from the environment, `MEM0_API_KEY` and `SUPERMEMORY_API_KEY`, as their own SDKs read them, and
neither is ever printed.

Every item keeps its original id (`mem0-<id>`, `supermemory-doc-<id>`, `supermemory-mem-<id>`),
so a second run edits the items the first one added and never copies them, and its original time
as `at`. A rate limit (429, with or without `Retry-After`) and a passing failure are waited out.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import Any, cast
from urllib.parse import parse_qsl, quote, urljoin, urlsplit

import httpx
from alexein import AlexeinError, AuthenticationError, Item, Memory, User

from alexein_cli import credentials
from alexein_cli.env import described
from alexein_cli.memory import AddParser, Stdin, Usage, base_url_for, find_key
from alexein_cli.ui import Console

Json = dict[str, Any]

# The most one add takes: 500 items in a body of at most 1,000,000 bytes, with room to spare.
BATCH = 500
BATCH_BYTES = 950_000
# Waits a source asks for, and how many times a request is tried again.
RETRIES = 6
LONGEST_WAIT = 120
# An app user id as the API takes it: printable ASCII, 1 to 128, no space at either end.
FITS = re.compile(r"[!-~](?:[ -~]{0,126}[!-~])?")
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")

ABOUT = "A Mem0 or Supermemory account moved into memory: <source> is mem0 or supermemory."


def _non_empty(value: Any) -> str | None:
    text = str(value) if isinstance(value, int | float) and not isinstance(value, bool) else value
    return text.strip() or None if isinstance(text, str) else None


def _given(value: Any) -> str | None:
    """An id as the source wrote it, spaces and all; None when it is blank or not text."""
    return value if isinstance(value, str) and value.strip() else None


def _record(value: Any) -> Json:
    return cast(Json, value) if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return cast(list[Any], value) if isinstance(value, list) else []


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _time(value: Any) -> str | None:
    text = _non_empty(value)
    return text if text and ISO_DAY.match(text) and len(text) <= 40 else None


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def app_user_for(user_id: str) -> str:
    """The source's user id as an app user id: as it is, or a stable digest of one that can't be."""
    return user_id if FITS.fullmatch(user_id) else f"u_{_sha(user_id)}"


def _item_id(prefix: str, source_id: str) -> str:
    """An item id from the source's own: the same on every run, and within the API's 512."""
    whole = f"{prefix}-{source_id}"
    return whole if len(whole) <= 512 else f"{prefix}-{_sha(source_id)}"


def _results(body: Any) -> list[Any]:
    """Each record of a list answered bare or in its `results` envelope."""
    return _list(body) if isinstance(body, list) else _list(_record(body).get("results"))


SECONDS = re.compile(r"\d+(?:\.\d+)?")
HTTP_DATE = re.compile(r"[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT")


def retry_after(header: str | None, now: float | None = None) -> float | None:
    """Seconds to wait: `Retry-After` as seconds or as an HTTP date; None for anything else, so the
    backoff applies. `@alexein/cli` reads it the same way."""
    said = (header or "").strip()
    if SECONDS.fullmatch(said):
        return float(said)
    if not HTTP_DATE.fullmatch(said):
        return None
    try:
        date = parsedate_to_datetime(said)
    except (TypeError, ValueError):
        return None
    return max(0.0, date.timestamp() - (time.time() if now is None else now))


def _scrub(said: str, key: str) -> str:
    """Text that may be shown, with the key taken out wherever it appears."""
    return said.replace(key, "***") if key else said


@dataclass(frozen=True)
class Page:
    """One page read from a source: its records, and how many there are in all when it says."""

    records: list[Any]
    total: int | None = None


class Reader:
    """The source's API, read with its key. A 429, a 408 and a 5xx are tried again after the
    `Retry-After` the answer gives, else after 1, 2, 4 ... seconds; an answer that asks for more
    than two minutes ends the import, which a second run picks up."""

    def __init__(
        self, source: Source, key: str, http: httpx.Client, sleep: Callable[[float], None]
    ) -> None:
        self.source = source
        self.key = key
        self.http = http
        self.sleep = sleep

    def url(self, path: str, query: dict[str, Any] | None = None) -> httpx.URL:
        params = {name: value for name, value in (query or {}).items() if value is not None}
        return httpx.URL(self.source.base + path, params=params)

    def json(self, url: httpx.URL, body: Json | None = None, missing: bool = False) -> Any:
        """The JSON at `url`, one `url()` made: only the source's own address is sent the key.
        With `missing`, a 404 answers None instead of ending the import."""
        name, key_var = self.source.name, self.source.key_var
        headers = {"Authorization": self.source.auth(self.key), "Accept": "application/json"}
        attempt = 0
        while True:
            try:
                if body is None:
                    answer = self.http.get(url, headers=headers)
                else:
                    answer = self.http.post(url, headers=headers, json=body)
            except httpx.HTTPError as error:
                if attempt >= RETRIES:
                    said = _scrub(str(error), self.key)
                    raise OSError(f"{name} could not be reached: {said}") from None
                self.sleep(2**attempt)
                attempt += 1
                continue
            status = answer.status_code
            if answer.is_success:
                return answer.json()
            if status == 404 and missing:
                return None
            if status in (401, 403):
                raise OSError(f"{name} refused the key in {key_var} ({status}): check it")
            if (status in (429, 408) or status >= 500) and attempt < RETRIES:
                wait = retry_after(answer.headers.get("Retry-After"))
                wait = 2**attempt if wait is None else wait
                if wait > LONGEST_WAIT:
                    raise OSError(f"{name} asks to wait {round(wait)} s")
                self.sleep(wait)
                attempt += 1
                continue
            said = _scrub(answer.text[:300], self.key)
            raise OSError(f"{name} answered {status} to {url.path}: {said}")


@dataclass(frozen=True)
class Source:
    name: str
    key_var: str
    base: str
    scheme: str
    kinds: tuple[str, ...]
    users: Callable[[Reader], Iterator[str]]
    pages: Callable[[Reader, str, str], Iterator[Page]]
    # The item a record becomes, or why it is left out. Its third argument holds the ids of what
    # the source learned from the documents imported before it; None when every memory is wanted.
    item: Callable[[Json, str, set[str] | None], Json | str]
    # The ids of the memories the source learned from a document that was just imported.
    learned_from: Callable[[Reader, str, Json], list[str]] | None = None
    # What the account holds that no user's import reads, counted by why it is left out.
    left_out: Callable[[Reader], list[tuple[str, int]]] | None = None

    def auth(self, key: str) -> str:
        return f"{self.scheme} {key}"


# ---------------------------------------------------------------------------------- Mem0 --


def _mem0_entities(read: Reader, kind: str) -> Iterator[str]:
    """Every Mem0 entity of one type: `user`, `agent`, `app` or `run`."""
    url: httpx.URL | None = read.url("/v1/entities/")
    while url is not None:
        body = read.json(url)
        for entity in _results(body):
            e = _record(entity)
            user = _given(e.get("name")) or _given(e.get("id"))
            if user and str(e.get("type") or "user").lower() == kind:
                yield user
        # `next` is a whole URL; only its query is taken, so the key goes nowhere but Mem0's.
        following = _non_empty(_record(body).get("next"))
        query = dict(parse_qsl(urlsplit(urljoin(str(url), following)).query)) if following else {}
        url = read.url("/v1/entities/", query) if following else None


def _mem0_memories(read: Reader, filters: Json) -> Iterator[Page]:
    """The memories `filters` scopes, a page at a time."""
    page = 1
    while True:
        url = read.url("/v3/memories/", {"page": page, "page_size": 200})
        body = _record(read.json(url, {"filters": filters}))
        records = _results(body)
        count = body.get("count")
        yield Page(records, count if isinstance(count, int) else None)
        if not body.get("next") or not records:
            return
        page += 1


# The entities whose memories can have no user, and how each is named when left out.
MEM0_UNOWNED = (
    ("agent", "agent_id", "with an agent and no user"),
    ("app", "app_id", "with an app or a run and no user"),
    ("run", "run_id", "with an app or a run and no user"),
)


def _mem0_left_out(read: Reader) -> list[tuple[str, int]]:
    """What an assistant said is kept under its agent_id with no user_id, and an app or a run can
    hold memories of its own: no user's import reads them, so they are counted here, once each."""
    why: dict[str, str] = {}
    for kind, field_name, reason in MEM0_UNOWNED:
        for entity in _mem0_entities(read, kind):
            for page in _mem0_memories(read, {field_name: entity}):
                for m in map(_record, page.records):
                    if not _given(m.get("user_id")):
                        why.setdefault(json.dumps(m.get("id")), reason)
    return list(Counter(why.values()).items())


def _mem0_item(m: Json, _kind: str, _learned: set[str] | None) -> Json | str:
    text = _text(m.get("memory"))
    source_id = _non_empty(m.get("id"))
    if not text:
        return "no text"
    if not source_id:
        return "no id"
    tags = [f"category:{c}" for c in map(_non_empty, _list(m.get("categories"))) if c]
    agent = _non_empty(m.get("agent_id"))
    if agent:
        tags.append(f"agent:{agent}")
    tags = [tag for tag in tags if len(tag) <= 512]
    item: Json = {"id": _item_id("mem0", source_id), "kind": "note", "text": text}
    at, expires = _time(m.get("created_at")), _time(m.get("expiration_date"))
    session = _non_empty(m.get("session_id")) or _non_empty(m.get("run_id"))
    updated = _non_empty(m.get("updated_at"))
    if at:
        item["at"] = at
    if expires:
        item["expires"] = expires
    if session:
        item["session"] = session[:512]
    if tags:
        item["about"] = tags[:20]
    item["metadata"] = {
        **_record(m.get("metadata")),
        "source": "mem0",
        "mem0_id": source_id,
        **({"mem0_updated_at": updated} if updated else {}),
    }
    return item


MEM0 = Source(
    name="Mem0",
    key_var="MEM0_API_KEY",
    base="https://api.mem0.ai",
    scheme="Token",
    kinds=("memories",),
    users=lambda read: _mem0_entities(read, "user"),
    pages=lambda read, user, _kind: _mem0_memories(read, {"user_id": user}),
    item=_mem0_item,
    left_out=_mem0_left_out,
)


# --------------------------------------------------------------------------- Supermemory --


def _supermemory_users(read: Reader) -> Iterator[str]:
    page = 1
    while True:
        body = _record(read.json(read.url("/namespaces", {"page": page, "limit": 100})))
        listed = _list(body.get("namespaces"))
        for entry in listed:
            name = _given(_record(entry).get("namespace"))
            if name:
                yield name
        p = _record(body.get("pagination"))
        has_more = p.get("hasMore")
        more = (
            has_more
            if isinstance(has_more, bool)
            else int(p.get("currentPage") or page) < int(p.get("totalPages") or 0)
        )
        if not more or not listed:
            return
        page += 1


def _supermemory_pages(read: Reader, namespace: str, kind: str) -> Iterator[Page]:
    path = f"/ns/{quote(namespace, safe='')}/list/{kind}"
    body: Json = {"include": {"content": True}} if kind == "documents" else {}
    cursor: str | None = None
    total: int | None = None
    while True:
        query = {"limit": 100, "sort": "createdAt", "order": "asc", "cursor": cursor}
        answer = _record(read.json(read.url(path, query), body))
        records = _list(answer.get(kind))
        p = _record(answer.get("pagination"))
        if total is None and isinstance(p.get("totalItems"), int):
            total = p["totalItems"]
        yield Page(records, total)
        cursor = _non_empty(p.get("nextCursor")) if records else None
        if not cursor:
            return


def _supermemory_learned_from(read: Reader, namespace: str, document: Json) -> list[str]:
    """A document's memories, when it has any: what Supermemory learned from it."""
    if _record(document.get("system")).get("memoryCount") == 0:
        return []
    path = f"/ns/{quote(namespace, safe='')}/document/{quote(str(document.get('id')), safe='')}"
    # A 404 is a document gone since it was listed: it taught nothing still held.
    answer = _record(read.json(read.url(path, {"include": "memories"}), missing=True))
    found = (_non_empty(_record(m).get("id")) for m in _list(answer.get("memories")))
    return [memory_id for memory_id in found if memory_id]


def _supermemory_item(r: Json, kind: str, learned: set[str] | None) -> Json | str:
    source_id = _non_empty(r.get("id"))
    at = _time(_record(r.get("system")).get("createdAt"))
    if not source_id:
        return "no id"
    if kind == "documents":
        text = _text(r.get("content"))
        if not text:
            return "no text"
        title, url, kind_of = (_non_empty(r.get(k)) for k in ("title", "url", "type"))
        item: Json = {
            "id": _item_id("supermemory-doc", source_id),
            "kind": "document",
            "text": text,
        }
        if title:
            item["title"] = title[:512]
        if at:
            item["at"] = at
        item["metadata"] = {
            **_record(r.get("metadata")),
            "imported_from": "supermemory",
            "supermemory_id": source_id,
            **({"supermemory_type": kind_of} if kind_of else {}),
            **({"supermemory_url": url} if url else {}),
        }
        return item
    text = _text(r.get("memory"))
    if r.get("isForgotten") is True:
        return "forgotten"
    if not text:
        return "no text"
    if learned is not None and source_id in learned:
        return "learned from an imported document"
    if learned is not None and r.get("isInference") is True:
        return "inferred and never confirmed"
    item = {"id": _item_id("supermemory-mem", source_id), "kind": "note", "text": text}
    if at:
        item["at"] = at
    item["metadata"] = {
        **_record(r.get("metadata")),
        "imported_from": "supermemory",
        "supermemory_id": source_id,
        **({"supermemory_static": True} if r.get("isStatic") is True else {}),
        **({"supermemory_inferred": True} if r.get("isInference") is True else {}),
    }
    return item


SUPERMEMORY = Source(
    name="Supermemory",
    key_var="SUPERMEMORY_API_KEY",
    base="https://api.supermemory.ai",
    scheme="Bearer",
    kinds=("documents", "memories"),
    users=_supermemory_users,
    pages=_supermemory_pages,
    item=_supermemory_item,
    learned_from=_supermemory_learned_from,
)

SOURCES = {"mem0": MEM0, "supermemory": SUPERMEMORY}


# ------------------------------------------------------------------------------- the command --


def register(add: AddParser) -> None:
    about = (
        "Everything a Mem0 or Supermemory account holds, added to memory: an app user for each "
        "of its users, each item with its original id and time. The source's key comes from "
        "MEM0_API_KEY or SUPERMEMORY_API_KEY. A second run edits what the first one added and "
        "never copies it."
    )
    parser = add("import", help=ABOUT, description=about)
    parser.add_argument("source", metavar="{mem0,supermemory}")
    parser.add_argument(
        "--from",
        dest="sources",
        action="append",
        metavar="ID",
        help="only this Mem0 user_id or Supermemory namespace (again for more)",
    )
    parser.add_argument(
        "--user", metavar="ID", help="the app user to import one source user into; me for yours"
    )
    parser.add_argument(
        "--only", metavar="TYPE", help="supermemory: documents, or every memory (both unless set)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="read it all, say what would be added; add nothing"
    )
    parser.add_argument(
        "--key", help="the key, instead of ALEXEIN_API_KEY or your login; - reads it from stdin"
    )
    parser.add_argument(
        "--base-url", metavar="URL", help="memory's address, instead of ALEXEIN_API_URL or yours"
    )


def _stopped_at(error: Exception, user: str, at: int, of: int) -> str:
    """What stopped the import at one user, which, and how to carry on: everything added before it
    stays, and a run again with the same ids changes nothing of it."""
    named = (
        user
        if re.fullmatch(r"[\w.@:+/-]+", user, re.ASCII)
        else json.dumps(user, ensure_ascii=False)
    )
    after = ", and --from for each user after it" if at + 1 < of else ""
    return (
        f"{error}. Stopped at {named} (user {at + 1} of {of}); what was added stays. "
        f"To carry on, run it again with --from {named}{after}."
    )


def _plural(n: int, one: str) -> str:
    return f"{n} {one if n == 1 else one + 's'}"


@dataclass
class _Importing:
    """One run: where it writes, what it left out, and whether a dry run has shown an item."""

    console: Console
    dry_run: bool
    skipped: Counter[str] = field(default_factory=Counter[str])
    shown: bool = False

    def kind(
        self,
        source: Source,
        read: Reader,
        user: str,
        them: User,
        kind: str,
        learned: set[str] | None,
    ) -> int:
        """Every record of one kind one source user holds, added in batches; how many were."""
        buffer: list[Json] = []
        size_of_buffer = done = seen = 0
        total: int | None = None

        def progress() -> None:
            of = "" if total is None else f"/{total}"
            adding = "to add" if self.dry_run else "added"
            self.console.line(f"  {user} -> {them.id}  {kind} {seen}{of} read, {done} {adding}")

        def flush() -> None:
            nonlocal buffer, size_of_buffer, done
            if not buffer:
                return
            if not self.dry_run:
                them.add(cast(list[Item], buffer))
            done += len(buffer)
            buffer, size_of_buffer = [], 0
            progress()

        for page in source.pages(read, user, kind):
            total = page.total if total is None else total
            for r in page.records:
                seen += 1
                item = source.item(_record(r), kind, learned)
                if isinstance(item, str):
                    self.skipped[item] += 1
                    continue
                size = len(json.dumps(item, separators=(",", ":"), ensure_ascii=False).encode()) + 1
                if size > BATCH_BYTES:
                    self.skipped["over 950 KB"] += 1
                    continue
                if self.dry_run and not self.shown:
                    shown = json.dumps(item, indent=2, ensure_ascii=False)
                    indented = "\n".join("    " + line for line in shown.splitlines())
                    self.console.line(f"  The first item, as it would be added:\n{indented}")
                    self.shown = True
                if size_of_buffer + size > BATCH_BYTES:
                    flush()
                buffer.append(item)
                size_of_buffer += size
                if learned is not None and source.learned_from and kind == "documents":
                    learned.update(source.learned_from(read, user, _record(r)))
                if len(buffer) >= BATCH:
                    flush()
        flush()
        if not done:
            progress()
        return done


def run(
    args: argparse.Namespace,
    console: Console,
    stdin: Stdin,
    shell: credentials.Shell | None = None,
    http: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """`alexein import <source> ...`. 0 when everything that could be imported was."""
    shell = shell or credentials.LocalShell()
    client = http or httpx.Client(timeout=60.0)
    try:
        return _import(args, console, stdin, shell, client, sleep)
    except Usage as error:
        console.fail(str(error))
        return 2
    except AuthenticationError:
        console.fail(
            "the service does not know this key: run alexein login, or check ALEXEIN_API_KEY"
        )
        return 1
    except (AlexeinError, ValueError, OSError) as error:
        console.fail(str(error))
        return 1
    finally:
        if http is None:
            client.close()


def _import(
    args: argparse.Namespace,
    console: Console,
    stdin: Stdin,
    shell: credentials.Shell,
    http: httpx.Client,
    sleep: Callable[[float], None],
) -> int:
    source = SOURCES.get(args.source)
    if source is None:
        raise Usage("import mem0, or import supermemory")
    kinds = source.kinds
    if args.only is not None:
        if len(kinds) == 1:
            raise Usage(f"--only is for supermemory: {source.name} holds memories")
        if args.only not in kinds:
            raise Usage(f"--only takes {' or '.join(kinds)}")
        kinds = (args.only,)
    theirs = (shell.env.get(source.key_var) or "").strip()
    if not theirs:
        raise Usage(f"set {source.key_var} to your {source.name} API key")
    # Checked before it is sent: a header refuses any other character, and its error shows the key.
    if not re.fullmatch(r"[!-~]+", theirs):
        raise Usage(f"{source.key_var} holds a character no key has: set it again")

    found = find_key(args, shell, stdin)
    base_url = base_url_for(args, shell, found)
    with Memory(found.key, base_url=base_url, integration="cli", max_retries=5) as memory:
        me = memory.me()
        if not me.writes and not args.dry_run:
            raise ValueError("this key only reads: import needs one that writes")
        read = Reader(source, theirs, http, sleep)
        users = list(dict.fromkeys(args.sources)) if args.sources else list(source.users(read))
        into = args.user or ("me" if me.space == "personal" else None)
        if into and len(users) != 1:
            raise Usage(
                f"{_plural(len(users), 'user')} in {source.name} and one app user to put them "
                "in: name one source user with --from"
            )
        if not users:
            console.line(f"{source.name} holds no users with this key: nothing to import.")
            return 0

        doing = "Dry run: reading" if args.dry_run else "Importing"
        console.line(f"{doing} {source.name} into {described(me)}.")
        importing = _Importing(console, args.dry_run)
        added = 0
        # With documents and memories both, a memory learned from a document imported here is
        # left out: memory learns its own from the same document.
        linking = len(kinds) > 1
        for at, user in enumerate(users):
            them = memory.user(into or app_user_for(user))
            learned: set[str] | None = set() if linking else None
            try:
                for kind in kinds:
                    added += importing.kind(source, read, user, them, kind, learned)
            except AuthenticationError:
                raise
            except (AlexeinError, ValueError, OSError) as error:
                raise OSError(_stopped_at(error, user, at, len(users))) from None
        if source.left_out and not args.sources:
            try:
                importing.skipped.update(dict(source.left_out(read)))
            except (ValueError, OSError) as error:
                console.line(f"Could not count what no user holds: {error}")

    left = ", ".join(f"{n} {why}" for why, n in importing.skipped.items())
    console.line(
        f"{'Would add' if args.dry_run else 'Added'} {_plural(added, 'item')} for "
        f"{_plural(len(users), 'app user')}{f'; left out {left}' if left else ''}."
        f"{' Nothing was added.' if args.dry_run else ''}"
    )
    if not into:
        console.line(
            "Each user's app user id is after its ->: your app sends it as X-Alexein-User."
        )
    return 0
