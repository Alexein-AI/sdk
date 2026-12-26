# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false, reportAttributeAccessIssue=false
# Google ADK runs in its own test environment (see pyproject.toml): these run with
# `uv run --no-default-groups --group dev --group google-adk pytest`.
"""`alexein.google_adk`, run inside ADK's own `Runner` - with a scripted model standing in for
Gemini - against a recorded memory API."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, async_memory, ok
from pydantic import Field

pytest.importorskip("google.adk")

from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.events.event import Event
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import load_memory, preload_memory
from google.genai import types

import alexein.google_adk as ga
from alexein import AuthenticationError, ServiceUnavailableError
from alexein._integration import UNAVAILABLE

pytestmark = pytest.mark.anyio


class Scripted(BaseLlm):
    """A model that answers each call with the next of `script`, and keeps what it was sent."""

    model: str = "scripted"
    script: list[types.Content] = Field(default_factory=list)
    calls: list[LlmRequest] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.calls.append(llm_request.model_copy(deep=True))
        yield LlmResponse(content=self.script.pop(0))


def says(text: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=text)])


def calls(*named: tuple[str, dict[str, Any]]) -> types.Content:
    parts = [
        types.Part(function_call=types.FunctionCall(name=name, args=args, id=f"c{n}"))
        for n, (name, args) in enumerate(named, 1)
    ]
    return types.Content(role="model", parts=parts)


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(
    answer_with: Any = answer, *, strict: bool = False
) -> tuple[ga.AlexeinMemoryService, Any]:
    client, recorded = async_memory(answer_with, fail_open=not strict, integration="google-adk")
    return ga.AlexeinMemoryService(client, strict=strict), recorded


def told(request: LlmRequest) -> str:
    """The instructions a model call was given."""
    return str(request.config.system_instruction or "")


def sent(request: LlmRequest) -> str:
    """Everything a model call was sent but its instructions, as text."""
    return json.dumps([c.model_dump(mode="json") for c in request.contents])


class Turns:
    """One agent on one runner, over sessions kept in memory."""

    def __init__(self, memory: ga.AlexeinMemoryService, model: Scripted, **agent: Any) -> None:
        agent.setdefault("before_model_callback", memory.recall)
        agent.setdefault("after_agent_callback", memory.remember)
        self.agent = LlmAgent(name="assistant", model=model, instruction="Be brief.", **agent)
        self.sessions = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name="app",
            session_service=self.sessions,
            memory_service=memory,
        )

    async def run(
        self, said: str = "Where do I live?", user: str = "dana", session: str = "conv-7"
    ):
        message = types.Content(role="user", parts=[types.Part(text=said)])
        if not await self.sessions.get_session(app_name="app", user_id=user, session_id=session):
            await self.sessions.create_session(app_name="app", user_id=user, session_id=session)
        events = [
            e
            async for e in self.runner.run_async(
                user_id=user, session_id=session, new_message=message
            )
        ]
        return events


def answered(events: list[Event]) -> str:
    """The text of a run's last event."""
    return ga._text(events[-1].content)  # pyright: ignore[reportPrivateUsage]


def outputs(request: LlmRequest) -> dict[str, Any]:
    """What each tool call answered, by its call id, as the next model call was sent it."""
    found: dict[str, Any] = {}
    for content in request.contents:
        for part in content.parts or []:
            if part.function_response:
                found[part.function_response.id or ""] = part.function_response.response
    return found


# ------------------------------------------------------------------- recall and remember --


async def test_a_turn_is_recalled_before_the_model_and_saved_after():
    mem, recorded = wired()
    model = Scripted(script=[says("You live in Lisbon.")])

    await Turns(mem, model).run()

    assert recorded.routes() == ["search", "add"]
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    (call,) = model.calls
    assert told(call).startswith("Be brief.")
    assert "What you remember about this user" in told(call)
    assert "- Dana lives in Lisbon." in told(call)
    assert "Lisbon" not in sent(call)  # in the instructions, never the conversation
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}
    assert all(i["at"][:4].isdigit() and i["at"].endswith("+00:00") for i in items)


async def test_a_tool_loop_searches_once_and_every_call_has_the_memory():
    mem, recorded = wired()
    model = Scripted(script=[calls(("memory_open", {"ref": "mem_f1"})), says("Lisbon.")])
    await Turns(mem, model, tools=mem.tools()).run()
    assert recorded.routes() == ["search", "open", "add"]  # recall, the tool, remember
    assert len(model.calls) == 2
    assert all("Dana lives in Lisbon." in told(c) for c in model.calls)
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"]) for i in items] == [
        ("user", "Where do I live?"),
        ("assistant", "Lisbon."),
    ]


async def test_after_a_transfer_the_next_agent_has_the_memory_too():
    mem, recorded = wired()
    expert_model = Scripted(script=[says("Lisbon, as you said.")])
    expert = LlmAgent(
        name="expert",
        model=expert_model,
        before_model_callback=mem.recall,
        after_agent_callback=mem.remember,  # the agent that answers saves the turn
    )
    triage_model = Scripted(script=[calls(("transfer_to_agent", {"agent_name": "expert"}))])
    await Turns(mem, triage_model, sub_agents=[expert]).run()
    assert recorded.routes() == ["search", "add"]  # the turn's search, reused; saved once
    assert "Dana lives in Lisbon." in told(expert_model.calls[0])
    (_, reply) = recorded.bodies("add")[0]["items"]
    assert (reply["text"], reply["author"]) == ("Lisbon, as you said.", "expert")


async def test_each_turn_saves_only_what_is_new():
    mem, recorded = wired()
    turns = Turns(mem, Scripted(script=[says("Hello."), says("Lisbon.")]))
    await turns.run("Hi")
    await turns.run("Where do I live?")
    first, second = recorded.bodies("add")
    assert [i["text"] for i in first["items"]] == ["Hi", "Hello."]
    assert [i["text"] for i in second["items"]] == ["Where do I live?", "Lisbon."]
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]


async def test_adding_a_session_again_saves_nothing_twice_and_keeps_its_ids():
    mem, recorded = wired()
    turns = Turns(mem, Scripted(script=[says("Lisbon.")]))
    await turns.run()
    session = await turns.sessions.get_session(app_name="app", user_id="dana", session_id="conv-7")
    assert session is not None
    await mem.add_session_to_memory(session)
    assert recorded.routes() == ["search", "add"]  # nothing new

    other, again = wired()  # another process, which saved nothing of it
    await other.add_session_to_memory(session)
    ids = [
        [i["id"] for i in b["items"]] for b in (recorded.bodies("add")[0], again.bodies("add")[0])
    ]
    assert ids[0] == ids[1]


async def test_streamed_chunks_and_tool_traffic_are_not_saved():
    mem, recorded = wired()
    chunk = Event(author="assistant", partial=True, content=says("Lis"))
    asked = Event(author="assistant", content=calls(("memory_search", {"query": "home"})))
    replied = Event(author="assistant", content=says("Lisbon."))
    user = Event(author="user", content=types.Content(role="user", parts=[types.Part(text="Hi")]))
    await mem.add_events_to_memory(
        app_name="app", user_id="dana", events=[user, chunk, asked, replied], session_id="s1"
    )
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"]) for i in items] == [("user", "Hi"), ("assistant", "Lisbon.")]
    assert {i["session"] for i in items} == {"s1"}


async def test_a_user_with_no_memory_yet_recalls_nothing():
    mem, _ = wired(lambda r: ok(EMPTY_SEARCH) if r.url.path.endswith("search") else answer(r))
    model = Scripted(script=[says("Hello.")])
    await Turns(mem, model).run()
    assert "remember" not in told(model.calls[0])


async def test_whose_memory_is_the_user_the_session_runs_for():
    mem, recorded = wired()
    turns = Turns(mem, Scripted(script=[says("Hi."), says("Hi.")]))
    await turns.run(user="dana", session="a")
    await turns.run(user="sam", session="b")
    assert [r.headers["x-alexein-user"] for r in recorded.requests] == ["dana"] * 2 + ["sam"] * 2


async def test_requests_say_they_came_from_google_adk():
    mem, recorded = wired()
    await Turns(mem, Scripted(script=[says("Hi.")])).run()
    assert recorded.last.headers["user-agent"].endswith(" google-adk")


async def test_a_long_message_is_searched_by_its_end():
    mem, recorded = wired()
    await Turns(mem, Scripted(script=[says("Lisbon.")])).run("x" * 2500 + " Where do I live?")
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


# ------------------------------------------------------- ADK's own memory tools, unchanged --


async def test_adks_load_memory_reads_the_users_memory():
    mem, recorded = wired()
    model = Scripted(script=[calls(("load_memory", {"query": "home"})), says("Lisbon.")])
    await Turns(mem, model, tools=[load_memory], before_model_callback=None).run()
    assert recorded.bodies("search")[0] == {"query": "home"}
    (result,) = outputs(model.calls[1]).values()
    memories = result["result"].memories
    assert memories[0].custom_metadata == {"type": "note"}
    assert [(m.id, m.custom_metadata["type"]) for m in memories[1:]] == [
        (None, "known"),
        ("mem_f1", "fact"),
        ("mem_e1", "excerpt"),
    ]
    assert memories[3].timestamp == "2026-10-01T09:30:00Z"


async def test_adks_preload_memory_puts_the_users_memory_before_the_model():
    mem, recorded = wired()
    model = Scripted(script=[says("Lisbon.")])
    await Turns(mem, model, tools=[preload_memory], before_model_callback=None).run()
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    # In the conversation since ADK 2.6 or so, in the instructions before.
    assert "Dana lives in Lisbon." in told(model.calls[0]) + sent(model.calls[0])


async def test_a_search_gives_back_what_fits():
    mem, _ = wired()
    mem.max_chars = 60
    found = await mem.search_memory(app_name="app", user_id="dana", query="home")
    texts = [ga._text(m.content) for m in found.memories]  # pyright: ignore[reportPrivateUsage]
    assert texts == ["Prefer the newest of two values.", "Dana lives in Lisbon."]
    assert (await mem.search_memory(app_name="app", user_id="dana", query=" ")).memories == []


async def test_a_callbacks_add_memory_saves_notes():
    mem, recorded = wired()

    async def keep(callback_context: CallbackContext) -> None:
        note = types.Content(parts=[types.Part(text="Prefers trains.")])
        await callback_context.add_memory(
            memories=[MemoryEntry(id="trains", content=note, author="Dana", timestamp="2026-12-01")]
        )

    await Turns(mem, Scripted(script=[says("Hi.")]), after_agent_callback=keep).run()
    assert recorded.bodies("add")[0]["items"] == [
        {
            "text": "Prefers trains.",
            "kind": "note",
            "id": "trains",
            "author": "Dana",
            "at": "2026-12-01",
        }
    ]


async def test_delete_memory_forgets_by_ref():
    mem, recorded = wired(lambda r: ok({"erased": {}, "complete": True}))
    await mem.delete_memory(app_name="app", user_id="dana", memory_id="mem_f1")
    assert recorded.routes() == ["forget"] and recorded.body()["refs"] == ["mem_f1"]
    assert recorded.last.headers["x-alexein-user"] == "dana"


# ------------------------------------------------------------------------------- tools --

EVERY_TOOL = calls(
    ("memory_search", {"query": "home"}),
    ("memory_open", {"ref": "mem_f1"}),
    ("memory_add", {"text": "Prefers trains."}),
)


async def tool_outputs(mem: ga.AlexeinMemoryService) -> dict[str, Any]:
    """A model that calls every tool once, then stops: what each call returned."""
    model = Scripted(script=[EVERY_TOOL, says("Done.")])
    await Turns(
        mem,
        model,
        tools=mem.tools(write=True),
        before_model_callback=None,
        after_agent_callback=None,
    ).run("x")
    return {k: v.get("result", v) for k, v in outputs(model.calls[1]).items()}


async def test_tools_read_the_user_from_the_session_never_from_the_model():
    mem, recorded = wired()
    found = await tool_outputs(mem)
    assert "- Dana lives in Lisbon." in found["c1"]
    assert found["c1"].endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert found["c2"].startswith("Dana moved to Lisbon for a job at Acme.\n\nLearned from:")
    assert found["c3"] == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]
    tools = mem.tools(write=True)
    assert [t.name for t in tools] == ["memory_search", "memory_open", "memory_add"]
    assert [t.name for t in mem.tools()] == ["memory_search", "memory_open"]
    declared = [t._get_declaration() for t in tools]
    assert all(d is not None and d.description for d in declared)
    schemas = json.dumps([d.model_dump(mode="json") for d in declared if d])
    assert "tool_context" not in schemas and "user" not in schemas.replace("this user", "")


async def test_the_models_own_mistakes_go_back_to_it():
    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    mem, _ = wired(strict)
    model = Scripted(script=[calls(("memory_open", {"ref": ""})), says("Sorry.")])
    events = await Turns(mem, model, tools=mem.tools(), before_model_callback=None).run()
    (said,) = outputs(model.calls[1]).values()
    assert said["result"].startswith("That did not work:") and "must not be empty" in said["result"]
    assert answered(events) == "Sorry."


# ---------------------------------------------------------------------- when memory fails --


async def test_a_turn_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    mem, recorded = wired(down)
    model = Scripted(script=[says("Still here.")])
    events = await Turns(mem, model).run()
    assert answered(events) == "Still here."
    assert "remember" not in told(model.calls[0])
    assert recorded.routes()[-1] == "add"  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


async def test_a_save_that_failed_is_sent_again_next_time():
    mem, recorded = wired(down)
    turns = Turns(mem, Scripted(script=[says("Hello."), says("Lisbon.")]))
    await turns.run("Hi")
    recorded.answer = answer
    await turns.run("Where do I live?")
    texts = [i["text"] for i in recorded.bodies("add")[-1]["items"]]
    assert texts == ["Hi", "Hello.", "Where do I live?", "Lisbon."]


async def test_tools_and_load_memory_tell_the_model_memory_is_down():
    mem, _ = wired(down)
    assert set((await tool_outputs(mem)).values()) == {UNAVAILABLE}
    found = await mem.search_memory(app_name="app", user_id="dana", query="home")
    assert found.memories == []


async def test_strict_raises_instead():
    mem, _ = wired(down, strict=True)
    with pytest.raises(ServiceUnavailableError):
        await Turns(mem, Scripted(script=[says("Hi.")])).run()


async def test_a_wrong_key_raises_even_so():
    mem, _ = wired(lambda r: ok({"detail": "bad key"}, status=401))
    with pytest.raises(AuthenticationError):
        await Turns(mem, Scripted(script=[says("Hi.")])).run()
    with pytest.raises(AuthenticationError):
        await tool_outputs(mem)


async def test_the_module_level_defaults_need_no_key_to_import():
    assert ga.recall.__self__ is ga.remember.__self__  # type: ignore[attr-defined]
    assert [t.name for t in ga.memory_tools(write=True)] == [
        "memory_search",
        "memory_open",
        "memory_add",
    ]
    with pytest.raises(ValueError, match="whose memory"):
        ga.AlexeinMemoryService().user("")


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
    assert ga.AlexeinMemoryService(**given).check is check
