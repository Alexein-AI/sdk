# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false, reportUntypedFunctionDecorator=false
# Strands Agents is installed only with its group (pyproject.toml): where it is not, its types are
# unknown, and these checks would fail on that alone.
"""Long-term memory for Strands Agents: `pip install "alexein[strands]"` (strands-agents
1.62 or newer).

```python
from alexein.strands import AlexeinHooks

memory = AlexeinHooks(user_id="dana")
agent = Agent(model=..., hooks=[memory], tools=memory.tools())
agent("Where do I live?")
```

Before each invocation, what memory holds for the user's message is added to the system prompt
of every model call in it, so it never lands in the conversation; after it, the user's message
and the answer are saved under the agent's name, in the agent's session. `tools()` are
`memory_search` and `memory_open`, and `memory_add` with `write=True`.

Whose memory is read is decided by your code, never by the model: `AlexeinHooks(user_id=...)`,
else `user_id` in the invocation's state (`agent("...", invocation_state={"user_id": ...})`),
else in the agent's state (`Agent(state={"user_id": ...})`). The session is
`AlexeinHooks(session_id=...)`, else the agent's own `session_id`. `memory_hooks` and
`memory_tools` at module level use one `AlexeinHooks()`, which reads ALEXEIN_API_KEY on first use.
"""

from __future__ import annotations

import asyncio
import hashlib
import uuid
import weakref
from collections.abc import Callable
from typing import Any

from strands import tool
from strands.hooks import (
    AfterInvocationEvent,
    AgentInitializedEvent,
    BeforeInvocationEvent,
    HookProvider,
    HookRegistry,
)
from strands.middleware import InvokeModelContext, InvokeModelStage
from strands.types.tools import AgentTool, ToolContext

from alexein import _integration as shared
from alexein._calls import checked_user
from alexein._client import Memory
from alexein._errors import AlexeinError, NotFoundError
from alexein._memories import SearchResult
from alexein._types import Item
from alexein._user import User

__all__ = ["AlexeinHooks", "memory_hooks", "memory_tools"]

# What a hook or a tool asks of a user's memory, and makes of the answer.
Ask = Callable[[User], Any]
Show = Callable[[Any], str]


def _text(message: Any) -> str:
    """What a message's text blocks say; "" for one with none (a tool result)."""
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return ""
    parts = [block.get("text") for block in content if isinstance(block, dict)]
    return "\n".join(p for p in parts if isinstance(p, str))


def _asked(messages: Any) -> str:
    """The last user message with text in `messages`, or ""."""
    for message in reversed(messages or []):
        said = _text(message).strip() if isinstance(message, dict) else ""
        if said and message.get("role") == "user":
            return said
    return ""


def _item(text: str, role: str, turn: str, author: str | None) -> Item:
    """Kept under an id made from the invocation, so a retried save edits rather than adds."""
    said = f"{turn}|{role}|{text}"
    item = Item(id=hashlib.sha256(said.encode()).hexdigest()[:24], role=role, text=text)
    if author:
        item["author"] = author
    return item


class AlexeinHooks(HookProvider):
    """Memory for a Strands agent: `Agent(hooks=[memory], tools=memory.tools())`.

    `client` is a `Memory`; without one, one is made on first use, failing open, with a 10 s
    timeout. `user_id` fixes whose memory this is; without it, the invocation's or the agent's
    state names the user. `session_id` groups what is saved; without it, the agent's session.
    `check=True` checks each memory against the question, at one paid model call. `max_chars`
    bounds what goes into the system prompt. `strict` raises when memory is down, where by
    default an invocation goes on without it. A wrong key raises either way. `timeout` is the
    seconds each attempt of the client made on first use may take."""

    def __init__(
        self,
        client: Memory | None = None,
        *,
        user_id: str | None = None,
        session_id: str | None = None,
        check: bool = False,
        fast: bool | None = None,  # the old name for `check`, the other way round: still taken
        max_chars: int = 4000,
        strict: bool = False,
        timeout: float = shared.TIMEOUT,
    ) -> None:
        self.user_id = checked_user(user_id) if user_id is not None else None
        self.session_id = session_id
        self.check = shared.checking(check, fast)
        self.max_chars = max_chars
        self.strict = strict
        self.timeout = timeout
        self._client = client
        # Where this provider keeps an invocation's recall and turn: in the invocation's own
        # state, so two agents, or two providers on one agent, never share them.
        self._key = f"alexein:{id(self)}"
        self._wired: weakref.WeakSet[Any] = weakref.WeakSet()
        self._tools: dict[bool, list[AgentTool]] = {}

    def register_hooks(self, registry: HookRegistry, **kwargs: Any) -> None:
        registry.add_callback(AgentInitializedEvent, self._initialized)
        registry.add_callback(BeforeInvocationEvent, self.recall)
        registry.add_callback(AfterInvocationEvent, self.remember)

    def user(self, agent: Any, invocation_state: dict[str, Any] | None = None) -> User:
        """The app user an invocation is for: `user_id` if given, else the invocation's state,
        else the agent's; never the model's."""
        found = (
            self.user_id or (invocation_state or {}).get("user_id") or _state(agent).get("user_id")
        )
        if not found:
            raise shared.missing_user(
                'make the hooks with AlexeinHooks(user_id="..."), or give the agent '
                'state={"user_id": "..."}, or invoke it with invocation_state={"user_id": "..."}'
            )
        if self._client is None:
            self._client = shared.made("strands", self.strict, self.timeout)
        return self._client.user(str(found))

    def session(self, agent: Any) -> str | None:
        """The session what is saved belongs to: `session_id` if given, else the agent's."""
        found = self.session_id or getattr(agent, "session_id", None)
        return str(found) if found else None

    # ---------------------------------------------------------------- recall and remember --

    async def recall(self, event: BeforeInvocationEvent) -> None:
        """Before an invocation: search what memory holds for the user's message, for every
        model call of the invocation to see."""
        self._wire(event.agent)
        asked = _asked(event.messages) or _asked(event.agent.messages)
        user = self.user(event.agent, event.invocation_state)  # a run with no user stops here
        found = await self._ask(user, self._search(asked)) if asked else None
        event.invocation_state[self._key] = {
            "asked": asked if _asked(event.messages) else "",
            "found": shared.prompt(found.context(self.max_chars)) if found else "",
            "turn": uuid.uuid4().hex,
        }

    def _with_memory(self, context: InvokeModelContext) -> InvokeModelContext:
        """Before each model call: the system prompt with what `recall` found after it."""
        kept = context.invocation_state.get(self._key) or {}
        block = kept.get("found") if isinstance(kept, dict) else None
        if not block:
            return context
        given = context.system_prompt
        if isinstance(given, list):
            return context.replace(system_prompt=[*given, {"text": block}])
        return context.replace(system_prompt=f"{given}\n\n{block}" if given else block)

    async def remember(self, event: AfterInvocationEvent) -> None:
        """After an invocation that answered: save the user's message and the answer, under the
        agent's name. Tool calls and their results are not saved; an invocation interrupted,
        cancelled or failed saves nothing. Needs a key that writes."""
        result = event.result
        kept = event.invocation_state.get(self._key)
        if result is None or result.stop_reason != "end_turn" or not isinstance(kept, dict):
            return
        output = getattr(result, "structured_output", None)
        answer = output.model_dump_json() if output is not None else _text(result.message)
        turn = f"{self.session(event.agent)}|{kept['turn']}"
        said = (
            (kept["asked"], "user", None),
            (answer, "assistant", getattr(event.agent, "name", None)),
        )
        items = [_item(text, role, turn, author) for text, role, author in said if text.strip()]
        if items:
            user = self.user(event.agent, event.invocation_state)
            session = self.session(event.agent)
            await self._ask(user, lambda u: u.add(items, session=session))

    def _initialized(self, event: AgentInitializedEvent) -> None:
        self._wire(event.agent)

    def _wire(self, agent: Any) -> None:
        """Put `_with_memory` before the agent's model calls, once."""
        if agent not in self._wired:
            agent.add_middleware(InvokeModelStage.Input, self._with_memory)
            self._wired.add(agent)

    def _search(self, query: str) -> Ask:
        return lambda user: user.search(query[-shared.MAX_QUERY :], check=self.check or None)

    async def _ask(self, user: User, ask: Ask) -> Any:
        """`ask` off the event loop, riding out an outage unless strict."""
        try:
            return await asyncio.to_thread(ask, user)
        except NotFoundError:  # nothing saved for this user yet
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None

    # ------------------------------------------------------------------------ tools --

    def tools(self, write: bool = False) -> list[AgentTool]:
        """`memory_search` and `memory_open` for the model to call, and `memory_add` with
        `write`. The user comes from these hooks, the invocation or the agent, never from the
        model."""
        if write not in self._tools:
            self._tools[write] = self._made_tools(write)
        return self._tools[write]

    def _tool(self, context: ToolContext, ask: Ask, show: Show) -> str:
        user = self.user(context.agent, context.invocation_state)
        try:
            return show(ask(user))
        except AlexeinError as error:
            return shared.told(error, self.strict)

    def _made_tools(self, write: bool) -> list[AgentTool]:
        # `tool_context` is filled in by Strands and never shown to the model.
        def found(answer: SearchResult) -> str:
            return shared.found_text(answer, self.max_chars)

        def saved(answer: Any) -> str:
            return shared.UNAVAILABLE if answer.failed else shared.SAVED

        def memory_search(query: str, tool_context: ToolContext) -> str:
            return self._tool(tool_context, self._search(query), found)

        def memory_open(ref: str, tool_context: ToolContext) -> str:
            return self._tool(tool_context, lambda user: user.open(ref), shared.opened_text)

        def memory_add(text: str, tool_context: ToolContext) -> str:
            session = self.session(tool_context.agent)
            note: Ask = lambda user: user.add(text, kind="note", session=session)  # noqa: E731
            return self._tool(tool_context, note, saved)

        # Strands reads a tool's description, and its argument's, from the docstring.
        def made(func: Callable[..., str], said: str, arg: str, about: str) -> AgentTool:
            func.__doc__ = f"{said}\n\nArgs:\n    {arg}: {about}\n"
            return tool(context=True)(func)

        tools = [
            made(
                memory_search,
                shared.SEARCH_DESCRIPTION,
                "query",
                "What to look up, in plain language.",
            ),
            made(memory_open, shared.OPEN_DESCRIPTION, "ref", "A ref memory_search gave."),
        ]
        if write:
            tools.append(made(memory_add, shared.ADD_DESCRIPTION, "text", "One plain sentence."))
        return tools


def _state(agent: Any) -> Any:
    """The agent's state, or an empty one."""
    state = getattr(agent, "state", None)
    return state if state is not None and hasattr(state, "get") else {}


# One provider for every agent - it holds no user of its own - reading the user from each
# agent's or invocation's state.
memory_hooks = AlexeinHooks()


def memory_tools(write: bool = False) -> list[AgentTool]:
    """The default hooks' tools: `memory_search`, `memory_open`, and `memory_add` with
    `write`."""
    return memory_hooks.tools(write=write)
