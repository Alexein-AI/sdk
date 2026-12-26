# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportIncompatibleMethodOverride=false
# Strands Agents is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group strands`.
"""`alexein.strands`, run inside a Strands `Agent` - with a scripted model standing in for a
provider - against a recorded memory API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, memory, ok

pytest.importorskip("strands")

from pydantic import BaseModel
from strands import Agent
from strands.models.model import Model

import alexein.strands as st
from alexein import AuthenticationError, ServiceUnavailableError
from alexein._integration import UNAVAILABLE

pytestmark = pytest.mark.anyio


class Scripted(Model):
    """A model that answers from a script, one step a call: text, or tool calls as
    `[(name, arguments), ...]`. Keeps what every call was given."""

    def __init__(self, *script: Any) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> Any:
        return {}

    async def structured_output(self, output_model: Any, prompt: Any, **kw: Any) -> Any:
        yield {"output": output_model.model_validate_json(self.script.pop(0))}

    async def stream(
        self, messages: Any, tool_specs: Any = None, system_prompt: Any = None, **kw: Any
    ) -> AsyncIterator[Any]:
        self.calls.append(
            {"messages": [dict(m) for m in messages], "system": system_prompt, "tools": tool_specs}
        )
        step = self.script.pop(0)
        yield {"messageStart": {"role": "assistant"}}
        if isinstance(step, str):
            yield {"contentBlockStart": {"start": {}}}
            yield {"contentBlockDelta": {"delta": {"text": step}}}
            yield {"contentBlockStop": {}}
            yield {"messageStop": {"stopReason": "end_turn"}}
            return
        for n, (name, args) in enumerate(step):
            yield {
                "contentBlockStart": {"start": {"toolUse": {"toolUseId": f"c{n}", "name": name}}}
            }
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(args)}}}}
            yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "tool_use"}}


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(answer_with: Any = answer, **options: Any) -> tuple[st.AlexeinHooks, Any]:
    fail_open = not options.get("strict", False)
    client, recorded = memory(answer_with, fail_open=fail_open, integration="strands")
    return st.AlexeinHooks(client, **options), recorded


def agent(hooks: st.AlexeinHooks, model: Scripted, **more: Any) -> Agent:
    more.setdefault("system_prompt", "Be brief.")
    return Agent(name="Assistant", model=model, hooks=[hooks], callback_handler=None, **more)


def told(call: dict[str, Any]) -> str:
    """The system prompt a model call was given."""
    return call["system"] or ""


def tool_results(call: dict[str, Any]) -> list[str]:
    return [
        block["toolResult"]["content"][0]["text"]
        for message in call["messages"]
        for block in message["content"]
        if "toolResult" in block
    ]


# ------------------------------------------------------------------- recall and remember --


def test_an_invocation_is_recalled_before_the_model_and_saved_after():
    hooks, recorded = wired(user_id="dana", session_id="conv-7")
    model = Scripted("You live in Lisbon.")
    helper = agent(hooks, model)

    result = helper("Where do I live?")

    assert str(result).strip() == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    (call,) = model.calls
    assert told(call).startswith("Be brief.\nWhat you remember")  # a block of its own
    assert "- Dana lives in Lisbon." in told(call)
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}


async def test_invoke_async_too():
    hooks, recorded = wired(user_id="dana")
    model = Scripted("Lisbon.")
    await agent(hooks, model).invoke_async("Where do I live?")
    assert recorded.routes() == ["search", "add"]
    assert "Dana lives in Lisbon." in told(model.calls[0])


def test_a_tool_loop_searches_once_and_every_call_has_the_memory():
    hooks, recorded = wired(user_id="dana")
    model = Scripted([("memory_open", {"ref": "mem_f1"})], "Lisbon.")
    agent(hooks, model, tools=hooks.tools())("Where do I live?")
    assert recorded.routes() == ["search", "open", "add"]  # recall, the tool, remember
    assert all("Dana lives in Lisbon." in told(c) for c in model.calls)
    assert [i["role"] for i in recorded.bodies("add")[0]["items"]] == ["user", "assistant"]


def test_memory_never_lands_in_the_conversation():
    hooks, recorded = wired(user_id="dana")
    model = Scripted("Hello.", "Lisbon.")
    helper = agent(hooks, model)
    helper("Hi")
    helper("Where do I live?")
    assert "Dana lives in Lisbon." not in json.dumps(helper.messages)
    assert "Dana lives in Lisbon." not in json.dumps(model.calls[1]["messages"])
    assert helper.system_prompt == "Be brief."
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]
    first, second = recorded.bodies("add")
    assert first["items"][0]["session"] == second["items"][0]["session"] == helper.session_id


def test_each_invocation_saves_its_own_ids():
    hooks, recorded = wired(user_id="dana")
    helper = agent(hooks, Scripted("You're welcome.", "You're welcome."))
    helper("Thanks")
    helper("Thanks")
    first, second = ([i["id"] for i in body["items"]] for body in recorded.bodies("add"))
    assert first != second


class Place(BaseModel):
    city: str


def test_structured_output_is_saved_as_json():
    hooks, recorded = wired(user_id="dana")
    model = Scripted('{"city": "Lisbon"}', '{"city": "Lisbon"}')
    result = agent(hooks, model)("Where?", structured_output_model=Place)
    assert result.structured_output == Place(city="Lisbon")
    assert json.loads(recorded.bodies("add")[0]["items"][1]["text"]) == {"city": "Lisbon"}


def test_a_user_with_no_memory_yet_recalls_nothing():
    hooks, _ = wired(
        lambda r: ok(EMPTY_SEARCH) if r.url.path.endswith("search") else answer(r), user_id="dana"
    )
    model = Scripted("Hello.")
    agent(hooks, model)("Where do I live?")
    assert told(model.calls[0]) == "Be brief."


def test_an_agent_without_a_system_prompt_gets_one():
    hooks, _ = wired(user_id="dana")
    model = Scripted("Hi.")
    agent(hooks, model, system_prompt=None)("Where do I live?")
    assert told(model.calls[0]).startswith("What you remember")


# ------------------------------------------------------------------------- whose memory --


def test_whose_memory_can_come_from_the_agents_state():
    hooks, recorded = wired()
    agent(hooks, Scripted("Hi."), state={"user_id": "sam"})("Where do I live?")
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"sam"}


def test_or_from_the_invocations_state():
    hooks, recorded = wired()
    helper = agent(hooks, Scripted("Hi."), state={"user_id": "sam"})
    helper("Where do I live?", invocation_state={"user_id": "dana"})
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}


def test_hooks_made_for_one_user_read_only_theirs():
    hooks, recorded = wired(user_id="dana")
    model = Scripted([("memory_search", {"query": "home"})], "Hi.")
    helper = agent(hooks, model, state={"user_id": "sam"}, tools=hooks.tools())
    helper("Where do I live?", invocation_state={"user_id": "eve"})
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    with pytest.raises(ValueError, match="app user id"):
        st.AlexeinHooks(user_id=" dana")


def test_without_a_user_the_invocation_stops():
    hooks, recorded = wired()
    model = Scripted("Hi.")
    with pytest.raises(ValueError, match="whose memory"):
        agent(hooks, model)("Where do I live?")
    assert recorded.requests == [] and model.calls == []


def test_requests_say_they_came_from_strands():
    hooks, recorded = wired(user_id="dana")
    agent(hooks, Scripted("Hi."))("Where do I live?")
    assert recorded.last.headers["user-agent"].endswith(" strands")


def test_a_long_message_is_searched_by_its_end():
    hooks, recorded = wired(user_id="dana")
    agent(hooks, Scripted("Lisbon."))("x" * 2500 + " Where do I live?")
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


# ------------------------------------------------------------------------------- tools --

CALLS = [
    ("memory_search", {"query": "home"}),
    ("memory_open", {"ref": "mem_f1"}),
    ("memory_add", {"text": "Prefers trains."}),
]


def tool_outputs(hooks: st.AlexeinHooks, **more: Any) -> list[str]:
    """A model that calls every tool once, then stops: what each call returned."""
    model = Scripted(CALLS, "Done.")
    Agent(model=model, tools=hooks.tools(write=True), callback_handler=None, **more)("x")
    return tool_results(model.calls[1])


def test_tools_read_the_user_from_code_never_from_the_model():
    hooks, recorded = wired(user_id="dana", session_id="conv-7")
    search, opened, added = tool_outputs(hooks)
    assert "- Dana lives in Lisbon." in search
    assert search.endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert opened.startswith("Dana moved to Lisbon for a job at Acme.\n\nLearned from:")
    assert added == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]


def test_the_tools_the_model_is_offered():
    hooks, _ = wired(user_id="dana")
    specs = [t.tool_spec for t in hooks.tools(write=True)]
    assert [s["name"] for s in specs] == ["memory_search", "memory_open", "memory_add"]
    assert specs[0]["description"].startswith("Search what you remember about this user")
    properties = [s["inputSchema"]["json"]["properties"] for s in specs]
    assert [list(p) for p in properties] == [["query"], ["ref"], ["text"]]
    assert properties[0]["query"]["description"] == "What to look up, in plain language."
    assert [t.tool_name for t in hooks.tools()] == ["memory_search", "memory_open"]


def test_the_models_own_mistakes_go_back_to_it():
    """A bad request from the model is the model's to fix: it is told, and the run goes on."""

    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    hooks, _ = wired(strict, user_id="dana")
    model = Scripted([("memory_open", {"ref": ""})], "Sorry.")
    result = Agent(model=model, tools=hooks.tools(), callback_handler=None)("x")
    assert str(result).strip() == "Sorry."
    assert tool_results(model.calls[1]) == ["That did not work: `ref` must not be empty"]


# ---------------------------------------------------------------------- when memory fails --


def test_an_invocation_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    hooks, recorded = wired(down, user_id="dana")
    model = Scripted("Still here.")
    result = agent(hooks, model)("Where do I live?")
    assert str(result).strip() == "Still here." and told(model.calls[0]) == "Be brief."
    assert recorded.routes()[-1] == "add"  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


def test_tools_tell_the_model_memory_is_down():
    hooks, _ = wired(down, user_id="dana")
    assert set(tool_outputs(hooks)) == {UNAVAILABLE}


def test_strict_raises_instead():
    hooks, _ = wired(down, user_id="dana", strict=True)
    model = Scripted("Hi.")
    with pytest.raises(ServiceUnavailableError):
        agent(hooks, model)("Where do I live?")
    assert model.calls == []


def test_a_wrong_key_raises_even_so():
    hooks, _ = wired(lambda r: ok({"detail": "bad key"}, status=401), user_id="dana")
    with pytest.raises(AuthenticationError):
        agent(hooks, Scripted("Hi."))("Where do I live?")


def test_importing_needs_no_key():
    """The module made its default hooks on import, with no key set (conftest clears it)."""
    assert [t.tool_name for t in st.memory_tools(write=True)] == [
        "memory_search",
        "memory_open",
        "memory_add",
    ]
    assert st.memory_hooks.user_id is None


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
    assert st.AlexeinHooks(**given).check is check
