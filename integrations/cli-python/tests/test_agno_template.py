# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportIncompatibleMethodOverride=false
# Agno is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group agno`.
"""The `memory.py` that `alexein-cli init agno` writes, wired into Agno's own `Agent` - with a
scripted model standing in for a provider - against a recorded memory API: its settings reach the
client, and its hooks recall and remember, its toolkit offers the tools."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("agno")

from agno.agent import Agent
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus


@dataclass
class Scripted(Model):
    """A model that answers every call with `said`, and keeps the messages of each call."""

    id: str = "scripted"
    name: str | None = "Scripted"
    provider: str | None = "test"
    said: str = "You live in Lisbon."
    calls: list[list[Any]] = field(default_factory=list[list[Any]])

    def _next(self, messages: list[Any]) -> ModelResponse:
        self.calls.append(list(messages))
        return ModelResponse(role="assistant", content=self.said)

    def invoke(self, messages: list[Any], *args: Any, **kw: Any) -> Any:
        return self._next(messages)

    async def ainvoke(self, messages: list[Any], *args: Any, **kw: Any) -> Any:
        return self._next(messages)

    def invoke_stream(self, messages: list[Any], *args: Any, **kw: Any) -> Iterator[Any]:
        yield self._next(messages)

    async def ainvoke_stream(
        self, messages: list[Any], *args: Any, **kw: Any
    ) -> AsyncIterator[Any]:
        yield self._next(messages)

    def _parse_provider_response(self, response: Any, **kwargs: Any) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "agno", answer, **given)


def turn(module: ModuleType) -> tuple[Any, Scripted]:
    memory = module.memory
    model = Scripted()
    agent = Agent(
        name="Assistant",
        model=model,
        instructions=memory.instructions("Be brief."),
        tools=[memory.tools()],
        pre_hooks=[memory.recall],
        post_hooks=[memory.remember],
    )
    return agent.run("Where do I live?", user_id="dana", session_id="conv-7"), model


def told(call: list[Any]) -> str:
    return next((m.content for m in call if m.role == "system"), "") or ""


def test_a_run_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    result, model = turn(module)

    assert result.status == RunStatus.completed and result.content == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" agno")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert told(model.calls[0]).startswith("Be brief.\n\nWhat you remember")
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i.get("author"), i["session"]) for i in items] == [
        ("user", "Where do I live?", None, "conv-7"),
        ("assistant", "You live in Lisbon.", "Assistant", "conv-7"),
    ]


def test_fast_and_the_toolkit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    turn(module)
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]
    assert list(module.memory.tools().functions) == ["memory_search", "memory_open"]
    every = list(module.memory.tools(write=True).functions)
    assert every == ["memory_search", "memory_open", "memory_add"]


def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    result, _ = turn(module)
    assert result.status == RunStatus.error and "ALEXEIN_API_KEY" in str(result.content)
    assert recorded.requests == []


def test_a_run_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    result, _ = turn(module)
    assert result.status == RunStatus.completed and result.content == "You live in Lisbon."


def test_strict_as_written_ends_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    result, model = turn(module)
    assert result.status == RunStatus.error and model.calls == []
