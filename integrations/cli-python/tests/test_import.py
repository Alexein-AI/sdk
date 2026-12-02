"""`alexein import mem0` and `alexein import supermemory` against Mem0 and Supermemory as their
references document them, and the memory API recorded: what is read, the items each record
becomes, the app user each user becomes, paging, rate limits, a second run, a dry run, and that
neither key is ever shown. The same as `@alexein/cli`'s `test/import.test.ts`, whose `rivals.ts`
says where each answer's shape comes from.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote

import httpx
import pytest
from conftest import Recorded, ok, wire

from alexein_cli import _parser, importing, main  # pyright: ignore[reportPrivateUsage]
from alexein_cli.ui import Console

ALEXEIN = "https://memory.test"
ALEXEIN_KEY = "tm_test_import"
MEM0_KEY = "m0-secret-0123456789"
SUPERMEMORY_KEY = "sm_secret_0123456789"
PROJECT = {
    "kind": "key",
    "writes": True,
    "org": "org_1",
    "org_name": "Acme",
    "project": "production",
    "project_name": "Production",
    "space": "project",
}
PERSONAL = {"kind": "key", "writes": True, "org": "org_1", "space": "personal"}

Answer = Callable[[httpx.Request], "httpx.Response | None"]


def mem0_memory(id: str, user: str, text: str, **more: Any) -> dict[str, Any]:
    return {
        "id": id,
        "memory": text,
        "user_id": user,
        "agent_id": None,
        "app_id": None,
        "session_id": None,
        "metadata": None,
        "categories": [],
        "created_at": "2026-07-01T12:00:00Z",
        "updated_at": "2026-07-01T12:00:00Z",
        "expiration_date": None,
        **more,
    }


ALICE = [
    mem0_memory(
        "f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
        "alice@example.com",
        "Moved to Lisbon for a job at Acme",
        categories=["work", "travel"],
        agent_id="support-bot",
        session_id="onboarding-7",
        metadata={"plan": "pro"},
        created_at="2026-09-14T09:30:00.864647-07:00",
        updated_at="2026-09-20T10:00:00Z",
    ),
    mem0_memory(
        "a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
        "alice@example.com",
        "Prefers vegetarian restaurants",
        expiration_date="2027-03-01",
    ),
    mem0_memory("0f2c1b6e-9a3d-4b18-8f77-1c2d3e4f5a6b", "alice@example.com", "   "),
]
ZOE = [mem0_memory("14e1b28a-2014-40ad-ac42-69c9ef42193d", "zoë.müller", "Allergic to nuts")]


def entity(id: str, name: str, kind: str) -> dict[str, Any]:
    stamp = "2026-07-01T12:00:00Z"
    return {"id": id, "name": name, "type": kind, "owner": "o", "created_at": stamp,
            "updated_at": stamp, "metadata": None}  # fmt: skip


ENTITIES = [
    {
        "count": 3,
        # As DRF writes it behind a proxy: http, and the whole URL. Only its query is followed.
        "next": "http://api.mem0.ai/v1/entities/?page=2",
        "previous": None,
        "results": [entity("1", "alice@example.com", "user"), entity("2", "support-bot", "agent")],
    },
    {
        "count": 4,
        "next": None,
        "previous": "x",
        "results": [entity("3", "zoë.müller", "user"), entity("4", "web", "app")],
    },
]


def sm_document(id: str, content: str | None, **more: Any) -> dict[str, Any]:
    return {
        "id": id,
        "title": "Meeting notes",
        "type": "text",
        "content": content,
        "summary": None,
        "metadata": {"source": "slack"},
        "url": None,
        "system": {
            "status": "done",
            "dreamingStatus": "done",
            "memoryCount": 0,
            "createdAt": "2026-01-15T10:30:00Z",
            "updatedAt": "2026-01-15T10:30:00Z",
        },
        **more,
    }


def sm_memory(id: str, text: str, **more: Any) -> dict[str, Any]:
    return {
        "id": id,
        "memory": text,
        "metadata": {},
        "isStatic": False,
        "isInference": False,
        "isLatest": True,
        "isForgotten": False,
        "version": 1,
        "system": {"createdAt": "2026-02-01T08:00:00Z", "updatedAt": "2026-02-01T08:00:00Z"},
        **more,
    }


NAMESPACES = {
    "namespaces": [
        {"id": "ns_1", "namespace": "user_4f8a", "documentCount": 2, "memoryCount": 2,
         "description": None, "system": {}},
        {"id": "ns_2", "namespace": "team/alpha", "documentCount": 0, "memoryCount": 1,
         "description": None, "system": {}},
    ],
    "pagination": {"currentPage": 1, "limit": 100, "totalItems": 2, "totalPages": 1,
                   "hasMore": False, "nextCursor": None},
}  # fmt: skip
HELD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "user_4f8a": {
        "documents": [
            sm_document("doc_abc123", "user: Sarah presented the Q3 roadmap.", system={
                "status": "done", "memoryCount": 1, "createdAt": "2026-01-15T10:30:00Z"}),
            # Failed before its text was published: its memories are imported, it is not.
            sm_document("conv_1", None, system={"status": "failed", "memoryCount": 1}),
        ],
        "memories": [
            sm_memory("mem_1", "The user works in design", isStatic=True),  # from doc_abc123
            sm_memory("mem_2", "The user is preparing a launch", isInference=True),
            sm_memory("mem_3", "The user prefers email to calls"),  # from no document
            sm_memory("mem_4", "The user's review moved to Friday"),  # from conv_1
        ],
    },
    "team/alpha": {"memories": [sm_memory("mem_9", "The team ships on Fridays")]},
}  # fmt: skip
# Which memories each document's `include=memories` answers with.
LEARNED = {"doc_abc123": ["mem_1"], "conv_1": ["mem_4"]}
# What the support bot said, kept under its agent_id with no user_id.
AGENT_ONLY = [
    mem0_memory("5b1d0c2e-1111", "", "Offers a refund first", user_id=None, agent_id="support-bot"),
    mem0_memory("5b1d0c2e-2222", "", "Answers in the customer's language", user_id=None,
                agent_id="support-bot"),
]  # fmt: skip
# A memory the web app holds for itself, with no user and no agent.
APP_ONLY = [
    mem0_memory("6c2e1d3f-3333", "", "Support hours are 9 to 5", user_id=None, app_id="web")
]


def mem0(
    by_user: dict[str, list[dict[str, Any]]] | None = None,
    entities: list[dict[str, Any]] | None = None,
) -> Answer:
    held = {"alice@example.com": ALICE, "zoë.müller": ZOE} if by_user is None else by_user
    listed = ENTITIES if entities is None else entities

    def answering(request: httpx.Request) -> httpx.Response | None:
        if request.url.host != "api.mem0.ai":
            return None
        query = parse_qs(request.url.query.decode())
        page = int(query.get("page", ["1"])[0])
        if request.method == "GET" and request.url.path == "/v1/entities/":
            return ok(listed[page - 1])
        if request.method == "POST" and request.url.path == "/v3/memories/":
            filters = json.loads(request.content)["filters"]
            everyone = [m for ms in held.values() for m in ms] + AGENT_ONLY + APP_ONLY
            [(field_name, value)] = filters.items()
            every = (
                held.get(value, [])
                if field_name == "user_id"
                else [m for m in everyone if m.get(field_name) == value]
            )
            size = int(query.get("page_size", ["100"])[0])
            more = page * size < len(every)
            following = f"https://api.mem0.ai/v3/memories/?page={page + 1}" if more else None
            results = every[(page - 1) * size : page * size]
            return ok(
                {"count": len(every), "next": following, "previous": None, "results": results}
            )
        return None

    return answering


def supermemory(held: dict[str, dict[str, list[dict[str, Any]]]] | None = None) -> Answer:
    holding = HELD if held is None else held

    def answering(request: httpx.Request) -> httpx.Response | None:
        if request.url.host != "api.supermemory.ai":
            return None
        if request.method == "GET" and request.url.path == "/namespaces":
            return ok(NAMESPACES)
        parts = request.url.raw_path.decode().split("?")[0].split("/")
        if request.method == "GET" and len(parts) == 5 and parts[3] == "document":
            held_here = holding.get(unquote(parts[2]), {})
            document_id = unquote(parts[4])
            documents = [d for d in held_here.get("documents", []) if d["id"] == document_id]
            linked = LEARNED.get(document_id, [])
            memories = [m for m in held_here.get("memories", []) if m["id"] in linked]
            wanted = request.url.params.get("include", "").split(",")
            more = {"memories": memories} if "memories" in wanted else {}
            return ok({**documents[0], **more}) if documents else ok({"error": "?"}, 404)
        if request.method == "POST" and len(parts) == 5 and parts[1] == "ns":
            namespace, kind = unquote(parts[2]), parts[4]
            records = holding.get(namespace, {}).get(kind, [])
            query = parse_qs(request.url.query.decode())
            size = int(query["limit"][0])
            start = int(query.get("cursor", ["c0"])[0][1:])
            following = f"c{start + size}" if start + size < len(records) else None
            first = "cursor" not in query
            return ok({
                "documents": records[start : start + size] if kind == "documents" else [],
                "chunks": [],
                "memories": records[start : start + size] if kind == "memories" else [],
                "pagination": {"currentPage": start // size + 1, "limit": size,
                               "totalItems": len(records) if first else 0, "totalPages": 0,
                               "hasMore": following is not None, "nextCursor": following},
            })  # fmt: skip
        return None

    return answering


def alexein(who: dict[str, Any] = PROJECT) -> Answer:
    def answering(request: httpx.Request) -> httpx.Response | None:
        if request.url.host != "memory.test":
            return None
        path = request.url.path
        if path == "/v2/me":
            return ok(who)
        if path == "/v2/memory/add":
            items = json.loads(request.content)["items"]
            added = [{"id": i["id"], "status": "queued"} for i in items]
            return ok({"items": added, "waiting": len(items)}, status=202)
        return ok()

    return answering


def slow(host: str, status: int, **headers: str) -> Answer:
    def answering(request: httpx.Request) -> httpx.Response | None:
        return ok({"detail": "slow down"}, status, **headers) if request.url.host == host else None

    return answering


class World:
    """Every request to Alexein, Mem0 and Supermemory, answered by the first that answers it,
    after any `before` answer queued for it (a 429, say) is used up."""

    def __init__(self, answers: Sequence[Answer], before: Sequence[Answer] = ()) -> None:
        self.answers = list(answers)
        self.before = list(before)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        for i, early in enumerate(self.before):
            answered = early(request)
            if answered is not None:
                del self.before[i]
                return answered
        for answer in self.answers:
            answered = answer(request)
            if answered is not None:
                return answered
        return ok({"detail": "no route"}, 404)


def run(
    monkeypatch: pytest.MonkeyPatch,
    argv: Sequence[str],
    world: World,
    env: dict[str, str] | None = None,
) -> tuple[int, str, Recorded, list[float]]:
    recorded = wire(monkeypatch, world)
    shell = _Shell({
        "ALEXEIN_API_KEY": ALEXEIN_KEY,
        "ALEXEIN_API_URL": ALEXEIN,
        "MEM0_API_KEY": MEM0_KEY,
        "SUPERMEMORY_API_KEY": SUPERMEMORY_KEY,
        **(env or {}),
    })  # fmt: skip
    console = Console(out=lambda _: None)
    waited: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(recorded))
    args = _parser().parse_args(["import", *argv])
    code = importing.run(args, console, lambda: None, shell, http, waited.append)
    return code, "\n".join(console.said), recorded, waited


class _Shell:
    def __init__(self, env: dict[str, str]) -> None:
        self.home = Path("/nowhere")
        self.platform = "linux"
        self.env = {"ALEXEIN_CONFIG_DIR": "/nowhere/config", **env}

    def has(self, command: str) -> bool:
        return False

    def run(self, command: str, args: Sequence[str], stdin: str | None = None) -> Any:
        raise AssertionError("no keychain in these tests")


Schema = dict[str, Any]
CONTRACT = json.loads((Path(__file__).parents[3] / "contract" / "openapi.json").read_text())
ADD_SCHEMA: Schema = CONTRACT["components"]["schemas"]["Add"]
JSON_TYPES = {"string": str, "array": list, "object": dict, "boolean": bool, "null": type(None)}


def _resolve(schema: Schema) -> Schema:
    ref = schema.get("$ref")
    return _resolve(CONTRACT["components"]["schemas"][ref.split("/")[-1]]) if ref else schema


def misfit(schema: Schema, value: Any, where: str = "item") -> str:
    """Why `value` does not fit `schema` from the API's contract, or "" when it does."""
    s = _resolve(schema)
    if "anyOf" in s:
        fits = any(not misfit(each, value, where) for each in s["anyOf"])
        return "" if fits else f"{where}: {json.dumps(value)[:80]}"
    if "type" in s and s["type"] in JSON_TYPES and not isinstance(value, JSON_TYPES[s["type"]]):
        return f"{where}: not {s['type']}"
    if isinstance(value, str):
        if len(value) > s.get("maxLength", len(value)) or len(value) < s.get("minLength", 0):
            return f"{where}: length {len(value)}"
        if "pattern" in s and not re.search(s["pattern"], value):
            return f"{where}: not {s['pattern']}"
        if "enum" in s and value not in s["enum"]:
            return f"{where}: not one of {s['enum']}"
    if isinstance(value, list):
        if len(value) > s.get("maxItems", len(value)):
            return f"{where}: over {s['maxItems']} items"
        return next(
            (
                w
                for i, v in enumerate(value)
                if (w := misfit(s.get("items", {}), v, f"{where}[{i}]"))
            ),
            "",
        )
    if isinstance(value, dict) and "properties" in s:
        for name in s.get("required", []):
            if name not in value:
                return f"{where}.{name}: missing"
        for name, v in value.items():
            if name not in s["properties"]:
                return f"{where}.{name}: not in the contract"
            if why := misfit(s["properties"][name], v, f"{where}.{name}"):
                return why
    return ""


def adds(recorded: Recorded) -> list[httpx.Request]:
    return [r for r in recorded.requests if r.url.path == "/v2/memory/add"]


def items(recorded: Recorded) -> list[dict[str, Any]]:
    return [item for r in adds(recorded) for item in json.loads(r.content)["items"]]


def at(recorded: Recorded, host: str) -> list[httpx.Request]:
    return [r for r in recorded.requests if r.url.host == host]


def line(request: httpx.Request) -> str:
    return f"{request.method} {request.url.raw_path.decode()}"


# ---------------------------------------------------------------------------------- Mem0 --


def test_mem0_adds_every_users_memories_as_notes(monkeypatch: pytest.MonkeyPatch) -> None:
    code, said, recorded, _ = run(monkeypatch, ["mem0"], World([alexein(), mem0()]))
    assert code == 0
    read = at(recorded, "api.mem0.ai")
    # Every user Mem0 lists, page by page, and each one's memories.
    assert [line(r) for r in read][:4] == [
        "GET /v1/entities/",
        "GET /v1/entities/?page=2",
        "POST /v3/memories/?page=1&page_size=200",
        "POST /v3/memories/?page=1&page_size=200",
    ]
    # Then each agent's, app's and run's memories, only to count those with no user.
    assert [json.loads(r.content)["filters"] for r in read if r.method == "POST"] == [
        {"user_id": "alice@example.com"},
        {"user_id": "zoë.müller"},
        {"agent_id": "support-bot"},
        {"app_id": "web"},
    ]
    assert all(r.headers["authorization"] == f"Token {MEM0_KEY}" for r in read)
    zoe = importing.app_user_for("zoë.müller")
    assert zoe.startswith("u_") and len(zoe) == 34
    assert [r.headers["x-alexein-user"] for r in adds(recorded)] == ["alice@example.com", zoe]
    assert items(recorded)[:2] == [
        {
            "id": "mem0-f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
            "kind": "note",
            "text": "Moved to Lisbon for a job at Acme",
            "at": "2026-09-14T09:30:00.864647-07:00",
            "session": "onboarding-7",
            "about": ["category:work", "category:travel", "agent:support-bot"],
            "metadata": {
                "plan": "pro",
                "source": "mem0",
                "mem0_id": "f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
                "mem0_updated_at": "2026-09-20T10:00:00Z",
            },
        },
        {
            "id": "mem0-a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
            "kind": "note",
            "text": "Prefers vegetarian restaurants",
            "at": "2026-07-01T12:00:00Z",
            "expires": "2027-03-01",
            "metadata": {
                "source": "mem0",
                "mem0_id": "a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
                "mem0_updated_at": "2026-07-01T12:00:00Z",
            },
        },
    ]
    assert len(items(recorded)) == 3
    assert "Importing Mem0 into Acme/Production, reads and writes." in said
    assert "  alice@example.com -> alice@example.com  memories 3/3 read, 2 added" in said
    assert (
        "Added 3 items for 2 app users; left out 1 no text, 2 with an agent and no user, "
        "1 with an app or a run and no user." in said
    )
    for add in adds(recorded):
        assert misfit(ADD_SCHEMA, json.loads(add.content), "add") == ""
    assert MEM0_KEY not in json.dumps([dict(r.headers) for r in at(recorded, "memory.test")])


def test_mem0_twice_adds_the_same_items(monkeypatch: pytest.MonkeyPatch) -> None:
    first = run(monkeypatch, ["mem0"], World([alexein(), mem0()]))[2]
    second = run(monkeypatch, ["mem0"], World([alexein(), mem0()]))[2]
    assert items(second) == items(first)


def test_mem0_pages_and_rate_limits_are_waited_out(monkeypatch: pytest.MonkeyPatch) -> None:
    many = [mem0_memory(f"id-{n}", "dana", f"Fact {n}") for n in range(450)]
    world = World(
        [alexein(), mem0({"dana": many})],
        [slow("api.mem0.ai", 429, **{"Retry-After": "7"}), slow("api.mem0.ai", 503)],
    )
    code, said, recorded, waited = run(monkeypatch, ["mem0", "--from", "dana"], world)
    assert code == 0
    assert waited == [7, 2]
    pages = [r.url.params["page"] for r in at(recorded, "api.mem0.ai")]
    assert pages == ["1", "1", "1", "2", "3"]
    assert len(items(recorded)) == 450
    assert "  dana -> dana  memories 450/450" in said


def test_mem0_into_one_app_user_or_your_own(monkeypatch: pytest.MonkeyPatch) -> None:
    argv = ["mem0", "--from", "alice@example.com", "--user", "customer-42"]
    recorded = run(monkeypatch, argv, World([alexein(), mem0()]))[2]
    assert {r.headers["x-alexein-user"] for r in adds(recorded)} == {"customer-42"}

    code, said, recorded, _ = run(monkeypatch, ["mem0", "--user", "c"], World([alexein(), mem0()]))
    assert code == 2
    assert "2 users in Mem0 and one app user to put them in" in said
    assert adds(recorded) == []

    argv = ["mem0", "--from", "alice@example.com"]
    recorded = run(monkeypatch, argv, World([alexein(PERSONAL), mem0()]))[2]
    assert {r.headers["x-alexein-user"] for r in adds(recorded)} == {"me"}


def test_a_dry_run_adds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    world = World([alexein({**PROJECT, "writes": False}), mem0()])
    code, said, recorded, _ = run(monkeypatch, ["mem0", "--dry-run"], world)
    assert code == 0
    assert adds(recorded) == []
    assert '"id": "mem0-f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c"' in said
    assert (
        "Would add 3 items for 2 app users; left out 1 no text, 2 with an agent and no user, "
        "1 with an app or a run and no user." in said
    )

    code, said, recorded, _ = run(monkeypatch, ["mem0"], world)
    assert code == 1
    assert "this key only reads" in said
    assert at(recorded, "api.mem0.ai") == []


def test_no_key_is_ever_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    refused = World([alexein(), lambda r: ok({"detail": "Invalid token"}, 401)])
    code, said, _, _ = run(monkeypatch, ["mem0"], refused)
    assert code == 1
    assert "Mem0 refused the key in MEM0_API_KEY (401)" in said

    def echoes(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text=f"bad request for Token {MEM0_KEY}")

    code, said, _, _ = run(monkeypatch, ["mem0"], World([alexein(), echoes]))
    assert code == 1
    assert "Mem0 answered 400 to /v1/entities/: bad request for Token ***" in said
    assert MEM0_KEY not in said and ALEXEIN_KEY not in said

    long_wait = World([alexein(), mem0()], [slow("api.mem0.ai", 429, **{"Retry-After": "3600"})])
    code, said, _, waited = run(monkeypatch, ["mem0"], long_wait)
    assert (code, waited) == (1, [])
    assert "Mem0 asks to wait 3600 s" in said

    code, said, _, _ = run(monkeypatch, ["mem0"], World([]), {"MEM0_API_KEY": ""})
    assert code == 2
    assert "set MEM0_API_KEY to your Mem0 API key" in said

    code, said, _, _ = run(monkeypatch, ["mem0"], World([]), {"MEM0_API_KEY": "m0-abc\x07def"})
    assert code == 2
    assert "MEM0_API_KEY holds a character no key has" in said
    assert "m0-abc" not in said


def test_mem0_says_where_it_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow_for_zoe(request: httpx.Request) -> httpx.Response | None:
        if request.url.path != "/v3/memories/":
            return None
        if json.loads(request.content)["filters"].get("user_id") != "zoë.müller":
            return None
        return ok({"detail": "slow down"}, 429, **{"Retry-After": "900"})

    code, said, recorded, _ = run(monkeypatch, ["mem0"], World([alexein(), mem0()], [slow_for_zoe]))
    assert code == 1
    assert [r.headers["x-alexein-user"] for r in adds(recorded)] == ["alice@example.com"]
    assert (
        'Mem0 asks to wait 900 s. Stopped at "zoë.müller" (user 2 of 2); what was added stays. '
        'To carry on, run it again with --from "zoë.müller".' in said
    )


def test_mem0_user_ids_are_read_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    listed = [
        {"count": 1, "next": None, "previous": None, "results": [entity("1", " bob ", "user")]}
    ]
    world = World([alexein(), mem0({" bob ": ALICE[:1]}, listed)])
    code, _, recorded, _ = run(monkeypatch, ["mem0"], world)
    assert code == 0
    assert json.loads(at(recorded, "api.mem0.ai")[1].content) == {"filters": {"user_id": " bob "}}
    users = [r.headers["x-alexein-user"] for r in adds(recorded)]
    assert users == [importing.app_user_for(" bob ")]


# --------------------------------------------------------------------------- Supermemory --


def test_supermemory_adds_documents_and_memories(monkeypatch: pytest.MonkeyPatch) -> None:
    soon = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=5), usegmt=True)
    world = World(
        [alexein(), supermemory()], [slow("api.supermemory.ai", 429, **{"Retry-After": soon})]
    )
    code, said, recorded, waited = run(monkeypatch, ["supermemory"], world)
    assert code == 0
    assert len(waited) == 1 and 3 < waited[0] <= 5
    read = at(recorded, "api.supermemory.ai")
    tail = "?limit=100&sort=createdAt&order=asc"
    assert [line(r) for r in read] == [
        "GET /namespaces?page=1&limit=100",
        "GET /namespaces?page=1&limit=100",
        f"POST /ns/user_4f8a/list/documents{tail}",
        "GET /ns/user_4f8a/document/doc_abc123?include=memories",
        f"POST /ns/user_4f8a/list/memories{tail}",
        f"POST /ns/team%2Falpha/list/documents{tail}",
        f"POST /ns/team%2Falpha/list/memories{tail}",
    ]
    assert json.loads(read[2].content) == {"include": {"content": True}}
    assert all(r.headers["authorization"] == f"Bearer {SUPERMEMORY_KEY}" for r in read)
    assert [r.headers["x-alexein-user"] for r in adds(recorded)] == [
        "user_4f8a",
        "user_4f8a",
        "team/alpha",
    ]
    assert items(recorded) == [
        {
            "id": "supermemory-doc-doc_abc123",
            "kind": "document",
            "text": "user: Sarah presented the Q3 roadmap.",
            "title": "Meeting notes",
            "at": "2026-01-15T10:30:00Z",
            # Its own `source` is kept; where it came from is `imported_from`.
            "metadata": {
                "source": "slack",
                "imported_from": "supermemory",
                "supermemory_id": "doc_abc123",
                "supermemory_type": "text",
            },
        },
        # mem_1 was learned from doc_abc123, mem_2 inferred and never confirmed: both left out.
        {
            "id": "supermemory-mem-mem_3",
            "kind": "note",
            "text": "The user prefers email to calls",
            "at": "2026-02-01T08:00:00Z",
            "metadata": {"imported_from": "supermemory", "supermemory_id": "mem_3"},
        },
        {
            "id": "supermemory-mem-mem_4",
            "kind": "note",
            "text": "The user's review moved to Friday",
            "at": "2026-02-01T08:00:00Z",
            "metadata": {"imported_from": "supermemory", "supermemory_id": "mem_4"},
        },
        {
            "id": "supermemory-mem-mem_9",
            "kind": "note",
            "text": "The team ships on Fridays",
            "at": "2026-02-01T08:00:00Z",
            "metadata": {"imported_from": "supermemory", "supermemory_id": "mem_9"},
        },
    ]
    assert "  user_4f8a -> user_4f8a  memories 4/4 read, 2 added" in said
    assert "  team/alpha -> team/alpha  documents 0/0 read, 0 added" in said
    assert (
        "Added 4 items for 2 app users; left out 1 no text, 1 learned from an imported document, "
        "1 inferred and never confirmed." in said
    )

    argv = ["supermemory", "--from", "user_4f8a", "--only", "memories"]
    code, _, recorded, _ = run(monkeypatch, argv, World([alexein(), supermemory()]))
    assert code == 0
    assert [r.url.path for r in at(recorded, "api.supermemory.ai")] == [
        "/ns/user_4f8a/list/memories"
    ]
    flags = [{k: v for k, v in i["metadata"].items() if k.endswith(("static", "inferred"))}
             for i in items(recorded)]  # fmt: skip
    assert [i["id"] for i in items(recorded)] == [f"supermemory-mem-mem_{n}" for n in (1, 2, 3, 4)]
    assert flags == [{"supermemory_static": True}, {"supermemory_inferred": True}, {}, {}]
    assert SUPERMEMORY_KEY not in said
    for add in adds(recorded):
        assert misfit(ADD_SCHEMA, json.loads(add.content), "add") == ""


def test_supermemory_document_gone_since_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    def gone(request: httpx.Request) -> httpx.Response | None:
        return ok({"error": "Not found"}, 404) if "/document/" in request.url.path else None

    world = World([alexein(), supermemory()], [gone])
    code, said, recorded, _ = run(monkeypatch, ["supermemory", "--from", "user_4f8a"], world)
    assert code == 0
    assert [i["id"] for i in items(recorded)] == [
        "supermemory-doc-doc_abc123",
        "supermemory-mem-mem_1",
        "supermemory-mem-mem_3",
        "supermemory-mem-mem_4",
    ]
    assert "Added 4 items for 1 app user" in said


def test_supermemory_cursor_and_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    memories = [sm_memory(f"mem_{n}", f"Memory {n}") for n in range(1234)]
    world = World([alexein(), supermemory({"big": {"memories": memories}})])
    argv = ["supermemory", "--from", "big", "--only", "memories"]
    code, said, recorded, _ = run(monkeypatch, argv, world)
    assert code == 0
    cursors = [r.url.params.get("cursor") for r in at(recorded, "api.supermemory.ai")]
    assert cursors == [None, *(f"c{n * 100}" for n in range(1, 13))]
    assert [len(json.loads(r.content)["items"]) for r in adds(recorded)] == [500, 500, 234]
    assert "  big -> big  memories 500/1234" in said

    def document(id: str, size: int) -> dict[str, Any]:
        return sm_document(id, "x" * size, title=id)

    held = [document("a", 400_000), document("b", 400_000), document("c", 400_000)]
    held.append(document("huge", 2_000_000))
    world = World([alexein(), supermemory({"ns": {"documents": held}})])
    argv = ["supermemory", "--from", "ns", "--only", "documents"]
    code, said, recorded, _ = run(monkeypatch, argv, world)
    assert code == 0
    titles = [[i["title"] for i in json.loads(r.content)["items"]] for r in adds(recorded)]
    assert titles == [["a", "b"], ["c"]]
    assert all(len(r.content) < 1_000_000 for r in adds(recorded))
    assert "left out 1 over 950 KB" in said

    code, said, _, _ = run(monkeypatch, ["supermemory", "--only", "chunks"], World([alexein()]))
    assert code == 2 and "--only takes documents or memories" in said


# ------------------------------------------------------------------------------- the command --


def test_the_command() -> None:
    console = Console(out=lambda _: None)
    assert main(["import", "zep"], console, lambda: None) == 2
    assert "import mem0, or import supermemory" in "\n".join(console.said)
    now = datetime(2026, 12, 1, 10, tzinfo=timezone.utc).timestamp()
    assert importing.retry_after("12", now) == 12
    assert importing.retry_after("Tue, 01 Dec 2026 10:00:30 GMT", now) == 30
    assert importing.retry_after("Tue, 01 Dec 2026 09:00:00 GMT", now) == 0
    assert importing.retry_after("1.5", now) == 1.5
    for garbage in ("soon", " ", "-5", "0x10", "inf", "Infinity", "1e3", "2026-12-01"):
        assert importing.retry_after(garbage, now) is None
    assert importing.app_user_for("auth0|5f7c") == "auth0|5f7c"
    assert importing.app_user_for(" padded").startswith("u_")
    assert importing.app_user_for("x" * 129).startswith("u_")
