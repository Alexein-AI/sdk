# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUntypedBaseClass=false, reportIncompatibleMethodOverride=false
# Google ADK is installed only with its group: these run with
# `uv sync --no-default-groups --group dev --group google-adk`.
"""The `memory.py` that `alexein-cli init google-adk` writes, wired into ADK's own `Runner` - with
a scripted model standing in for Gemini - against a recorded memory API: its settings reach the
client, and the memory service it makes recalls, remembers and offers the tools for the user the
session runs for."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file
from pydantic import Field

pytest.importorskip("google.adk")

from alexein import AlexeinError, ServiceUnavailableError
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

pytestmark = pytest.mark.anyio


class Scripted(BaseLlm):
    """A model that answers every call with "You live in Lisbon.", keeping what it was sent."""

    model: str = "scripted"
    calls: list[LlmRequest] = Field(default_factory=list[LlmRequest])

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.calls.append(llm_request.model_copy(deep=True))
        said = types.Content(role="model", parts=[types.Part(text="You live in Lisbon.")])
        yield LlmResponse(content=said)


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "google-adk", answer, **given)


async def turn(module: ModuleType) -> Scripted:
    memory = module.memory
    model = Scripted()
    agent = LlmAgent(
        name="assistant",
        model=model,
        instruction="Be brief.",
        before_model_callback=memory.recall,
        after_agent_callback=memory.remember,
        tools=memory.tools(),
    )
    sessions = InMemorySessionService()
    runner = Runner(agent=agent, app_name="app", session_service=sessions, memory_service=memory)
    await sessions.create_session(app_name="app", user_id="dana", session_id="conv-7")
    message = types.Content(role="user", parts=[types.Part(text="Where do I live?")])
    async for _ in runner.run_async(user_id="dana", session_id="conv-7", new_message=message):
        pass
    return model


def told(request: LlmRequest) -> str:
    return str(request.config.system_instruction or "")


async def test_a_turn_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    model = await turn(module)

    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" google-adk")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in told(model.calls[0])
    items = recorded.bodies("add")[0]["items"]
    assert [(i["role"], i["text"], i["session"]) for i in items] == [
        ("user", "Where do I live?", "conv-7"),
        ("assistant", "You live in Lisbon.", "conv-7"),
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


async def test_a_turn_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    model = await turn(module)
    assert len(model.calls) == 1 and "Lisbon" not in told(model.calls[0])


async def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        await turn(module)
