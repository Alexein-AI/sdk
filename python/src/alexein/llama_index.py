# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false, reportIncompatibleMethodOverride=false, reportIncompatibleVariableOverride=false
# LlamaIndex is not installed in every test environment (pyproject.toml): where it is not, its
# types are unknown, and these checks would fail on that alone.
"""Long-term memory for LlamaIndex: `pip install "alexein[llama-index]"`. Needs
`llama-index-core` 0.14.12 or newer.

```python
from llama_index.core.memory import Memory
from alexein.llama_index import AlexeinMemoryBlock

block = AlexeinMemoryBlock(user_id="dana")
memory = Memory.from_defaults(session_id="conv-7", memory_blocks=[block])
agent = FunctionAgent(llm=llm, tools=block.tools())
await agent.run("Where do I live?", memory=memory)
```

`AlexeinMemoryBlock` is a LlamaIndex memory block, so it works wherever a `Memory` does: an agent,
an agent workflow, a chat engine. Each time the memory is read for the model, what memory holds
for the latest user message goes into the system message, and the messages of the conversation
not yet saved - the user's, and the assistant's final answers - are saved, so an agent's run is
saved when it ends and a chat engine's turn with its next message. Tool calls and their results
are not saved. Messages the memory moves out of its short-term history are saved too, if they
were not already.

Whose memory is read is decided by your code, never by the model: the block is made for one app
user (`user_id`), and so are its tools. The memory's `session_id` is the session what is saved
belongs to.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import weakref
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

from llama_index.core.base.llms.types import ChatMessage, MessageRole, TextBlock, ToolCallBlock
from llama_index.core.bridge.pydantic import BaseModel, Field, PrivateAttr
from llama_index.core.memory.memory import BaseMemoryBlock
from llama_index.core.tools import FunctionTool

from alexein import _integration as shared
from alexein._async_user import AsyncUser
from alexein._calls import checked_user
from alexein._client import AsyncMemory
from alexein._errors import AlexeinError, NotFoundError
from alexein._types import Item

__all__ = ["AlexeinMemoryBlock"]


class _Query(BaseModel):
    query: str = Field(description="What to look up, in plain language.")


class _Ref(BaseModel):
    ref: str = Field(description="A ref memory_search gave.")


class _Note(BaseModel):
    text: str = Field(description="One plain sentence.")


# How long one recall serves the same message: the reads of one tool loop share it.
_FRESH = 120.0
# How many saved messages a block keeps track of, so it does not send them again.
_KEPT = 5000

# The clients made on first use, one per event loop: an async client belongs to the loop it first
# ran on, and LlamaIndex's sync methods may run each call on a loop of its own.
_made: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[tuple[bool, float], AsyncMemory]
] = weakref.WeakKeyDictionary()


def _text(message: ChatMessage) -> str:
    return "\n".join(b.text for b in message.blocks if isinstance(b, TextBlock)).strip()


def _kept(message: ChatMessage) -> bool:
    """Whether a message is saved: the user's, and the assistant's that answer rather than call
    a tool."""
    if message.role == MessageRole.USER:
        return True
    if message.role != MessageRole.ASSISTANT:
        return False
    calls = message.additional_kwargs.get("tool_calls")
    return not calls and not any(isinstance(b, ToolCallBlock) for b in message.blocks)


class AlexeinMemoryBlock(BaseMemoryBlock[str]):
    """Long-term memory for one app user, as a LlamaIndex memory block:
    `Memory.from_defaults(memory_blocks=[AlexeinMemoryBlock(user_id="dana")])`.

    `client` is an `AsyncMemory`; without one, one is made on first use, failing open, with a
    10 s timeout. `check=True` checks each memory against the question, at one paid model call.
    `max_chars` bounds what goes into the system message. `strict` raises when memory is down,
    where by default the conversation goes on without it. A wrong key raises either way.
    `timeout` is the seconds each attempt of the client made on first use may take. `author` is
    the name the assistant's answers are saved under. `recall` and `save` turn recalling and
    saving on or off."""

    name: str = Field(default="alexein_memory", description="The name of the memory block.")
    user_id: str = Field(description="The app user whose memory this is, chosen by your code.")
    client: AsyncMemory | None = Field(default=None, exclude=True)
    check: bool = False
    max_chars: int = 4000
    strict: bool = False
    timeout: float = shared.TIMEOUT
    author: str | None = None
    recall: bool = True
    save: bool = True
    _session: str | None = PrivateAttr(default=None)
    _recalled: dict[tuple[str | None, str], tuple[float, str]] = PrivateAttr(default_factory=dict)
    _saved: OrderedDict[str, None] = PrivateAttr(default_factory=OrderedDict)

    def __init__(self, **fields: Any) -> None:
        # `fast`, the old name for `check` the other way round, is still taken.
        if "fast" in fields:
            fields["check"] = shared.checking(fields.get("check", False), fields.pop("fast"))
        super().__init__(**fields)

    def model_post_init(self, context: Any, /) -> None:
        super().model_post_init(context)
        checked_user(self.user_id)  # raises now for an id memory cannot hold

    def _client(self) -> AsyncMemory:
        if self.client is not None:
            return self.client
        mine = _made.setdefault(asyncio.get_running_loop(), {})
        key = (self.strict, self.timeout)
        if key not in mine:
            mine[key] = shared.made_async("llama-index", self.strict, self.timeout)
        return mine[key]

    def _user(self) -> AsyncUser:
        return self._client().user(self.user_id)

    # ----------------------------------------------------------------- recall and remember --

    async def _aget(self, messages: list[ChatMessage] | None = None, **block_kwargs: Any) -> str:
        """What memory holds for the latest user message, for the system message; and the
        conversation's messages not yet saved, saved."""
        messages = messages or []
        given = block_kwargs.get("session_id")
        session = self._session = str(given) if given else None  # the tools' session too
        asked = next((_text(m) for m in reversed(messages) if m.role == MessageRole.USER), "")
        found = await self._recall(session, asked) if self.recall and asked else ""
        if self.save:  # after the search, so it never finds the message it was asked
            await self._remember(session, messages)
        return shared.prompt(found)

    async def _aput(self, messages: list[ChatMessage]) -> None:
        """Messages the memory moves out of its short-term history: saved, if not already."""
        if self.save:
            given = messages[0].additional_kwargs.get("session_id") if messages else None
            await self._remember(str(given) if given else self._session, messages)

    async def _recall(self, session: str | None, asked: str) -> str:
        key = (session, asked)
        now = time.monotonic()
        held = self._recalled.get(key)
        if held is not None and now - held[0] < _FRESH:
            return held[1]
        text = ""
        try:
            found = await self._user().search(asked[-shared.MAX_QUERY :], check=self.check or None)
            text = "" if found.failed else found.context(self.max_chars)
        except NotFoundError:  # nothing saved for this user yet
            pass
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
        self._recalled = {k: v for k, v in self._recalled.items() if now - v[0] < _FRESH}
        self._recalled[key] = (now, text)
        return text

    def _item(self, session: str | None, message: ChatMessage) -> Item | None:
        text = _text(message)
        if not text or not _kept(message):
            return None
        role = "user" if message.role == MessageRole.USER else "assistant"
        turn = f"{session}|{role}|{text}"
        item = Item(id=hashlib.sha256(turn.encode()).hexdigest()[:24], role=role, text=text)
        if role == "assistant" and self.author:
            item["author"] = self.author
        return item

    async def _remember(self, session: str | None, messages: Sequence[ChatMessage]) -> None:
        items: dict[str, Item] = {}
        for message in messages:
            item = self._item(session, message)
            id = item.get("id", "") if item is not None else ""
            if item is not None and id not in self._saved:
                items[id] = item
        if not items:
            return
        try:
            saved = await self._user().add(list(items.values()), session=session)
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return
        if saved.failed:
            return  # tried again on the next read
        for id in items:
            self._saved[id] = None
        while len(self._saved) > _KEPT:
            self._saved.popitem(last=False)

    # ------------------------------------------------------------------------------- tools --

    def tools(self, write: bool = False) -> list[FunctionTool]:
        """`memory_search` and `memory_open` for an agent, and `memory_add` with `write`, for
        this block's user: `FunctionAgent(..., tools=block.tools())`. The user is fixed by your
        code, never asked of the model."""

        async def memory_search(query: str) -> str:
            try:
                found = await self._user().search(
                    query[-shared.MAX_QUERY :], check=self.check or None
                )
            except NotFoundError:
                return shared.NOTHING_FOUND
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.found_text(found, self.max_chars)

        async def memory_open(ref: str) -> str:
            try:
                return shared.opened_text(await self._user().open(ref))
            except AlexeinError as error:
                return shared.told(error, self.strict)

        async def memory_add(text: str) -> str:
            try:
                saved = await self._user().add(text, kind="note", session=self._session)
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.UNAVAILABLE if saved.failed else shared.SAVED

        def tool(fn: Any, schema: type[BaseModel], description: str) -> FunctionTool:
            return FunctionTool.from_defaults(
                async_fn=fn, name=fn.__name__, description=description, fn_schema=schema
            )

        made = [
            tool(memory_search, _Query, shared.SEARCH_DESCRIPTION),
            tool(memory_open, _Ref, shared.OPEN_DESCRIPTION),
        ]
        if write:
            made.append(tool(memory_add, _Note, shared.ADD_DESCRIPTION))
        return made
