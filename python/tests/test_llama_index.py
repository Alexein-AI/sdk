# pyright: reportMissingImports=false
# These run where LlamaIndex is installed: `uv sync --no-default-groups --group dev --group
# llama-index`.
"""`alexein.llama_index`, run inside LlamaIndex's own `Memory`, agents and chat engines - with its
mock models standing in for a provider - against a recorded memory API."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

import anyio
import httpx
import pytest
from conftest import EMPTY_SEARCH, answer, async_memory, ok

pytest.importorskip("llama_index.core")

from llama_index.core.agent.workflow import FunctionAgent
from llama_index.core.base.llms.types import ChatMessage, MessageRole, ToolCallBlock
from llama_index.core.chat_engine import SimpleChatEngine
from llama_index.core.llms import MockLLM
from llama_index.core.llms.mock import MockFunctionCallingLLM
from llama_index.core.memory import Memory

import alexein.llama_index as li
from alexein import AuthenticationError, ServiceUnavailableError
from alexein._integration import UNAVAILABLE

pytestmark = pytest.mark.anyio


def down(request: httpx.Request) -> httpx.Response:
    return ok({"detail": "rebuilding"}, status=503)


def wired(answer_with: Any = answer, **options: Any) -> tuple[li.AlexeinMemoryBlock, Any]:
    strict = options.get("strict", False)
    client, recorded = async_memory(answer_with, fail_open=not strict, integration="llama-index")
    return li.AlexeinMemoryBlock(user_id="dana", client=client, **options), recorded


def memory_of(block: li.AlexeinMemoryBlock, session_id: str = "conv-7") -> Memory:
    # A word count stands in for LlamaIndex's tokenizer, which downloads its tables on first use.
    return Memory.from_defaults(
        session_id=session_id, memory_blocks=[block], tokenizer_fn=lambda s: s.split()
    )


class Scripted:
    """A function-calling model that answers each call with the next of `replies` - text, or
    tool calls - and keeps the messages it was given."""

    def __init__(self, *replies: Any) -> None:
        self.replies = list(replies)
        self.calls: list[list[ChatMessage]] = []

    def __call__(self, messages: Any, **kwargs: Any) -> ChatMessage:
        self.calls.append(list(messages))
        reply = self.replies.pop(0)
        if isinstance(reply, str):
            return ChatMessage(role="assistant", content=reply)
        return ChatMessage(role="assistant", blocks=reply)

    def llm(self) -> MockFunctionCallingLLM:
        return MockFunctionCallingLLM(response_generator=self)


def system(messages: list[ChatMessage]) -> str:
    return "\n".join(m.content or "" for m in messages if m.role == MessageRole.SYSTEM)


def call(name: str, args: dict[str, Any], call_id: str) -> ToolCallBlock:
    return ToolCallBlock(tool_call_id=call_id, tool_name=name, tool_kwargs=args)


def saved(recorded: Any) -> list[tuple[str, str]]:
    return [(i["role"], i["text"]) for b in recorded.bodies("add") for i in b["items"]]


# ------------------------------------------------------------------- recall and remember --


async def test_an_agents_run_is_recalled_before_the_model_and_saved_when_it_ends():
    block, recorded = wired(author="Assistant")
    model = Scripted("You live in Lisbon.")
    agent = FunctionAgent(llm=model.llm(), system_prompt="Be brief.")

    response = await agent.run("Where do I live?", memory=memory_of(block))

    assert str(response) == "You live in Lisbon."
    assert recorded.routes() == ["search", "add", "add"]  # recall, the question, the answer
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("search")[0] == {"query": "Where do I live?"}
    (seen,) = model.calls
    assert "What you remember about this user" in system(seen)
    assert "- Dana lives in Lisbon." in system(seen)
    items = [i for b in recorded.bodies("add") for i in b["items"]]
    assert [(i["role"], i["text"], i.get("author")) for i in items] == [
        ("user", "Where do I live?", None),
        ("assistant", "You live in Lisbon.", "Assistant"),
    ]
    assert {i["session"] for i in items} == {"conv-7"}


async def test_a_tool_loop_searches_once_and_saves_neither_calls_nor_results():
    block, recorded = wired()
    model = Scripted([call("memory_open", {"ref": "mem_f1"}, "c1")], "Lisbon.")
    agent = FunctionAgent(llm=model.llm(), tools=block.tools())
    await agent.run("Where do I live?", memory=memory_of(block))
    assert recorded.routes() == ["search", "add", "open", "add"]
    assert all("Dana lives in Lisbon." in system(c) for c in model.calls)
    assert saved(recorded) == [("user", "Where do I live?"), ("assistant", "Lisbon.")]


async def test_a_conversation_carried_on_saves_each_message_once():
    block, recorded = wired()
    model = Scripted("Hello.", "Lisbon.")
    agent = FunctionAgent(llm=model.llm())
    memory = memory_of(block)
    await agent.run("Hi", memory=memory)
    await agent.run("Where do I live?", memory=memory)
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]
    assert saved(recorded) == [
        ("user", "Hi"),
        ("assistant", "Hello."),
        ("user", "Where do I live?"),
        ("assistant", "Lisbon."),
    ]


async def test_a_new_block_on_an_old_conversation_saves_it_under_the_same_ids():
    """A restart: what was saved is sent again, and edits rather than duplicates it."""
    first, recorded = wired()
    memory = memory_of(first)
    await FunctionAgent(llm=Scripted("Hello.").llm()).run("Hi", memory=memory)
    again, recorded_again = wired()
    memory.memory_blocks = [again]
    await FunctionAgent(llm=Scripted("Lisbon.").llm()).run("Where do I live?", memory=memory)
    ids = {i["id"]: i["text"] for b in recorded.bodies("add") for i in b["items"]}
    ids_again = {i["id"]: i["text"] for b in recorded_again.bodies("add") for i in b["items"]}
    assert ids.items() <= ids_again.items()


def test_a_chat_engine_saves_each_answer_with_the_next_message():
    block, recorded = wired()
    engine = SimpleChatEngine.from_defaults(llm=MockLLM(), memory=memory_of(block))
    engine.chat("Hi")
    assert saved(recorded) == [("user", "Hi")]
    engine.chat("Where do I live?")
    assert [role for role, _ in saved(recorded)] == ["user", "assistant", "user"]
    assert [b["query"] for b in recorded.bodies("search")] == ["Hi", "Where do I live?"]


async def test_messages_moved_out_of_the_short_term_history_are_saved():
    block, recorded = wired()
    said = [ChatMessage(role="user", content="I moved to Lisbon.")]
    await block.aput(said, from_short_term_memory=True, session_id="conv-7")
    assert recorded.bodies("add")[0]["items"][0]["text"] == "I moved to Lisbon."
    await block.aput(said, from_short_term_memory=True, session_id="conv-7")  # already
    assert recorded.routes() == ["add"]


@pytest.mark.parametrize(
    "searched",
    [lambda r: ok(EMPTY_SEARCH), lambda r: ok({"detail": "no such user"}, status=404)],
    ids=["empty", "unknown user"],
)
async def test_a_user_with_no_memory_yet_recalls_nothing(searched: Any):
    block, _ = wired(lambda r: searched(r) if r.url.path.endswith("search") else answer(r))
    model = Scripted("Hello.")
    await FunctionAgent(llm=model.llm(), system_prompt="Be brief.").run(
        "Hi", memory=memory_of(block)
    )
    assert "What you remember" not in system(model.calls[0])


async def test_requests_say_they_came_from_llama_index():
    block, recorded = wired()
    await FunctionAgent(llm=Scripted("Hi.").llm()).run("Hi", memory=memory_of(block))
    assert recorded.last.headers["user-agent"].endswith(" llama-index")


async def test_a_long_message_is_searched_by_its_end():
    block, recorded = wired()
    asked = "x" * 2500 + " Where do I live?"
    await FunctionAgent(llm=Scripted("Lisbon.").llm()).run(asked, memory=memory_of(block))
    query = recorded.bodies("search")[0]["query"]
    assert len(query) == 2000 and query.endswith("Where do I live?")


async def test_recall_and_save_can_be_turned_off():
    block, recorded = wired(recall=False, save=False)
    await FunctionAgent(llm=Scripted("Hi.").llm()).run("Hi", memory=memory_of(block))
    assert recorded.requests == []


def test_whose_memory_is_fixed_when_the_block_is_made():
    with pytest.raises(ValueError):
        li.AlexeinMemoryBlock(user_id=" dana")
    with pytest.raises(ValueError):
        li.AlexeinMemoryBlock()  # type: ignore[call-arg]


# ------------------------------------------------------------------------------- tools --


async def tool_outputs(block: li.AlexeinMemoryBlock) -> dict[str, str]:
    """Every tool called once: what each returned."""
    tools = {t.metadata.get_name(): t for t in block.tools(write=True)}
    args = {"memory_search": {"query": "home"}, "memory_open": {"ref": "mem_f1"}}
    args["memory_add"] = {"text": "Prefers trains."}
    return {name: str((await tool.acall(**args[name])).content) for name, tool in tools.items()}


async def test_tools_are_for_the_blocks_user_never_the_models():
    block, recorded = wired()
    await block.aget([ChatMessage(role="user", content="Hi")], session_id="conv-7")
    recorded.requests.clear()
    outputs = await tool_outputs(block)
    assert "- Dana lives in Lisbon." in outputs["memory_search"]
    assert outputs["memory_search"].endswith("memory_open:\n- mem_f1\n- mem_e1")
    assert outputs["memory_open"].startswith("Dana moved to Lisbon for a job at Acme.")
    assert outputs["memory_add"] == "Saved."
    assert {r.headers["x-alexein-user"] for r in recorded.requests} == {"dana"}
    assert recorded.bodies("add")[0]["items"] == [
        {"text": "Prefers trains.", "kind": "note", "session": "conv-7"}
    ]
    assert [t.metadata.name for t in block.tools()] == ["memory_search", "memory_open"]
    for tool in block.tools(write=True):
        schema = json.dumps(tool.metadata.get_parameters_dict())
        assert "user" not in schema
    search = block.tools()[0].metadata
    assert search.description.startswith("Search what you remember about this user")
    assert "plain language" in json.dumps(search.get_parameters_dict())


async def test_an_agent_calls_the_tools():
    block, recorded = wired()
    model = Scripted([call("memory_search", {"query": "home"}, "c1")], "Lisbon.")
    await FunctionAgent(llm=model.llm(), tools=block.tools()).run("Where?", memory=memory_of(block))
    tool_said = [m for m in model.calls[1] if m.role == MessageRole.TOOL]
    assert "- Dana lives in Lisbon." in (tool_said[0].content or "")
    assert "search" in recorded.routes()[2:]


async def test_the_models_own_mistakes_go_back_to_it():
    def strict(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("open"):
            return ok({"detail": "`ref` must not be empty"}, status=422)
        return answer(request)

    block, _ = wired(strict)
    (_, opener) = block.tools()
    out = await opener.acall(ref="")
    assert str(out.content) == "That did not work: `ref` must not be empty"


# ---------------------------------------------------------------------- when memory fails --


async def test_a_run_goes_ahead_when_memory_is_down(caplog: pytest.LogCaptureFixture):
    block, recorded = wired(down)
    model = Scripted("Still here.")
    response = await FunctionAgent(llm=model.llm()).run("Hi", memory=memory_of(block))
    assert str(response) == "Still here." and "What you remember" not in system(model.calls[0])
    assert "add" in recorded.routes()  # tried, failed open
    assert any("unavailable" in r.message for r in caplog.records)


async def test_tools_tell_the_model_memory_is_down():
    block, _ = wired(down)
    assert set((await tool_outputs(block)).values()) == {UNAVAILABLE}


async def test_strict_raises_instead():
    block, _ = wired(down, strict=True)
    with pytest.raises(ServiceUnavailableError):
        await block.aget([ChatMessage(role="user", content="Hi")])
    with pytest.raises(ServiceUnavailableError):
        await block.tools()[0].acall(query="home")


async def test_a_wrong_key_raises_even_so():
    block, _ = wired(lambda r: ok({"detail": "bad key"}, status=401))
    with pytest.raises(AuthenticationError):
        await block.aget([ChatMessage(role="user", content="Hi")])
    with pytest.raises(AuthenticationError):
        await block.tools()[0].acall(query="home")


def test_importing_it_needs_no_key_and_alexein_alone_never_imports_it():
    env = {"PATH": ""}
    subprocess.run([sys.executable, "-c", "import alexein.llama_index"], check=True, env=env)
    code = "import sys, alexein; print('llama_index' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


def test_making_one_needs_no_key_and_its_client_is_made_on_first_use(
    monkeypatch: pytest.MonkeyPatch,
):
    from alexein import _integration

    made: list[tuple[str, bool, float]] = []
    real = _integration.made_async

    def spy(integration: str, strict: bool, timeout: float = _integration.TIMEOUT):
        made.append((integration, strict, timeout))
        return real(integration, strict, timeout)

    monkeypatch.setattr(_integration, "made_async", spy)
    block = li.AlexeinMemoryBlock(user_id="dana", strict=True, timeout=2.5)
    memory_of(block)
    assert block.client is None and made == []
    monkeypatch.setenv("ALEXEIN_API_KEY", "tm_test")

    async def users() -> None:
        block._user()  # pyright: ignore[reportPrivateUsage]
        block._user()  # pyright: ignore[reportPrivateUsage]

    anyio.run(users)
    assert made == [("llama-index", True, 2.5)]
    anyio.run(users)  # another event loop, another client
    assert len(made) == 2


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
    assert li.AlexeinMemoryBlock(user_id="dana", **given).check is check
