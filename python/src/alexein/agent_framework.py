# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedFunctionDecorator=false, reportUntypedBaseClass=false
# Microsoft Agent Framework is not in the default test environment (pyproject.toml): where it is
# not installed, its types are unknown, and these checks would fail on that alone.
"""Long-term memory for Microsoft Agent Framework: `pip install "alexein[agent-framework]"`.

Needs `agent-framework-core` 1.15 or newer (`agent-framework` brings it).

```python
from agent_framework import Agent
from alexein.agent_framework import AlexeinContextProvider

memory = AlexeinContextProvider(user_id="dana")
agent = Agent(client, instructions="Be brief.", context_providers=[memory], tools=memory.tools())
session = agent.create_session(session_id="conv-7")
result = await agent.run("Where do I live?", session=session)
```

A context provider: before each run it searches with the user's latest message and adds what it
finds to the run's instructions, so every model call of the run has it and it never lands in the
session's history; after the run it saves the user's message and the final answer.

Whose memory is read is decided by your code, never by the model: give `user_id` to the provider,
or leave it out and set `session.state["user_id"]` on each user's session, to serve every user
from one agent. The session's id groups what is saved by conversation.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Annotated, Any

from agent_framework import (
    AgentSession,
    ContextProvider,
    FunctionInvocationContext,
    FunctionTool,
    HistoryProvider,
    Message,
    MiddlewareFailure,
    SessionContext,
    tool,
)

from alexein import _integration as shared
from alexein._async_user import AsyncUser
from alexein._client import AsyncMemory
from alexein._errors import AlexeinError, NotFoundError
from alexein._memories import SearchResult
from alexein._types import Item

__all__ = ["AlexeinContextProvider"]

# Where the user id is read from a session's state when the provider is given none.
USER_KEY = "user_id"
# Where a run's own id is kept, for a response that came without one.
_TURN = "alexein.turn"


def _said(messages: list[Message]) -> str:
    """The last thing the user said in `messages`, or empty."""
    for message in reversed(messages):
        if message.role == "user" and message.text.strip():
            return message.text.strip()
    return ""


async def _asked(agent: Any, session: AgentSession, context: SessionContext) -> str:
    """The user's message this run answers: the newest in its input or - for a run that resumes
    after an approval, whose input holds only the answer to it - in the session's history."""
    if asked := _said(context.input_messages):
        return asked
    for provider in getattr(agent, "context_providers", None) or []:
        if isinstance(provider, HistoryProvider):
            state = session.state.get(provider.source_id)
            if asked := _said(await provider.get_messages(session.session_id, state=state)):
                return asked
    return ""


def _answer(context: SessionContext) -> str:
    """The final answer: the last assistant message with text, not what it said between tools."""
    response = context.response
    for message in reversed(response.messages if response else []):
        if message.role == "assistant" and message.text.strip():
            return message.text
    return ""


def _item(text: str, role: str, turn: str, author: str | None) -> Item:
    item = Item(
        id=hashlib.sha256(f"{turn}|{role}|{text}".encode()).hexdigest()[:24], role=role, text=text
    )
    if author:
        item["author"] = author
    return item


class AlexeinContextProvider(ContextProvider):
    """Memory for an agent: pass it in `Agent(..., context_providers=[memory])`, and
    `memory.tools()` as the agent's tools for a model to look things up itself.

    `user_id` is whose memory it is; without one, each run reads `session.state["user_id"]`.
    `client` is an `AsyncMemory`; without one, one is made on first use, failing open, with a
    10 s timeout. `check=True` checks each memory against the question, at one paid model call.
    `max_chars` bounds what goes into the instructions. `strict` raises when memory is down,
    where by default a run goes on without it. A wrong key raises either way. `timeout` is the
    seconds each attempt of the client made on first use may take."""

    DEFAULT_SOURCE_ID = "alexein"

    def __init__(
        self,
        client: AsyncMemory | None = None,
        *,
        user_id: str | None = None,
        check: bool = False,
        fast: bool | None = None,  # the old name for `check`, the other way round: still taken
        max_chars: int = 4000,
        strict: bool = False,
        timeout: float = shared.TIMEOUT,
        source_id: str = DEFAULT_SOURCE_ID,
    ) -> None:
        super().__init__(source_id)
        self.user_id = user_id
        self.check = shared.checking(check, fast)
        self.max_chars = max_chars
        self.strict = strict
        self.timeout = timeout
        self._client = client
        self._tools: dict[bool, list[FunctionTool]] = {}

    def user(self, session: AgentSession | None) -> AsyncUser:
        """The app user a run is for: the provider's `user_id`, else the session's; never the
        model's."""
        found = self.user_id or (session.state.get(USER_KEY) if session else None)
        if not found:
            raise shared.missing_user(
                'give AlexeinContextProvider(user_id="..."), or set session.state["user_id"] on '
                "the session you run the agent with"
            )
        if self._client is None:
            self._client = shared.made_async("agent-framework", self.strict, self.timeout)
        return self._client.user(str(found))

    async def _search(self, user: AsyncUser, query: str) -> SearchResult | None:
        try:
            found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
        except NotFoundError:  # nothing saved for this user yet
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None
        return None if found.failed else found

    async def before_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: SessionContext,
        state: dict[str, Any],
    ) -> None:
        """Before the model: what memory holds for the user's latest message, added to the run's
        instructions."""
        user = self.user(session)
        asked = await _asked(agent, session, context)
        found = await self._search(user, asked) if asked else None
        if block := shared.prompt(found.context(self.max_chars) if found else ""):
            context.extend_instructions(self.source_id, block)

    async def after_run(
        self,
        *,
        agent: Any,
        session: AgentSession,
        context: SessionContext,
        state: dict[str, Any],
    ) -> None:
        """After the run: save the user's message and the final answer, under the agent's name,
        in the session. Tool calls and their results are not saved, and a run paused for an
        approval saves nothing: the run that resumes it saves the turn. Needs a key that
        writes."""
        response = context.response
        if response is None or response.user_input_requests:
            return
        turn = response.response_id or context.metadata.setdefault(_TURN, uuid.uuid4().hex)
        turn = f"{session.session_id}|{turn}"
        given = (
            (await _asked(agent, session, context), "user", None),
            (_answer(context), "assistant", getattr(agent, "name", None)),
        )
        items = [_item(text, role, turn, author) for text, role, author in given if text.strip()]
        if not items:
            return
        user = self.user(session)
        try:
            await user.add(items, session=session.session_id)
        except AlexeinError as error:
            shared.ride_out(error, self.strict)

    def tools(self, write: bool = False) -> list[FunctionTool]:
        """`memory_search` and `memory_open` for a model to call, and `memory_add` with `write`.
        The user comes from this provider or the run's session, never from the model."""
        if write not in self._tools:
            self._tools[write] = self._made_tools(write)
        return self._tools[write]

    def _made_tools(self, write: bool) -> list[FunctionTool]:
        # `ctx` is filled in by the agent and never shown to the model.
        @tool(name="memory_search", description=shared.SEARCH_DESCRIPTION)
        async def memory_search(
            query: Annotated[str, "What to look up, in plain language."],
            ctx: FunctionInvocationContext,
        ) -> str:
            user = self._tool_user(ctx)
            try:
                found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
            except NotFoundError:
                return shared.NOTHING_FOUND
            except AlexeinError as error:
                return self._told(error)
            return shared.found_text(found, self.max_chars)

        @tool(name="memory_open", description=shared.OPEN_DESCRIPTION)
        async def memory_open(
            ref: Annotated[str, "A ref memory_search gave."], ctx: FunctionInvocationContext
        ) -> str:
            user = self._tool_user(ctx)
            try:
                return shared.opened_text(await user.open(ref))
            except AlexeinError as error:
                return self._told(error)

        @tool(name="memory_add", description=shared.ADD_DESCRIPTION)
        async def memory_add(
            text: Annotated[str, "One plain sentence."], ctx: FunctionInvocationContext
        ) -> str:
            user = self._tool_user(ctx)
            session = ctx.session.session_id if ctx.session else None
            try:
                saved = await user.add(text, kind="note", session=session)
            except AlexeinError as error:
                return self._told(error)
            return shared.UNAVAILABLE if saved.failed else shared.SAVED

        tools: list[FunctionTool] = [memory_search, memory_open]
        return [*tools, memory_add] if write else tools

    def _tool_user(self, ctx: FunctionInvocationContext) -> AsyncUser:
        try:
            return self.user(ctx.session)
        except ValueError as error:
            raise MiddlewareFailure(str(error)) from error

    def _told(self, error: AlexeinError) -> str:
        """What the model is told when a tool fails: memory is down, nothing is held, or what
        was wrong with what it asked. A wrong key, or an outage under `strict`, stops the run -
        the agent would otherwise hand the model the error and go on: those are yours to fix."""
        try:
            return shared.told(error, self.strict)
        except AlexeinError as raised:
            raise MiddlewareFailure(str(raised)) from raised
