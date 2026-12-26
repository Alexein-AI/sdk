# pyright: reportMissingImports=false
# These run where LlamaIndex is installed: `uv sync --no-default-groups --group dev --group
# llama-index`.
"""The `memory.py` that `alexein-cli init llama-index` writes, its block given to LlamaIndex's own
`Memory` and `FunctionAgent` - with its mock model standing in for a provider - against a recorded
memory API: its settings reach the client, and each block recalls and saves for the app user it
was made for."""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import STRICT, Answer, answer, down, load_memory_file

pytest.importorskip("llama_index.core")

from alexein import AlexeinError, ServiceUnavailableError
from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.base.llms.types import ChatMessage, MessageRole
from llama_index.core.llms.mock import MockFunctionCallingLLM
from llama_index.core.memory import Memory

pytestmark = pytest.mark.anyio


def load(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: Answer = answer, **given: Any
) -> tuple[ModuleType, Any]:
    return load_memory_file(tmp_path, monkeypatch, "llama-index", answer, **given)


async def turn(module: ModuleType, user_id: str = "dana") -> tuple[str, list[list[ChatMessage]]]:
    seen: list[list[ChatMessage]] = []

    def reply(messages: Any, **kwargs: Any) -> ChatMessage:
        seen.append(list(messages))
        return ChatMessage(role="assistant", content="You live in Lisbon.")

    block = module.memory_block(user_id)
    # A word count stands in for LlamaIndex's tokenizer, which downloads its tables on first use.
    memory = Memory.from_defaults(
        session_id="conv-7", memory_blocks=[block], tokenizer_fn=lambda s: s.split()
    )
    agent = FunctionAgent(llm=MockFunctionCallingLLM(response_generator=reply), tools=block.tools())
    response = await agent.run("Where do I live?", memory=memory)
    return str(response), seen


def system(messages: list[ChatMessage]) -> str:
    return "\n".join(m.content or "" for m in messages if m.role == MessageRole.SYSTEM)


async def test_a_run_is_recalled_before_the_model_and_saved_when_it_ends(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, recorded = load(tmp_path, monkeypatch)

    answered, seen = await turn(module)

    assert answered == "You live in Lisbon."
    assert recorded.routes() == ["search", "add", "add"]  # recall, the question, the answer
    assert recorded.users() == {"dana"}
    assert recorded.timeouts == [module.TIMEOUT]
    assert recorded.last.headers["user-agent"].endswith(" llama-index")
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": True}]
    assert "- Dana lives in Lisbon." in system(seen[0])
    items = [i for b in recorded.bodies("add") for i in b["items"]]
    assert [(i["role"], i["text"], i["session"]) for i in items] == [
        ("user", "Where do I live?", "conv-7"),
        ("assistant", "You live in Lisbon.", "conv-7"),
    ]


async def test_each_block_is_one_users(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, fast=False)
    await turn(module, "sam")
    assert recorded.users() == {"sam"}
    assert recorded.bodies("search") == [{"query": "Where do I live?", "fast": False}]
    block = module.memory_block("sam")
    assert [t.metadata.name for t in block.tools()] == ["memory_search", "memory_open"]
    names = [t.metadata.name for t in block.tools(write=True)]
    assert names == ["memory_search", "memory_open", "memory_add"]


async def test_importing_needs_no_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, recorded = load(tmp_path, monkeypatch, key=None)
    with pytest.raises(AlexeinError, match="ALEXEIN_API_KEY"):
        await turn(module)
    assert recorded.requests == []


async def test_a_run_goes_on_while_memory_is_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module, _ = load(tmp_path, monkeypatch, down)
    answered, _ = await turn(module)
    assert answered == "You live in Lisbon."


async def test_strict_as_written_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module, _ = load(tmp_path, monkeypatch, down, edits=STRICT)
    with pytest.raises(ServiceUnavailableError):
        await turn(module)
