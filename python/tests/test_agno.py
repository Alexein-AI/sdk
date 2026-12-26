# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false
# Agno is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group agno`.
"""`alexein.agno`, run inside Agno's own `Agent` - with a scripted model standing in for a
provider - against a recorded memory API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, async_memory, memory, ok

pytest.importorskip("agno")

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from pydantic import BaseModel

import alexein.agno as ag
from alexein._integration import UNAVAILABLE

pytestmark = pytest.mark.anyio


@dataclass
class Scripted(Model):
    """A model that answers from a script, one step a call: text, or tool calls as
    `[(name, arguments), ...]`. Keeps the messages and tools of every call."""

    id: str = "scripted"
    name: str | None = "Scripted"
    provider: str | None = "test"
    script: list[Any] = field(default_factory=list)
    calls: list[list[Any]] = field(default_factory=list)
    tools_seen: list[Any] = field(default_factory=list)

    def _next(self, messages: list[Any], tools: Any = None) -> ModelResponse:
        self.calls.append(list(messages))
        self.tools_seen.append(tools)
        step = self.script.pop(0)
        if isinstance(step, str):
            return ModelResponse(role="assistant", content=step)
        calls = [
            {
                "id": f"c{n}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
            for n, (name, args) in enumerate(step)
        ]
        return ModelResponse(role="assistant", tool_calls=calls)

    def invoke(self, messages: list[Any], *args: Any, tools: Any = None, **kw: Any) -> Any:
        return self._next(messages, tools)

    async def ainvoke(self, messages: list[Any], *args: Any, tools: Any = None, **kw: Any) -> Any:
        return self._next(messages, tools)

    def invoke_stream(self, messages: list[Any], *args: Any, **kw: Any) -> Iterator[Any]:
        yield self._next(messages, kw.get("tools"))

    async def ainvoke_stream(
        self, messages: list[Any], *args: Any, **kw: Any
    ) -> AsyncIterator[Any]:
        yield self._next(messages, kw.get("tools"))

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(answer_with: Any = answer, **options: Any) -> tuple[ag.AlexeinMemory, Any]:
    fail_open = not options.get("strict", False)
    client, recorded = memory(answer_with, fail_open=fail_open, integration="agno")
    return ag.AlexeinMemory(client, **options), recorded


def awired(answer_with: Any = answer, **options: Any) -> tuple[ag.AlexeinMemory, Any]:
    fail_open = not options.get("strict", False)
    client, recorded = async_memory(answer_with, fail_open=fail_open, integration="agno")
    return ag.AlexeinMemory(client, **options), recorded


def agent(mem: ag.AlexeinMemory, model: Scripted, *, asynchronous: bool = False, **more: Any):
    return Agent(
        name="Assistant",
        model=model,
        instructions=mem.instructions(more.pop("instructions", "Be brief.")),
        tools=more.pop("tools", []),
        pre_hooks=[mem.arecall if asynchronous else mem.recall],
        post_hooks=[mem.aremember if asynchronous else mem.remember],
        **more,
    )


def told(call: list[Any]) -> str:
    """The system message of a model call."""
    return next((m.content for m in call if m.role == "system"), "") or ""


def turn(mem: ag.AlexeinMemory, model: Scripted, said: Any = "Where do I live?", **run: Any):
    run.setdefault("user_id", "dana")
    run.setdefault("session_id", "conv-7")
    return agent(mem, model, tools=run.pop("tools", [])).run(said, **run)


# ------------------------------------------------------------------- recall and remember --


def test_a_run_is_recalled_before_the_model_and_saved_after():
    mem, recorded = wired()
    model = Scripted(script=["You live in Lisbon."])

    result = turn(mem, model)

    assert result.status == RunStatus.completed and result.content == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    (call,) = model.calls
    assert told(call).startswith("Be brief.\n\nWhat you remember")
    assert "- Dana lives in Lisbon." in told(call)
    assert [m.content for m in call if m.role == "user"] == ["Where do I live?"]
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}


async def test_arun_with_an_async_client():
    mem, recorded = awired()
    model = Scripted(script=["You live in Lisbon."])
    result = await agent(mem, model, asynchronous=True).arun(
        "Where do I live?", user_id="dana", session_id="conv-7"
    )
    assert result.content == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert "- Dana lives in Lisbon." in told(model.calls[0])
    assert recorded.bodies("add")[0]["items"][1]["author"] == "Assistant"


async def test_arun_with_a_sync_client_runs_it_off_the_loop():
    mem, recorded = wired()
    model = Scripted(script=[[("memory_search", {"query": "home"})], "Lisbon."])
    result = await agent(mem, model, asynchronous=True, tools=[mem.tools()]).arun(
        "Where do I live?", user_id="dana"
    )
    assert result.content == "Lisbon."
    assert recorded.routes() == ["search", "search", "add"]


def test_a_tool_loop_searches_once_and_every_call_has_the_memory():
    mem, recorded = wired()
    model = Scripted(script=[[("memory_open", {"ref": "mem_f1"})], "Lisbon."])
    turn(mem, model, tools=[mem.tools()])
    assert recorded.routes() == ["search", "open", "add"]  # recall, the tool, remember
    assert all("Dana lives in Lisbon." in told(c) for c in model.calls)
    assert [i["role"] for i in recorded.bodies("add")[0]["items"]] == ["user", "assistant"]


def test_a_streamed_run_is_recalled_and_saved():
    mem, recorded = wired()
    model = Scripted(script=["Lisbon."])
    events = agent(mem, model).run("Where do I live?", user_id="dana", stream=True)
    for _ in events:
        pass
    assert recorded.routes() == ["search", "add"]
    assert recorded.bodies("add")[0]["items"][1]["text"] == "Lisbon."


def test_memory_never_lands_in_the_history():
    mem, recorded = wired()
    model = Scripted(script=["Hello.", "Lisbon."])
    db = InMemoryDb()
    helper = agent(mem, model, db=db, add_history_to_context=True)
    helper.run("Hi", user_id="dana", session_id="conv-7")
    helper.run("Where do I live?", user_id="dana", session_id="conv-7")
    history = [m for m in model.calls[1] if m.role != "system"]
    assert [m.content for m in history] == ["Hi", "Hello.", "Where do I live?"]
    stored = helper.get_session_messages(session_id="conv-7")
    said = [m.content for m in stored if m.role != "system"]
    assert said == ["Hi", "Hello.", "Where do I live?", "Lisbon."]
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]


def test_saving_the_same_run_twice_saves_the_same_ids():
    mem, recorded = wired()
    helper = agent(mem, Scripted(script=["Lisbon.", "Lisbon."]))
    result = helper.run("Where do I live?", user_id="dana", session_id="conv-7")
    mem.remember(result, SimpleNamespace(user_id="dana"), helper)  # type: ignore[arg-type]
    helper.run("Where do I live?", user_id="dana", session_id="conv-7")
    first, again, another = recorded.bodies("add")
    ids = [[i["id"] for i in body["items"]] for body in (first, again, another)]
    assert ids[0] == ids[1] != ids[2]


class Place(BaseModel):
    city: str


def test_structured_output_is_saved_as_json():
    mem, recorded = wired()
    model = Scripted(script=['{"city": "Lisbon"}'])
    result = agent(mem, model, output_schema=Place).run("Where?", user_id="dana")
    assert result.content == Place(city="Lisbon")
    assert json.loads(recorded.bodies("add")[0]["items"][1]["text"]) == {"city": "Lisbon"}


def test_what_memory_found_is_never_filled_from_the_run():
    """Agno fills `{name}` and `$name` in the system message; a remembered text must not be."""
    said = "Keep {api_key} and $api_key out, and {user_id} too: costs $5."
    found = {**EMPTY_SEARCH, "memories": [{"type": "known", "text": said}]}
    mem, _ = wired(lambda request: ok(found, status=202 if "add" in request.url.path else 200))
    model = Scripted(script=["Noted."])
    run = agent(mem, model, instructions="Be brief, {user_id}.", dependencies={"api_key": "S3CR3T"})
    run.run("What did I say?", user_id="dana", session_id="conv-7")
    system = told(model.calls[0])
    assert system.startswith("Be brief, dana.")
    assert "S3CR3T" not in system and "dana too" not in system
    assert said in system.replace("\u2060", "")


def test_a_user_with_no_memory_yet_recalls_nothing():
    mem, _ = wired(lambda r: ok(EMPTY_SEARCH) if r.url.path.endswith("search") else answer(r))
    model = Scripted(script=["Hello."])
    turn(mem, model)
    assert told(model.calls[0]) == "Be brief."


def test_your_instructions_as_a_list_or_a_function_keep_theirs():
    mem, _ = wired()

    def yours(run_context: Any) -> list[str]:
        return ["Be brief.", f"The user is {run_context.user_id}."]

    for given in (["Be brief.", "The user is dana."], yours):
        model = Scripted(script=["Hi."])
        agent(mem, model, instructions=given).run("Where do I live?", user_id="dana")
        system = told(model.calls[0])
        assert "- Be brief.\n- The user is dana." in system
        assert "Dana lives in Lisbon." in system


async def test_an_async_function_of_yours_is_awaited():
    mem, _ = awired()

    async def yours() -> str:
        return "Be brief."

    model = Scripted(script=["Hi."])
    await agent(mem, model, asynchronous=True, instructions=yours).arun("Hi", user_id="dana")
    assert told(model.calls[0]).startswith("Be brief.\n\nWhat you remember")


def test_recall_without_the_instructions_says_so(caplog: pytest.LogCaptureFixture):
    mem, _ = wired()
    model = Scripted(script=["Hi."])
    helper = Agent(model=model, instructions="Be brief.", pre_hooks=[mem.recall])
    helper.run("Where do I live?", user_id="dana")
    assert "instructions=memory.instructions" in caplog.text
    assert "Lisbon" not in told(model.calls[0])


# ------------------------------------------------------------------------- whose memory --


def test_whose_memory_comes_from_the_run():
    mem, recorded = wired()
    turn(mem, Scripted(script=["Hi."]), user_id="sam")
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"sam"}


def test_or_from_the_agent():
    mem, recorded = wired()
    helper = agent(mem, Scripted(script=["Hi."]), user_id="dana")
    helper.run("Where do I live?")
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}


def test_a_memory_made_for_one_user_reads_only_theirs():
    mem, recorded = wired(user_id="dana")
    turn(mem, Scripted(script=["Hi."]), user_id="sam", tools=[mem.tools()])
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    with pytest.raises(ValueError, match="app user id"):
        ag.AlexeinMemory(user_id=" dana")


def test_without_a_user_the_run_stops():
    mem, recorded = wired()
    helper = agent(mem, Scripted(script=["Hi."]))
    result = helper.run("Where do I live?")
    assert result.status == RunStatus.error
    assert "whose memory" in str(result.content)
    assert recorded.requests == []


def test_requests_say_they_came_from_agno():
    mem, recorded = wired()
    turn(mem, Scripted(script=["Hi."]))
    assert recorded.last.headers["user-agent"].endswith(" agno")


def test_a_long_message_is_searched_by_its_end():
    mem, recorded = wired()
    turn(mem, Scripted(script=["Lisbon."]), "x" * 2500 + " Where do I live?")
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


# ------------------------------------------------------------------------------- tools --

CALLS = [
    ("memory_search", {"query": "home"}),
    ("memory_open", {"ref": "mem_f1"}),
    ("memory_add", {"text": "Prefers trains."}),
]


def tool_outputs(tools: Any, **run: Any) -> list[str]:
    """A model that calls every tool once, then stops: what each call returned."""
    model = Scripted(script=[CALLS, "Done."])
    run.setdefault("user_id", "dana")
    run.setdefault("session_id", "conv-7")
    Agent(model=model, tools=[tools]).run("x", **run)
    return [m.content for m in model.calls[1] if m.role == "tool"]


def test_tools_read_the_user_from_the_run_never_from_the_model():
    mem, recorded = wired()
    search, opened, added = tool_outputs(mem.tools(write=True))
    assert "- Dana lives in Lisbon." in search
    assert search.endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert opened.startswith("Dana moved to Lisbon for a job at Acme.\n\nLearned from:")
    assert added == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]


def test_the_tools_the_model_is_offered():
    mem, _ = wired()
    model = Scripted(script=["Hi."])
    Agent(model=model, tools=[mem.tools(write=True)]).run("x", user_id="dana")
    offered = [t["function"] for t in model.tools_seen[0]]
    by_name = {t["name"]: t for t in offered}
    assert sorted(by_name) == ["memory_add", "memory_open", "memory_search"]
    assert by_name["memory_search"]["description"].startswith("Search what you remember about")
    assert {name: list(t["parameters"]["properties"]) for name, t in by_name.items()} == {
        "memory_search": ["query"],
        "memory_open": ["ref"],
        "memory_add": ["text"],
    }
    assert "user" not in json.dumps(offered).replace("this user", "")
    assert list(ag.AlexeinTools(mem).functions) == ["memory_search", "memory_open"]


async def test_the_tools_under_arun():
    mem, recorded = awired()
    model = Scripted(script=[CALLS, "Done."])
    await Agent(model=model, tools=[mem.tools(write=True)]).arun("x", user_id="dana")
    outputs = [m.content for m in model.calls[1] if m.role == "tool"]
    assert "- Dana lives in Lisbon." in outputs[0] and outputs[2] == "Saved."
    assert recorded.routes() == ["search", "open", "add"]


def test_the_models_own_mistakes_go_back_to_it():
    """A bad request from the model is the model's to fix: it is told, and the run goes on."""

    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    mem, _ = wired(strict)
    model = Scripted(script=[[("memory_open", {"ref": ""})], "Sorry."])
    result = Agent(model=model, tools=[mem.tools()]).run("x", user_id="dana")
    (output,) = [m.content for m in model.calls[1] if m.role == "tool"]
    assert result.content == "Sorry."
    assert output == "That did not work: `ref` must not be empty"


# ---------------------------------------------------------------------- when memory fails --


def test_a_run_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    mem, recorded = wired(down)
    model = Scripted(script=["Still here."])
    result = turn(mem, model)
    assert result.status == RunStatus.completed and result.content == "Still here."
    assert told(model.calls[0]) == "Be brief."
    assert recorded.routes()[-1] == "add"  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


def test_tools_tell_the_model_memory_is_down():
    mem, _ = wired(down)
    assert set(tool_outputs(mem.tools(write=True))) == {UNAVAILABLE}


def test_strict_ends_the_run_instead():
    mem, recorded = wired(down, strict=True)
    model = Scripted(script=["Hi."])
    result = turn(mem, model)
    assert result.status == RunStatus.error and "rebuilding" in str(result.content)
    assert model.calls == [] and "add" not in recorded.routes()


def test_a_wrong_key_ends_the_run_even_so():
    mem, _ = wired(lambda r: ok({"detail": "bad key"}, status=401))
    model = Scripted(script=["Hi."])
    result = turn(mem, model)
    assert result.status == RunStatus.error and "bad key" in str(result.content)
    assert model.calls == []


def test_importing_needs_no_key():
    """The module made its default memory on import, with no key set (conftest clears it)."""
    assert ag.recall.__self__ is ag.remember.__self__  # type: ignore[attr-defined]
    assert list(ag.memory_tools(write=True).functions) == [
        "memory_search",
        "memory_open",
        "memory_add",
    ]
    assert list(ag.AlexeinTools().functions) == ["memory_search", "memory_open"]


# `fast`, the old name for `check` the other way round, is still taken: `fast=False` asks for it.
@pytest.mark.parametrize(
    ("given", "check"),
    [
        ({}, False),
        ({"fast": False}, True),
        ({"fast": True}, False),
        ({"check": True, "fast": True}, True),
    ],
)
def test_check_and_fast_its_old_name(given: dict[str, Any], check: bool):
    assert ag.AlexeinMemory(**given).check is check
