# pyright: reportMissingImports=false
# Pydantic AI and CrewAI are never installed together (see pyproject.toml): these run with
# `uv sync --no-default-groups --group dev --group pydantic-ai`.
"""The `memory.py` that `alexein-cli init pydantic-ai` writes, given to Pydantic AI's own agent -
with its function model standing in for a provider - against a recorded memory API: its settings
reach the client, and the capability it makes recalls, remembers and offers the tools."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("pydantic_ai")

from alexein import AlexeinError, ServiceUnavailableError
from pydantic_ai import Agent, ModelMessage, ModelRequest, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

pytestmark = pytest.mark.anyio


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "pydantic-ai", answer, **given)


async def turn(module: ModuleType) -> tuple[Any, list[list[ModelMessage]], AgentInfo | None]:
    seen: list[list[ModelMessage]] = []
    infos: list[AgentInfo] = []

    def model(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(messages)
        infos.append(info)
        return ModelResponse(parts=[TextPart("You live in Lisbon.")])

    agent = Agent(
        FunctionModel(model),
        name="Assistant",
        deps_type=module.MemoryDeps,
        capabilities=[module.memory],
    )
    deps = module.MemoryDeps(user_id="dana", session_id="conv-7")
    result = await agent.run("Where do I live?", deps=deps)
    return result, seen, infos[0] if infos else None


def said(messages: list[ModelMessage]) -> str:
    parts = [p for m in messages if isinstance(m, ModelRequest) for p in m.parts]
    return "\n".join(str(getattr(p, "content", "")) for p in parts)


async def test_a_run_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    result, seen, info = await turn(module)

    assert result.output == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" pydantic-ai")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in said(seen[0])
    assert info is not None
    assert [t.name for t in info.function_tools] == ["memory_search", "memory_open"]
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i["session"]) for i in items] == [
        ("user", "Where do I live?", "conv-7"),
        ("assistant", "You live in Lisbon.", "conv-7"),
    ]


async def test_fast_as_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    await turn(module)
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]


async def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        await turn(module)
    assert recorded.requests == []


async def test_a_run_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    result, _, _ = await turn(module)
    assert result.output == "You live in Lisbon."


async def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        await turn(module)
