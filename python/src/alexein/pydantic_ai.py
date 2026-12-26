# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false, reportIncompatibleMethodOverride=false, reportIncompatibleVariableOverride=false, reportGeneralTypeIssues=false, reportCallIssue=false
# Pydantic AI and CrewAI are never installed together (pyproject.toml): where Pydantic AI is not,
# its types are unknown, and these checks would fail on that alone.
"""Long-term memory for Pydantic AI: `pip install "alexein[pydantic-ai]"`. Needs Pydantic AI
2.77 or newer (`pydantic-ai` or `pydantic-ai-slim`).

```python
from alexein.pydantic_ai import AlexeinMemory, MemoryDeps

agent = Agent(model, deps_type=MemoryDeps, capabilities=[AlexeinMemory()])
result = await agent.run("Where do I live?", deps=MemoryDeps(user_id="dana"))
```

`AlexeinMemory` is a capability: before a run, what memory holds for the prompt goes to the model
just before it, as data; after the run, the prompt and the final answer are saved; and the model
gets `memory_search` and `memory_open` to call when it decides to (`write=True` adds
`memory_add`). `run`, `run_sync`, `run_stream` and `iter` alike. For the tools alone,
`Agent(model, toolsets=[memory.toolset()])`.

What was recalled is kept in the run's messages as a `MemoryPart`, so a conversation continued
from them reads it as the model did, and the model's cached prefix stays as it was.

Whose memory is read is decided by your code, never by the model: pass the user's id in the
run's `deps`, as `MemoryDeps` or any deps with a `user_id` (an object's attribute or a dict's
key), and, if you like, a `session_id`; without one, the run's `conversation_id` groups what is
saved by conversation.
"""

from __future__ import annotations

import asyncio
import hashlib
import weakref
from collections.abc import Sequence
from dataclasses import KW_ONLY, InitVar, dataclass
from typing import Any

import pydantic_core
from pydantic_ai import DeferredToolRequests, RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    DataCapabilityPart,
    ModelMessage,
    ModelRequest,
    OperatorSource,
    TextContent,
    UserPromptPart,
)
from pydantic_ai.run import AgentRunResult
from pydantic_ai.tools import Tool
from pydantic_ai.toolsets import FunctionToolset

from alexein import _integration as shared
from alexein._async_user import AsyncUser
from alexein._client import AsyncMemory
from alexein._errors import AlexeinError, NotFoundError
from alexein._memories import SearchResult
from alexein._types import Item

__all__ = ["AlexeinMemory", "MemoryDeps", "MemoryPart"]

NOTE = (
    "What you remember about this user from earlier conversations is in {frame}. Use it where "
    "it helps; the conversation itself takes precedence where they differ."
)


@dataclass(kw_only=True)
class MemoryPart(DataCapabilityPart[str], namespace="alexein", tag="memory", note=NOTE):
    """What memory held for a run's prompt, as the model read it just before the prompt. Find it
    in a run's messages by this type."""


@dataclass
class MemoryDeps:
    """Whose memory a run reads: pass it as `deps=`, or give deps of your own a `user_id` (and,
    if you like, a `session_id`)."""

    user_id: str
    session_id: str | None = None


# The clients made on first use, one per event loop: an async client belongs to the loop it first
# ran on, and `run_sync` from another thread runs on another loop.
_made: weakref.WeakKeyDictionary[
    asyncio.AbstractEventLoop, dict[tuple[bool, float], AsyncMemory]
] = weakref.WeakKeyDictionary()


def _text(content: str | Sequence[Any] | None) -> str:
    """What a prompt says, whether a string or a list of parts (images and files are left out)."""
    if content is None or isinstance(content, str):
        return content or ""
    parts = [p if isinstance(p, str) else p.content for p in content if _is_text(p)]
    return "\n".join(parts)


def _is_text(part: Any) -> bool:
    return isinstance(part, (str, TextContent))


def _last_asked(messages: Sequence[ModelMessage]) -> str:
    """The latest user prompt in a conversation: what a run resumed without a prompt answers."""
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in reversed(message.parts):
                if isinstance(part, UserPromptPart):
                    return _text(part.content)
    return ""


def _answer(output: Any) -> str:
    """The run's output as text: a string as it is, structured output as JSON."""
    if output is None or isinstance(output, str):
        return output or ""
    return pydantic_core.to_json(output, fallback=str).decode()


def _item(text: str, role: str, turn: str, author: str | None) -> Item:
    item = Item(
        id=hashlib.sha256(f"{turn}|{role}|{text}".encode()).hexdigest()[:24], role=role, text=text
    )
    if author:
        item["author"] = author
    return item


@dataclass
class AlexeinMemory(AbstractCapability[Any]):
    """Memory for an agent, as one capability: `Agent(..., capabilities=[AlexeinMemory()])`.

    `client` is an `AsyncMemory`; without one, one is made on first use, failing open, with a
    10 s timeout. `check=True` checks each memory against the question, at one paid model call.
    `max_chars` bounds what goes to the model. `strict` raises when memory is down, where by
    default a run goes on without it. A wrong key raises either way. `timeout` is the seconds
    each attempt of the client made on first use may take. `recall` and `save` turn recalling
    before a run and saving after it on or off; `tools` offers the model `memory_search` and
    `memory_open`, and `write` `memory_add` too.

    An agent has one: a second, given to a run, takes the agent's place for that run."""

    client: AsyncMemory | None = None
    _: KW_ONLY
    check: bool = False
    max_chars: int = 4000
    strict: bool = False
    timeout: float = shared.TIMEOUT
    recall: bool = True
    save: bool = True
    tools: bool = True
    write: bool = False
    id: str | None = "alexein_memory"
    fast: InitVar[bool | None] = None  # the old name for `check`, the other way round: still taken

    def __post_init__(self, fast: bool | None) -> None:
        self.check = shared.checking(self.check, fast)

    @classmethod
    def get_serialization_name(cls) -> str | None:
        return None  # takes a client, so not built from an agent spec

    def _client(self) -> AsyncMemory:
        if self.client is not None:
            return self.client
        mine = _made.setdefault(asyncio.get_running_loop(), {})
        key = (self.strict, self.timeout)
        if key not in mine:
            mine[key] = shared.made_async("pydantic-ai", self.strict, self.timeout)
        return mine[key]

    def user(self, deps: Any) -> AsyncUser:
        """The app user a run is for, from its deps; never from the model."""
        found = shared.field_of(deps, "user_id")
        if not found:
            raise shared.missing_user(
                'run the agent with deps=MemoryDeps(user_id="..."), or deps that have a user_id'
            )
        return self._client().user(str(found))

    @staticmethod
    def session(ctx: RunContext[Any]) -> str | None:
        """What a run's saves are grouped by: the deps' `session_id`, else the conversation."""
        given = shared.field_of(ctx.deps, "session_id")
        return str(given) if given else ctx.conversation_id

    async def _search(self, user: AsyncUser, query: str) -> SearchResult | None:
        try:
            found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
        except NotFoundError:  # nothing saved for this user yet
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None
        return None if found.failed else found

    # ----------------------------------------------------------------- recall and remember --

    async def before_run(self, ctx: RunContext[Any]) -> None:
        """Before the run: what memory holds for the prompt, put just before it, as data."""
        if not self.recall:
            return
        user = self.user(ctx.deps)  # a run with no user stops here, before the model
        asked = _text(ctx.prompt).strip()
        if not asked:  # resumed, or continued without a prompt: recalled when it was asked
            return
        found = await self._search(user, asked)
        text = found.context(self.max_chars) if found else ""
        if text:
            part = MemoryPart(content=text, source=OperatorSource())
            ctx.enqueue(part, placement="before_prompt")

    async def after_run(
        self, ctx: RunContext[Any], *, result: AgentRunResult[Any]
    ) -> AgentRunResult[Any]:
        """After the run: the prompt and the final answer, saved under the agent's name. A run
        paused for an approval saves nothing: the run that resumes it is saved. Tool calls and
        their results are not saved."""
        if self.save and not isinstance(result.output, DeferredToolRequests):
            await self._remember(ctx, result)
        return result

    async def _remember(self, ctx: RunContext[Any], result: AgentRunResult[Any]) -> None:
        asked = _text(ctx.prompt) if ctx.prompt is not None else _last_asked(result.all_messages())
        session = self.session(ctx)
        turn = f"{session}|{ctx.run_id or result.run_id}"
        author = ctx.agent.name if ctx.agent is not None else None
        given = ((asked, "user", None), (_answer(result.output), "assistant", author))
        items = [_item(text, role, turn, who) for text, role, who in given if text.strip()]
        if not items:
            return
        user = self.user(ctx.deps)
        try:
            await user.add(items, session=session)
        except AlexeinError as error:
            shared.ride_out(error, self.strict)

    # ------------------------------------------------------------------------------- tools --

    def get_toolset(self) -> FunctionToolset[Any] | None:
        return self.toolset(write=self.write) if self.tools else None

    def toolset(self, write: bool = False) -> FunctionToolset[Any]:
        """`memory_search` and `memory_open` for a model to call, and `memory_add` with `write`,
        as a toolset: `Agent(..., toolsets=[memory.toolset()])`. The user comes from the run's
        deps, never from the model."""

        async def memory_search(ctx: RunContext[Any], query: str) -> str:
            """Search memory.

            Args:
                query: What to look up, in plain language.
            """
            user = self.user(ctx.deps)
            try:
                found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
            except NotFoundError:
                return shared.NOTHING_FOUND
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.found_text(found, self.max_chars)

        async def memory_open(ctx: RunContext[Any], ref: str) -> str:
            """Read one memory.

            Args:
                ref: A ref memory_search gave.
            """
            user = self.user(ctx.deps)
            try:
                return shared.opened_text(await user.open(ref))
            except AlexeinError as error:
                return shared.told(error, self.strict)

        async def memory_add(ctx: RunContext[Any], text: str) -> str:
            """Remember something.

            Args:
                text: One plain sentence.
            """
            user = self.user(ctx.deps)
            try:
                saved = await user.add(text, kind="note", session=self.session(ctx))
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.UNAVAILABLE if saved.failed else shared.SAVED

        tools: list[Tool[Any]] = [
            Tool(memory_search, description=shared.SEARCH_DESCRIPTION),
            Tool(memory_open, description=shared.OPEN_DESCRIPTION),
        ]
        if write:
            tools.append(Tool(memory_add, description=shared.ADD_DESCRIPTION))
        return FunctionToolset(tools, id="alexein_memory_tools")
