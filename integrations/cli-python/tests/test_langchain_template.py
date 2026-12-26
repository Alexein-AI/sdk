# pyright: reportMissingImports=false
# LangChain comes with the dev group; `--group langchain` holds it at 1.2.11 or newer, as
# `alexein[langchain]` does.
"""The `memory.py` that `alexein-cli init langchain` writes, given to LangChain's own
`create_agent` - with its fake chat model standing in for a provider - against a recorded memory
API: its settings reach the client, and the middleware it makes recalls, remembers and offers the
tools."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("langchain.agents")

from alexein import AlexeinError, ServiceUnavailableError
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import Field

RUN: dict[str, Any] = {
    "config": {"configurable": {"thread_id": "conv-7"}},
    "context": {"user_id": "dana"},
}


class Scripted(GenericFakeChatModel):
    """LangChain's fake chat model, answering whether tools are bound or not, keeping what each
    call was given."""

    seen: list[list[BaseMessage]] = Field(default_factory=list[list[BaseMessage]])

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:  # pyright: ignore[reportIncompatibleMethodOverride]
        return self

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "langchain", answer, **given)


def turn(module: ModuleType) -> tuple[dict[str, Any], Scripted]:
    model = Scripted(messages=iter([AIMessage("You live in Lisbon.", id="ai-1")]))
    agent = create_agent(
        model,
        system_prompt="Be brief.",
        middleware=[module.memory],
        context_schema=module.MemoryContext,
    )
    out = agent.invoke({"messages": [HumanMessage("Where do I live?", id="h-1")]}, **RUN)
    return out, model


def system(call: list[BaseMessage]) -> str:
    first = call[0]
    return first.text if isinstance(first, SystemMessage) else ""


def test_a_run_is_recalled_before_the_model_and_saved_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    out, model = turn(module)

    assert out["messages"][-1].text == "You live in Lisbon."
    assert recorded.routes() == ["search", "add"]
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]  # the client, made on first use
    assert recorded.last.headers["user-agent"].endswith(" langchain")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in system(model.seen[0])
    assert recorded.bodies("add")[0]["items"] == [
        {"session": "conv-7", "id": "h-1", "role": "user", "text": "Where do I live?"},
        {"session": "conv-7", "id": "ai-1", "role": "assistant", "text": "You live in Lisbon."},
    ]


def test_fast_as_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    turn(module)
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]


def test_the_model_gets_the_reading_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch)
    assert [t.name for t in module.memory.tools] == ["memory_search", "memory_open"]
    (tmp_path / "w").mkdir()
    edit = {"    timeout=TIMEOUT,\n": "    timeout=TIMEOUT,\n    write=True,\n"}
    written, _ = load(tmp_path / "w", monkeypatch, edits=edit)
    assert [t.name for t in written.memory.tools] == ["memory_search", "memory_open", "memory_add"]


def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        turn(module)
    assert recorded.requests == []


def test_a_run_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    out, _ = turn(module)
    assert out["messages"][-1].text == "You live in Lisbon."
    assert any("unavailable" in r.message for r in caplog.records)


def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        turn(module)
