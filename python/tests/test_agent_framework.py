# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false
# Microsoft Agent Framework is in its own group (see pyproject.toml): these run with
# `uv run --group agent-framework pytest`.
"""`alexein.agent_framework`, run inside Microsoft Agent Framework's own `Agent` - with a scripted
chat client standing in for a model - against a recorded memory API."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, async_memory, ok

pytest.importorskip("agent_framework")

from agent_framework import (
    Agent,
    AgentSession,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    InMemoryHistoryProvider,
    Message,
    MiddlewareFailure,
)

from alexein import AuthenticationError, ServiceUnavailableError
from alexein._integration import UNAVAILABLE
from alexein.agent_framework import AlexeinContextProvider

pytestmark = pytest.mark.anyio

Step = Sequence[Content]


class Scripted(FunctionInvocationLayer[Any], BaseChatClient[Any]):
    """A chat client that answers each call with the next scripted step, and keeps what each
    call was sent: its messages and its instructions."""

    def __init__(self, *steps: Step, response_ids: bool = True) -> None:
        super().__init__()
        self.steps = list(steps)
        self.calls: list[tuple[list[Message], dict[str, Any]]] = []
        self.response_ids = response_ids

    def _inner_get_response(
        self, *, messages: Sequence[Message], stream: bool, options: Any, **kwargs: Any
    ) -> Any:
        self.calls.append((list(messages), dict(options)))
        contents = list(self.steps.pop(0))
        rid = f"resp_{len(self.calls)}" if self.response_ids else None
        if stream:

            async def updates() -> Any:
                yield ChatResponseUpdate(role="assistant", contents=contents, response_id=rid)

            return self._build_response_stream(updates())

        async def respond() -> ChatResponse:
            message = Message(role="assistant", contents=contents)
            return ChatResponse(messages=[message], response_id=rid)

        return respond()

    def told(self, at: int = 0) -> str:
        """The instructions a model call was given."""
        return self.calls[at][1].get("instructions") or ""

    def tool_results(self, at: int) -> dict[str, str]:
        """What each tool returned, as the model was sent it on call `at`."""
        return {
            str(c.call_id): str(c.result[0].text if isinstance(c.result, list) else c.result)
            for m in self.calls[at][0]
            for c in m.contents
            if c.type == "function_result"
        }


def say(text: str) -> list[Content]:
    return [Content.from_text(text)]


def call(name: str, arguments: Any, call_id: str) -> list[Content]:
    return [Content.from_function_call(call_id=call_id, name=name, arguments=arguments)]


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(
    answer_with: Any = answer, *, strict: bool = False, user_id: str | None = "dana"
) -> tuple[AlexeinContextProvider, Any]:
    client, recorded = async_memory(
        answer_with, fail_open=not strict, integration="agent-framework"
    )
    return AlexeinContextProvider(client, user_id=user_id, strict=strict), recorded


def agent_with(memory: AlexeinContextProvider, model: Scripted, **kwargs: Any) -> Agent[Any]:
    kwargs.setdefault("name", "Assistant")
    kwargs.setdefault("context_providers", [memory])
    return Agent(model, "Be brief.", **kwargs)


async def turn(
    memory: AlexeinContextProvider,
    model: Scripted,
    said: str = "Where do I live?",
    *,
    session: AgentSession | None = None,
    **kwargs: Any,
) -> Any:
    agent = agent_with(memory, model, **kwargs)
    return await agent.run(said, session=session or AgentSession(session_id="conv-7"))


# ------------------------------------------------------------------- recall and remember --


async def test_a_run_is_recalled_before_the_model_and_saved_after():
    memory, recorded = wired()
    model = Scripted(say("You live in Lisbon."))

    result = await turn(memory, model)

    assert result.text == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    assert model.told().startswith("Be brief.\nWhat you remember")
    assert "- Dana lives in Lisbon." in model.told()
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}


async def test_a_tool_loop_searches_once_and_every_call_has_the_memory():
    memory, recorded = wired()
    model = Scripted(
        [Content.from_text("Let me look."), *call("memory_open", {"ref": "mem_f1"}, "c1")],
        say("Lisbon."),
    )
    await turn(memory, model, tools=memory.tools())
    assert recorded.routes() == ["search", "open", "add"]  # recall, the tool, remember
    assert len(model.calls) == 2
    assert all("Dana lives in Lisbon." in model.told(i) for i in range(2))
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"]) for i in items] == [
        ("user", "Where do I live?"),
        ("assistant", "Lisbon."),
    ]


async def test_a_streamed_run_is_remembered_once_consumed():
    memory, recorded = wired()
    agent = agent_with(memory, Scripted(say("Lisbon.")))
    stream = agent.run("Where do I live?", stream=True, session=AgentSession(session_id="c"))
    async for _ in stream:
        pass
    await stream.get_final_response()
    assert recorded.routes() == ["search", "add"]
    assert recorded.bodies("add")[0]["items"][1]["text"] == "Lisbon."


async def test_memory_never_lands_in_the_sessions_history():
    memory, recorded = wired()
    model = Scripted(say("Hello."), say("Lisbon."))
    agent = agent_with(memory, model)
    session = agent.create_session(session_id="conv-7")
    await agent.run("Hi", session=session)
    await agent.run("Where do I live?", session=session)
    sent = [m.text for m in model.calls[1][0]]
    assert sent == ["Hi", "Hello.", "Where do I live?"]  # the history, without the memory
    assert "Dana lives in Lisbon." not in json.dumps(session.to_dict(), default=str)
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]
    assert recorded.bodies("add")[1]["items"][0]["text"] == "Where do I live?"


async def test_each_run_is_saved_apart_even_with_the_same_words():
    memory, recorded = wired()
    model = Scripted(say("You're welcome."), say("You're welcome."), response_ids=False)
    agent = agent_with(memory, model)
    session = agent.create_session(session_id="conv-7")
    await agent.run("Thanks", session=session)
    await agent.run("Thanks", session=session)
    first, second = ([i["id"] for i in b["items"]] for b in recorded.bodies("add"))
    assert first != second


async def test_a_user_with_no_memory_yet_recalls_nothing():
    memory, _ = wired(lambda r: ok(EMPTY_SEARCH) if r.url.path.endswith("search") else answer(r))
    model = Scripted(say("Hello."))
    await turn(memory, model)
    assert model.told() == "Be brief."


async def test_one_agent_serves_each_user_from_their_session():
    memory, recorded = wired(user_id=None)
    model = Scripted(say("Hi."), say("Hi."))
    agent = agent_with(memory, model)
    for who in ("dana", "sam"):
        session = agent.create_session(session_id=f"conv-{who}")
        session.state["user_id"] = who
        await agent.run("Hello", session=session)
    users = [r.headers["x-alexein-user"] for r in recorded.requests]
    assert users == ["dana", "dana", "sam", "sam"]
    assert recorded.bodies("add")[1]["items"][0]["session"] == "conv-sam"


async def test_without_a_user_the_run_stops():
    memory, recorded = wired(user_id=None)
    with pytest.raises(ValueError, match="whose memory"):
        await turn(memory, Scripted(say("Hi.")))
    assert recorded.requests == []


async def test_requests_say_they_came_from_agent_framework():
    memory, recorded = wired()
    await turn(memory, Scripted(say("Hi.")))
    assert recorded.last.headers["user-agent"].endswith(" agent-framework")


async def test_a_long_message_is_searched_by_its_end():
    memory, recorded = wired()
    await turn(memory, Scripted(say("Lisbon.")), "x" * 2500 + " Where do I live?")
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


@pytest.mark.parametrize("history_first", [True, False])
async def test_a_run_paused_for_an_approval_saves_nothing_and_its_resume_saves_the_turn(
    history_first: bool,
):
    """The resumed run's input is only the approval: its question is read from the history,
    wherever the history provider stands."""
    memory, recorded = wired()
    model = Scripted(call("memory_add", {"text": "Prefers trains."}, "c1"), say("Saved it."))
    [_, _, add] = memory.tools(write=True)
    add.approval_mode = "always_require"
    history = InMemoryHistoryProvider()
    providers = [history, memory] if history_first else [memory, history]
    agent = agent_with(memory, model, tools=[add], context_providers=providers)
    session = agent.create_session(session_id="conv-7")

    paused = await agent.run("Remember I prefer trains.", session=session)
    assert recorded.routes() == ["search"]

    (request,) = paused.user_input_requests
    approved = Message(role="user", contents=[request.to_function_approval_response(True)])
    await agent.run(approved, session=session)
    assert [b["query"] for b in recorded.bodies("search")] == ["Remember I prefer trains."] * 2
    saved = recorded.bodies("add")
    assert saved[0]["items"] == [{"text": "Prefers trains.", "kind": "note", "session": "conv-7"}]
    assert [(i["role"], i["text"]) for i in saved[1]["items"]] == [
        ("user", "Remember I prefer trains."),
        ("assistant", "Saved it."),
    ]


# ------------------------------------------------------------------------------- tools --

CALLS = [
    *call("memory_search", {"query": "home"}, "c1"),
    *call("memory_open", {"ref": "mem_f1"}, "c2"),
    *call("memory_add", {"text": "Prefers trains."}, "c3"),
]


async def tool_results(memory: AlexeinContextProvider, **run: Any) -> dict[str, str]:
    """A model that calls every tool once, then stops: what each call returned."""
    model = Scripted(CALLS, say("Done."))
    agent = Agent(model, tools=memory.tools(write=True))  # the tools alone, without recall
    await agent.run("x", session=run.pop("session", AgentSession(session_id="conv-7")))
    return model.tool_results(1)


async def test_tools_read_the_user_from_code_never_from_the_model():
    memory, recorded = wired()
    results = await tool_results(memory)
    assert "- Dana lives in Lisbon." in results["c1"]
    assert results["c1"].endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert results["c2"].startswith("Dana moved to Lisbon for a job at Acme.\n\nLearned from:")
    assert results["c3"] == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]
    tools = memory.tools(write=True)
    assert [t.name for t in tools] == ["memory_search", "memory_open", "memory_add"]
    assert [t.name for t in memory.tools()] == ["memory_search", "memory_open"]
    schemas = [t.parameters() for t in tools]
    assert [sorted(s["properties"]) for s in schemas] == [["query"], ["ref"], ["text"]]
    assert all("user" not in json.dumps(s) for s in schemas)


async def test_tools_read_the_user_from_the_session_without_one_given():
    memory, recorded = wired(user_id=None)
    session = AgentSession(session_id="conv-7")
    session.state["user_id"] = "sam"
    await tool_results(memory, session=session)
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"sam"}


async def test_the_models_own_mistakes_go_back_to_it():
    """A bad request from the model is the model's to fix: it is told, and the run goes on."""

    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    memory, _ = wired(strict)
    model = Scripted(call("memory_open", {"ref": ""}, "c1"), say("Sorry."))
    result = await turn(memory, model, tools=memory.tools())
    assert result.text == "Sorry."
    assert model.tool_results(1)["c1"] == "That did not work: `ref` must not be empty"


async def test_a_tool_run_with_no_user_stops():
    memory, recorded = wired(user_id=None)
    with pytest.raises(MiddlewareFailure, match="whose memory"):
        await tool_results(memory)
    assert recorded.requests == []


# ---------------------------------------------------------------------- when memory fails --


async def test_a_run_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    memory, recorded = wired(down)
    model = Scripted(say("Still here."))
    result = await turn(memory, model)
    assert result.text == "Still here." and model.told() == "Be brief."
    assert recorded.routes()[-1] == "add"  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


async def test_tools_tell_the_model_memory_is_down():
    memory, _ = wired(down)
    assert set((await tool_results(memory)).values()) == {UNAVAILABLE}


async def test_strict_raises_instead():
    memory, _ = wired(down, strict=True)
    with pytest.raises(ServiceUnavailableError):
        await turn(memory, Scripted(say("Hi.")))
    with pytest.raises(MiddlewareFailure) as raised:
        await tool_results(memory)
    assert isinstance(raised.value.__cause__, ServiceUnavailableError)


async def test_a_wrong_key_raises_even_so():
    memory, _ = wired(lambda r: ok({"detail": "bad key"}, status=401))
    with pytest.raises(AuthenticationError):
        await turn(memory, Scripted(say("Hi.")))
    # From a tool, the run stops with the framework's own error, memory's as its cause.
    with pytest.raises(MiddlewareFailure) as raised:
        await tool_results(memory)
    assert isinstance(raised.value.__cause__, AuthenticationError)


async def test_making_one_needs_no_key(monkeypatch: pytest.MonkeyPatch):
    memory = AlexeinContextProvider(user_id="dana")
    assert [t.name for t in memory.tools(write=True)] == [
        "memory_search",
        "memory_open",
        "memory_add",
    ]
    assert memory.source_id == "alexein"
    # The client is made on first use, from ALEXEIN_API_KEY then.
    monkeypatch.setenv("ALEXEIN_API_KEY", "ax_test")
    assert memory.user(None).id == "dana"
    made = memory._client  # pyright: ignore[reportPrivateUsage]
    assert made is not None and made.fail_open and made.integration == "agent-framework"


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
    assert AlexeinContextProvider(**given).check is check
