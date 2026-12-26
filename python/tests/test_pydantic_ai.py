# pyright: reportMissingImports=false
# Pydantic AI and CrewAI are never installed together (see pyproject.toml): these run with
# `uv sync --no-default-groups --group dev --group pydantic-ai`.
"""`alexein.pydantic_ai`, run inside Pydantic AI's own agent - with its function model standing
in for a provider - against a recorded memory API."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import anyio
import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, async_memory, ok

pytest.importorskip("pydantic_ai")

from pydantic import BaseModel
from pydantic_ai import (
    Agent,
    DeferredToolRequests,
    DeferredToolResults,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

import alexein.pydantic_ai as pa
from alexein import AuthenticationError, ServiceUnavailableError
from alexein._integration import UNAVAILABLE

pytestmark = pytest.mark.anyio

Reply = list[Any]  # one model response: text, or tool calls


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(answer_with: Any = answer, **options: Any) -> tuple[pa.AlexeinMemory, Any]:
    strict = options.get("strict", False)
    client, recorded = async_memory(answer_with, fail_open=not strict, integration="pydantic-ai")
    return pa.AlexeinMemory(client, **options), recorded


class Scripted:
    """A model that answers each request with the next of `replies`, and keeps what it saw."""

    def __init__(self, *replies: Reply) -> None:
        self.replies = list(replies)
        self.calls: list[list[ModelMessage]] = []
        self.infos: list[AgentInfo] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.calls.append(messages)
        self.infos.append(info)
        parts = [TextPart(p) if isinstance(p, str) else p for p in self.replies.pop(0)]
        return ModelResponse(parts=parts)

    async def stream(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        """The same, streamed: text replies only."""
        self.calls.append(messages)
        self.infos.append(info)
        for text in self.replies.pop(0):
            yield text

    def model(self) -> FunctionModel:
        return FunctionModel(self, stream_function=self.stream)


def said(messages: list[ModelMessage]) -> str:
    """Everything the requests of a model call say, in order, as one text."""
    texts: list[str] = []
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            content = getattr(part, "content", None)
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                texts += [c if isinstance(c, str) else getattr(c, "content", "") for c in content]
    return "\n".join(t for t in texts if isinstance(t, str))


def call(name: str, args: Any, call_id: str) -> ToolCallPart:
    return ToolCallPart(name, args, tool_call_id=call_id)


def agent(mem: pa.AlexeinMemory, model: Any, **kwargs: Any) -> Agent[Any, Any]:
    return Agent(model, name="Assistant", instructions="Be brief.", capabilities=[mem], **kwargs)


DANA = pa.MemoryDeps(user_id="dana", session_id="conv-7")


# ------------------------------------------------------------------- recall and remember --


async def test_a_run_is_recalled_before_the_model_and_saved_after():
    mem, recorded = wired()
    model = Scripted(["You live in Lisbon."])

    result = await agent(mem, model.model()).run("Where do I live?", deps=DANA)

    assert result.output == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    (seen,) = model.calls
    text = said(seen)
    assert "What you remember about this user" in text
    # As data, just before the user's words.
    assert text.index("- Dana lives in Lisbon.") < text.index("Where do I live?")
    assert "<memory>" in text and "Lisbon" not in (model.infos[0].instructions or "")
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}


async def test_what_was_recalled_stays_in_the_runs_messages():
    mem, _ = wired()
    result = await agent(mem, Scripted(["Lisbon."]).model()).run("Where do I live?", deps=DANA)
    (part,) = [
        p
        for m in result.new_messages()
        if isinstance(m, ModelRequest)
        for p in m.parts
        if isinstance(p, pa.MemoryPart)
    ]
    assert part.kind == "alexein.memory"
    assert "- Dana lives in Lisbon." in part.content


async def test_a_tool_loop_searches_once_and_every_call_has_the_memory():
    mem, recorded = wired()
    model = Scripted([call("memory_open", {"ref": "mem_f1"}, "c1")], ["Lisbon."])
    await agent(mem, model.model()).run("Where do I live?", deps=DANA)
    assert recorded.routes() == ["search", "open", "add"]  # recall, the tool, remember
    assert all("Dana lives in Lisbon." in said(c) for c in model.calls)
    assert [i["role"] for i in recorded.bodies("add")[0]["items"]] == ["user", "assistant"]


async def test_a_conversation_continued_recalls_each_prompt_and_keeps_its_session():
    mem, recorded = wired()
    model = Scripted(["Hello."], ["Lisbon."])
    ai = agent(mem, model.model())
    deps = pa.MemoryDeps("dana")  # no session: the conversation is the session
    first = await ai.run("Hi", deps=deps)
    second = await ai.run("Where do I live?", deps=deps, message_history=first.all_messages())
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]
    sessions = [{i["session"] for i in b["items"]} for b in recorded.bodies("add")]
    assert sessions == [{first.conversation_id}, {first.conversation_id}]
    assert second.conversation_id == first.conversation_id
    assert recorded.bodies("add")[1]["items"][0]["text"] == "Where do I live?"


async def test_run_sync_and_streamed_runs_are_remembered_too():
    mem, recorded = wired()
    model = Scripted(["Lisbon."], ["Porto."], ["Faro."])
    ai = agent(mem, model.model())
    async with ai.run_stream("Where do I live?", deps=DANA) as streamed:
        assert await streamed.get_output() == "Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.bodies("add")[0]["items"][1]["text"] == "Lisbon."
    async with ai.run_stream_events("And now?", deps=DANA) as stream:
        events = [e async for e in stream]
    assert events and recorded.routes() == ["search", "add", "search", "add"]
    async with ai.iter("And then?", deps=DANA) as run:
        async for _ in run:
            pass
    assert run.result is not None and recorded.routes()[-2:] == ["search", "add"]
    assert len(recorded.bodies("add")) == 3


def test_run_sync():
    mem, recorded = wired()
    result = agent(mem, Scripted(["Lisbon."]).model()).run_sync("Where do I live?", deps=DANA)
    assert result.output == "Lisbon." and recorded.routes() == ["search", "add"]


class Place(BaseModel):
    city: str


async def test_structured_output_is_saved_as_json():
    mem, recorded = wired()
    model = TestModel(custom_output_args={"city": "Lisbon"})
    ai = Agent(model, output_type=Place, capabilities=[pa.AlexeinMemory(mem.client, tools=False)])
    await ai.run("Where?", deps=DANA)
    assert json.loads(recorded.bodies("add")[0]["items"][1]["text"]) == {"city": "Lisbon"}


@pytest.mark.parametrize(
    "searched",
    [lambda r: ok(EMPTY_SEARCH), lambda r: ok({"detail": "no such user"}, status=404)],
    ids=["empty", "unknown user"],
)
async def test_a_user_with_no_memory_yet_recalls_nothing(searched: Callable[..., Any]):
    mem, _ = wired(lambda r: searched(r) if r.url.path.endswith("search") else answer(r))
    model = Scripted(["Hello."])
    await agent(mem, model.model()).run("Where do I live?", deps=DANA)
    assert "<memory>" not in said(model.calls[0])


@dataclass
class Yours:
    """Deps the developer already had, given a `user_id`."""

    user_id: str
    plan: str = "pro"


@pytest.mark.parametrize("deps", [Yours("dana"), {"user_id": "dana"}], ids=["object", "dict"])
async def test_any_deps_with_a_user_id_will_do(deps: Any):
    mem, recorded = wired()
    result = await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=deps)
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"][0]["session"] == result.conversation_id


async def test_without_a_user_id_the_run_stops_before_the_model():
    mem, recorded = wired()
    model = Scripted(["Hi."])
    with pytest.raises(ValueError, match="whose memory"):
        await agent(mem, model.model()).run("Hi", deps=None)
    assert recorded.requests == [] and model.calls == []


async def test_requests_say_they_came_from_pydantic_ai():
    mem, recorded = wired()
    await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=DANA)
    assert recorded.last.headers["user-agent"].endswith(" pydantic-ai")


async def test_a_long_message_is_searched_by_its_end():
    mem, recorded = wired()
    asked = "x" * 2500 + " Where do I live?"
    await agent(mem, Scripted(["Lisbon."]).model()).run(asked, deps=DANA)
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


async def test_recall_and_save_can_be_turned_off():
    mem, recorded = wired(recall=False, save=False)
    await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=DANA)
    assert recorded.requests == []


async def test_a_run_paused_for_an_approval_saves_nothing_and_its_resumption_saves_the_turn():
    mem, recorded = wired()
    model = Scripted([call("send", {"to": "sam"}, "c1")], ["Sent."])
    ai = agent(mem, model.model(), output_type=[str, DeferredToolRequests])

    @ai.tool_plain(requires_approval=True)
    def send(to: str) -> str:
        return f"sent to {to}"

    paused = await ai.run("Email Sam", deps=DANA)
    assert isinstance(paused.output, DeferredToolRequests)
    assert recorded.routes() == ["search"]

    approved = DeferredToolResults(approvals={"c1": True})
    await ai.run(deps=DANA, message_history=paused.all_messages(), deferred_tool_results=approved)
    assert recorded.routes() == ["search", "add"]  # resumed: recalled when it was asked
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"]) for i in items] == [
        ("user", "Email Sam"),
        ("assistant", "Sent."),
    ]


async def test_a_second_memory_given_to_a_run_takes_the_agents_place():
    mem, recorded = wired()
    other, theirs = wired()
    await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=DANA, capabilities=[other])
    assert recorded.requests == [] and theirs.routes() == ["search", "add"]


# ------------------------------------------------------------------------------- tools --

CALLS = [
    call("memory_search", {"query": "home"}, "c1"),
    call("memory_open", {"ref": "mem_f1"}, "c2"),
    call("memory_add", {"text": "Prefers trains."}, "c3"),
]


def returned(messages: list[ModelMessage]) -> dict[str, str]:
    """What each tool call returned, by its call id."""
    return {
        p.tool_call_id: str(p.content)
        for m in messages
        if isinstance(m, ModelRequest)
        for p in m.parts
        if isinstance(p, ToolReturnPart)
    }


async def tool_outputs(mem: pa.AlexeinMemory, deps: Any = DANA) -> dict[str, str]:
    """A model that calls every tool once, then stops: what each call returned."""
    model = Scripted(CALLS, ["Done."])
    ai = Agent(model.model(), toolsets=[mem.toolset(write=True)])
    await ai.run("x", deps=deps)
    return returned(model.calls[1])


async def test_tools_read_the_user_from_the_run_never_from_the_model():
    mem, recorded = wired()
    outputs = await tool_outputs(mem)
    assert "- Dana lives in Lisbon." in outputs["c1"]
    assert outputs["c1"].endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert outputs["c2"].startswith("Dana moved to Lisbon for a job at Acme.\n\nLearned from:")
    assert outputs["c3"] == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]


async def test_the_capability_offers_the_read_tools_and_write_adds_memory_add():
    for options, names in [
        ({}, ["memory_search", "memory_open"]),
        ({"write": True}, ["memory_search", "memory_open", "memory_add"]),
        ({"tools": False}, []),
    ]:
        mem, _ = wired(**options)
        model = Scripted(["Hi."])
        await agent(mem, model.model()).run("Hi", deps=DANA)
        tools = model.infos[0].function_tools
        assert [t.name for t in tools] == names
        assert all("user" not in json.dumps(t.parameters_json_schema) for t in tools)
        if tools:
            assert (tools[0].description or "").startswith(
                "Search what you remember about this user"
            )
            assert "plain language" in json.dumps(tools[0].parameters_json_schema)


async def test_the_models_own_mistakes_go_back_to_it():
    """A bad request from the model is the model's to fix: it is told, and the run goes on."""

    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    mem, _ = wired(strict)
    model = Scripted([call("memory_open", {"ref": ""}, "c1")], ["Sorry."])
    result = await Agent(model.model(), toolsets=[mem.toolset()]).run("x", deps=DANA)
    assert result.output == "Sorry."
    assert returned(model.calls[1])["c1"] == "That did not work: `ref` must not be empty"


async def test_a_tool_run_with_no_user_raises():
    mem, recorded = wired()
    with pytest.raises(ValueError, match="whose memory"):
        await tool_outputs(mem, deps=SimpleNamespace(plan="pro"))
    assert recorded.requests == []


# ---------------------------------------------------------------------- when memory fails --


async def test_a_run_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    mem, recorded = wired(down)
    model = Scripted(["Still here."])
    result = await agent(mem, model.model()).run("Where do I live?", deps=DANA)
    assert result.output == "Still here." and "<memory>" not in said(model.calls[0])
    assert recorded.routes()[-1] == "add"  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


async def test_tools_tell_the_model_memory_is_down():
    mem, _ = wired(down)
    assert set((await tool_outputs(mem)).values()) == {UNAVAILABLE}


async def test_strict_raises_instead():
    mem, _ = wired(down, strict=True)
    with pytest.raises(ServiceUnavailableError):
        await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=DANA)
    with pytest.raises(ServiceUnavailableError):
        await tool_outputs(mem)


async def test_a_wrong_key_raises_even_so():
    mem, _ = wired(lambda r: ok({"detail": "bad key"}, status=401))
    with pytest.raises(AuthenticationError):
        await agent(mem, Scripted(["Hi."]).model()).run("Hi", deps=DANA)
    with pytest.raises(AuthenticationError):
        await tool_outputs(mem)


def test_importing_it_needs_no_key_and_alexein_alone_never_imports_it():
    env = {"PATH": "", "OTEL_SDK_DISABLED": "true"}
    subprocess.run([sys.executable, "-c", "import alexein.pydantic_ai"], check=True, env=env)
    code = "import sys, alexein; print('pydantic_ai' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_making_one_needs_no_key_and_its_client_is_made_on_first_use(
    monkeypatch: pytest.MonkeyPatch,
):
    from alexein import _integration

    made: list[tuple[str, bool, float]] = []
    real = _integration.made_async

    def spy(integration: str, strict: bool, timeout: float = _integration.TIMEOUT):
        made.append((integration, strict, timeout))
        return real(integration, strict, timeout)

    monkeypatch.setattr(_integration, "made_async", spy)
    mem = pa.AlexeinMemory(strict=True, timeout=2.5)
    Agent(TestModel(), capabilities=[mem], toolsets=[mem.toolset(write=True)])
    assert mem.client is None and made == []
    monkeypatch.setenv("ALEXEIN_API_KEY", "tm_test")

    async def users() -> None:
        mem.user({"user_id": "dana"})
        mem.user({"user_id": "sam"})

    anyio.run(users)
    assert made == [("pydantic-ai", True, 2.5)]
    # Each event loop has its own: `run_sync` from another thread runs on another.
    anyio.run(users)
    assert len(made) == 2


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
    assert pa.AlexeinMemory(**given).check is check
