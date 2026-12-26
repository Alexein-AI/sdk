# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportIncompatibleMethodOverride=false
# Microsoft Agent Framework is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group agent-framework`.
"""The `memory.py` that `alexein-cli init agent-framework` writes, given to Microsoft Agent
Framework's own `Agent` - with a scripted chat client standing in for a model - against a recorded
memory API: its settings reach the client, and the context provider it makes recalls and
remembers for the user each session names."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("agent_framework")

from agent_framework import (
    Agent,
    BaseChatClient,
    ChatResponse,
    Content,
    FunctionInvocationLayer,
    Message,
)
from alexein import AlexeinError, ServiceUnavailableError

pytestmark = pytest.mark.anyio


class Scripted(FunctionInvocationLayer[Any], BaseChatClient[Any]):
    """A chat client that answers every call with "You live in Lisbon.", keeping the
    instructions each call was given."""

    def __init__(self) -> None:
        super().__init__()
        self.told: list[str] = []

    def _inner_get_response(
        self, *, messages: Sequence[Message], stream: bool, options: Any, **kwargs: Any
    ) -> Any:
        self.told.append(dict(options).get("instructions") or "")

        async def respond() -> ChatResponse:
            said = Message(role="assistant", contents=[Content.from_text("You live in Lisbon.")])
            return ChatResponse(messages=[said], response_id=f"resp_{len(self.told)}")

        return respond()


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "agent-framework", answer, **given)


async def turn(module: ModuleType) -> tuple[Any, Scripted]:
    model = Scripted()
    memory = module.memory
    agent = Agent(
        model,
        "Be brief.",
        name="Assistant",
        context_providers=[memory],
        tools=memory.tools(),
    )
    session = agent.create_session(session_id="conv-7")
    session.state["user_id"] = "dana"
    return await agent.run("Where do I live?", session=session), model


async def test_a_run_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    result, model = await turn(module)

    assert result.text == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" agent-framework")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in model.told[0]
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author"), i["session"]) for i in items] == [
        ("user", "Where do I live?", None, "conv-7"),
        ("assistant", "You live in Lisbon.", "Assistant", "conv-7"),
    ]


async def test_fast_and_the_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    await turn(module)
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]
    assert [t.name for t in module.memory.tools()] == ["memory_search", "memory_open"]
    every = [t.name for t in module.memory.tools(write=True)]
    assert every == ["memory_search", "memory_open", "memory_add"]


async def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        await turn(module)
    assert recorded.requests == []


async def test_a_run_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    result, model = await turn(module)
    assert result.text == "You live in Lisbon." and "Lisbon" not in model.told[0]


async def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        await turn(module)
