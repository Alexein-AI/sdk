# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportIncompatibleMethodOverride=false
# Strands Agents is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group strands`.
"""The `memory.py` that `alexein-cli init strands` writes, given to a Strands `Agent` - with a
scripted model standing in for a provider - against a recorded memory API: its settings reach the
client, and its hooks recall and remember for the user the invocation names."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("strands")

from alexein import AlexeinError, ServiceUnavailableError
from strands import Agent
from strands.models.model import Model


class Scripted(Model):
    """A model that answers every call with `said`, and keeps the system prompt of each."""

    def __init__(self, said: str = "You live in Lisbon.") -> None:
        self.said = said
        self.systems: list[str] = []

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> Any:
        return {}

    async def structured_output(self, output_model: Any, prompt: Any, **kw: Any) -> Any:
        raise NotImplementedError
        yield

    async def stream(
        self, messages: Any, tool_specs: Any = None, system_prompt: Any = None, **kw: Any
    ) -> AsyncIterator[Any]:
        self.systems.append(system_prompt or "")
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockStart": {"start": {}}}
        yield {"contentBlockDelta": {"delta": {"text": self.said}}}
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": "end_turn"}}


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "strands", answer, **given)


def turn(module: ModuleType) -> tuple[Any, Scripted]:
    model = Scripted()
    agent = Agent(
        name="Assistant",
        model=model,
        system_prompt="Be brief.",
        hooks=[module.memory],
        tools=module.memory.tools(),
        callback_handler=None,
    )
    return agent("Where do I live?", invocation_state={"user_id": "dana"}), model


def test_an_invocation_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    result, model = turn(module)

    assert str(result).strip() == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" strands")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in model.systems[0]
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]


def test_fast_and_the_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    turn(module)
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]
    assert [t.tool_name for t in module.memory.tools()] == ["memory_search", "memory_open"]
    every = [t.tool_name for t in module.memory.tools(write=True)]
    assert every == ["memory_search", "memory_open", "memory_add"]


def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        turn(module)
    assert recorded.requests == []


def test_an_invocation_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    result, _ = turn(module)
    assert str(result).strip() == "You live in Lisbon."


def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        turn(module)
