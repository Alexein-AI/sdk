# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# Agno is installed only with its group (pyproject.toml): where it is not, its types are unknown,
# and these checks would fail on that alone.
"""Long-term memory for Agno agents: `pip install "alexein[agno]"` (Agno 3).

```python
from alexein.agno import AlexeinMemory

memory = AlexeinMemory()
agent = Agent(
    model=...,
    instructions=memory.instructions("You are a helpful assistant."),
    tools=[memory.tools()],
    pre_hooks=[memory.recall],
    post_hooks=[memory.remember],
)
agent.run("Where do I live?", user_id="dana", session_id="conv-7")
```

`recall` searches once a run, with the user's message, and `instructions` adds what it found to
that run's system message, so it is never part of the conversation history. `remember` saves the
user's message and the answer under the agent's name, in the run's session. `tools()` is a
toolkit: `memory_search` and `memory_open`, and `memory_add` with `write=True`. For `arun`, use
`arecall` and `aremember`; the toolkit runs under both.

Whose memory is read is decided by your code, never by the model: the run's `user_id`
(`agent.run(..., user_id=...)`, or `Agent(user_id=...)`), or `AlexeinMemory(user_id=...)`, which
comes first. `recall`, `arecall`, `remember`, `aremember`, `memory_instructions` and
`memory_tools` at module level use one `AlexeinMemory()`, which reads ALEXEIN_API_KEY on first
use.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import threading
from collections.abc import Callable
from typing import Any

from agno.agent import Agent
from agno.run import RunContext
from agno.run.agent import RunInput, RunOutput
from agno.tools import Toolkit
from agno.utils.agent import aexecute_instructions, execute_instructions
from agno.utils.message import render_instructions
from pydantic import BaseModel

from alexein import _integration as shared
from alexein._async_user import AsyncUser
from alexein._calls import checked_user
from alexein._client import AsyncMemory, Memory
from alexein._errors import AlexeinError, NotFoundError
from alexein._memories import SearchResult
from alexein._types import Item
from alexein._user import User

__all__ = [
    "AlexeinMemory",
    "AlexeinTools",
    "arecall",
    "aremember",
    "memory_instructions",
    "memory_tools",
    "recall",
    "remember",
]

log = shared.log

# How many runs' recalls are kept for the system messages built after `recall`.
_KEPT = 1000

# What a hook or a tool asks of a user's memory (`User` or `AsyncUser`), and makes of the answer.
Ask = Callable[[Any], Any]
Show = Callable[[Any], str]
Instructions = str | list[str] | Callable[..., Any] | None


def _text(content: Any) -> str:
    """What a message says, whether its content is a string or a list of parts."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts = [shared.field_of(p, "text") if not isinstance(p, str) else p for p in content]
    return "\n".join(p for p in parts if isinstance(p, str))


def _said(given: Any) -> str:
    """The user's message in what a run was given: text as it is, the last user message of a
    list of messages, structured input as JSON."""
    if isinstance(given, BaseModel) and not hasattr(given, "role"):
        return given.model_dump_json(exclude_none=True)
    if isinstance(given, list):
        for message in reversed(given):
            if not isinstance(message, str) and shared.field_of(message, "role") == "user":
                return _text(shared.field_of(message, "content"))
        return _text(given)
    if isinstance(given, str):
        return given
    return _text(shared.field_of(given, "content"))


def _answer(content: Any) -> str:
    """The answer as text: a string as it is, structured output as JSON."""
    if content is None or isinstance(content, str):
        return content or ""
    if isinstance(content, BaseModel):
        return content.model_dump_json()
    return json.dumps(content, default=str)


def _item(text: str, role: str, turn: str, author: str | None) -> Item:
    """Kept under an id made from the run, so saving a run again edits what was saved."""
    said = f"{turn}|{role}|{text}"
    item = Item(id=hashlib.sha256(said.encode()).hexdigest()[:24], role=role, text=text)
    if author:
        item["author"] = author
    return item


# A word joiner: invisible, and it keeps a `{name}` in what memory found from being a placeholder.
_JOIN = "\u2060"


def _inert(block: str, agent: Any) -> str:
    """What memory found, safe from Agno's templating. Agno fills `{name}` and `$name` in the system
    message from the run's session state, dependencies and metadata; a remembered text is said by
    people, and must never pull those in. `$$` is how Agno's template writes a `$`."""
    if not block or not getattr(agent, "resolve_in_context", True):
        return block
    return block.replace("$", "$$").replace("{", "{" + _JOIN)


def _with(yours: Any, block: str) -> str | list[str]:
    """Your instructions, as Agno would show them, with what memory found after them."""
    if not block:
        return yours if isinstance(yours, (str, list)) else []
    if isinstance(yours, list) and yours:
        yours = render_instructions([str(line) for line in yours])
    return f"{yours}\n\n{block}" if isinstance(yours, str) and yours else block


class AlexeinMemory:
    """Memory for Agno agents: `recall` as a pre-hook, `remember` as a post-hook,
    `instructions(...)` for the agent's instructions, and `tools()` for the model to call.

    `client` is a `Memory`, or an `AsyncMemory` for `arun`; without one, each is made on first
    use, failing open, with a 10 s timeout. `user_id` fixes whose memory this is; without it,
    each run's `user_id` decides. `check=True` checks each memory against the question, at one
    paid model call. `max_chars` bounds what goes into the instructions. `strict` ends a run
    when memory is down, where by default it goes on without it. A wrong key ends it either way.
    `timeout` is the seconds each attempt of the client made on first use may take."""

    def __init__(
        self,
        client: Memory | AsyncMemory | None = None,
        *,
        user_id: str | None = None,
        check: bool = False,
        fast: bool | None = None,  # the old name for `check`, the other way round: still taken
        max_chars: int = 4000,
        strict: bool = False,
        timeout: float = shared.TIMEOUT,
    ) -> None:
        self.user_id = checked_user(user_id) if user_id is not None else None
        self.check = shared.checking(check, fast)
        self.max_chars = max_chars
        self.strict = strict
        self.timeout = timeout
        self._sync = client if isinstance(client, Memory) else None
        self._async = client if isinstance(client, AsyncMemory) else None
        # What `recall` found for each run, by run id, until its system message is built: a
        # block for the instructions, or what went wrong, raised there to end the run.
        self._recalled: dict[str, str | Exception] = {}
        self._lock = threading.Lock()
        self._warned = False

    def _whose(self, run_context: RunContext | None) -> str:
        found = self.user_id or getattr(run_context, "user_id", None)
        if not found:
            raise shared.missing_user(
                'run the agent with agent.run(..., user_id="..."), give it Agent(user_id="..."), '
                'or make the memory with AlexeinMemory(user_id="...")'
            )
        return str(found)

    def user(self, run_context: RunContext | None) -> User:
        """The app user a run is for: `user_id` if given, else the run's; never the model's."""
        user_id = self._whose(run_context)  # first: a run with no user says so
        if self._sync is None:
            if self._async is not None:
                raise TypeError(
                    "this AlexeinMemory holds an AsyncMemory: use arecall and aremember and run "
                    "the agent with arun, or give it a Memory"
                )
            self._sync = shared.made("agno", self.strict, self.timeout)
        return self._sync.user(user_id)

    def auser(self, run_context: RunContext | None) -> AsyncUser:
        """`user`, for an `AsyncMemory`."""
        user_id = self._whose(run_context)
        if self._async is None:
            self._async = shared.made_async("agno", self.strict, self.timeout)
        return self._async.user(user_id)

    # ---------------------------------------------------------------- recall and remember --

    def recall(self, run_input: RunInput, run_context: RunContext, agent: Agent) -> None:
        """Pre-hook (`pre_hooks=[memory.recall]`): what memory holds for the user's message,
        for `instructions` to add to this run's system message."""
        try:
            asked = _said(run_input.input_content).strip()
            found = self._ask(run_context, self._search(asked)) if asked else None
            self._keep(run_context, self._context(found))
        except Exception as error:
            self._keep(run_context, error)
            if not self._wired(agent):
                raise
        self._check_wired(agent)

    async def arecall(self, run_input: RunInput, run_context: RunContext, agent: Agent) -> None:
        """`recall`, as an async pre-hook for `arun`."""
        if self._sync is not None:
            return await asyncio.to_thread(self.recall, run_input, run_context, agent)
        try:
            asked = _said(run_input.input_content).strip()
            found = await self._aask(run_context, self._search(asked)) if asked else None
            self._keep(run_context, self._context(found))
        except Exception as error:
            self._keep(run_context, error)
            if not self._wired(agent):
                raise
        self._check_wired(agent)

    def remember(self, run_output: RunOutput, run_context: RunContext, agent: Agent) -> None:
        """Post-hook (`post_hooks=[memory.remember]`): save the run's turn - the user's message
        and the answer - under the agent's name, in the run's session. Saving the same run
        again edits what was saved rather than adding a copy. Tool calls and their results are
        not saved. Agno logs what a post-hook raises and keeps the answer. Needs a key that
        writes."""
        if items := self._turn(run_output, agent):
            session = run_output.session_id
            self._ask(run_context, lambda user: user.add(items, session=session))

    async def aremember(self, run_output: RunOutput, run_context: RunContext, agent: Agent) -> None:
        """`remember`, as an async post-hook for `arun`."""
        if self._sync is not None:
            return await asyncio.to_thread(self.remember, run_output, run_context, agent)
        if items := self._turn(run_output, agent):
            session = run_output.session_id
            await self._aask(run_context, lambda user: user.add(items, session=session))

    def instructions(self, yours: Instructions = None) -> Callable[..., Any]:
        """The agent's instructions - `yours`, a string, a list or a function of your own, as
        Agno takes them - with what `recall` found for the run after them:
        `Agent(instructions=memory.instructions("..."))`. What `recall` could not do ends the
        run here, with its error."""
        memory = self

        def found(run_context: RunContext | None) -> str:
            run = getattr(run_context, "run_id", None)
            with memory._lock:
                kept = memory._recalled.get(run) if run else None
            if isinstance(kept, Exception):
                raise kept
            return kept or ""

        if callable(yours) and inspect.iscoroutinefunction(yours):

            async def awith_memory(
                agent: Any, session_state: Any, run_context: RunContext | None
            ) -> str | list[str]:
                given = await aexecute_instructions(
                    yours, agent=agent, session_state=session_state, run_context=run_context
                )
                return _with(given, _inert(found(run_context), agent))

            setattr(awith_memory, "_alexein_memory", memory)  # noqa: B010
            return awith_memory

        def with_memory(
            agent: Any, session_state: Any, run_context: RunContext | None
        ) -> str | list[str]:
            given = yours
            if callable(yours):
                given = execute_instructions(
                    yours, agent=agent, session_state=session_state, run_context=run_context
                )
            return _with(given, _inert(found(run_context), agent))

        setattr(with_memory, "_alexein_memory", memory)  # noqa: B010
        return with_memory

    def tools(self, write: bool = False) -> AlexeinTools:
        """A toolkit: `memory_search` and `memory_open` for the model to call, and `memory_add`
        with `write`. The user comes from the run, never from the model."""
        return AlexeinTools(self, write=write)

    # ------------------------------------------------------------------------ inside --

    def _search(self, query: str) -> Ask:
        return lambda user: user.search(query[-shared.MAX_QUERY :], check=self.check or None)

    def _context(self, found: SearchResult | None) -> str:
        return shared.prompt(found.context(self.max_chars)) if found is not None else ""

    def _ask(self, run_context: RunContext | None, ask: Ask) -> Any:
        user = self.user(run_context)
        try:
            return ask(user)
        except NotFoundError:  # nothing saved for this user yet
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None

    async def _aask(self, run_context: RunContext | None, ask: Ask) -> Any:
        user = self.auser(run_context)
        try:
            return await ask(user)
        except NotFoundError:
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None

    def _keep(self, run_context: RunContext, found: str | Exception) -> None:
        with self._lock:
            self._recalled.pop(run_context.run_id, None)  # to the end: the oldest go first
            self._recalled[run_context.run_id] = found
            while len(self._recalled) > _KEPT:
                self._recalled.pop(next(iter(self._recalled)))

    def _wired(self, agent: Any) -> bool:
        """Whether the agent's system message carries what `recall` found."""
        if getattr(agent, "system_message", None) is not None:
            return False
        return getattr(getattr(agent, "instructions", None), "_alexein_memory", None) is self

    def _check_wired(self, agent: Any) -> None:
        if self._warned or self._wired(agent):
            return
        self._warned = True
        log.warning(
            "Alexein recall runs, but the agent's instructions do not carry what it finds: "
            'give the agent instructions=memory.instructions("...")'
        )

    def _turn(self, run_output: RunOutput, agent: Any) -> list[Item]:
        """The user's message and the answer, as items."""
        given = run_output.input.input_content if run_output.input else None
        turn = f"{run_output.session_id}|{run_output.run_id}"
        said = (
            (_said(given), "user", None),
            (_answer(run_output.content), "assistant", getattr(agent, "name", None)),
        )
        return [_item(text, role, turn, author) for text, role, author in said if text.strip()]


class AlexeinTools(Toolkit):
    """Memory as an Agno toolkit: `memory_search` and `memory_open`, and `memory_add` with
    `write`: `Agent(tools=[AlexeinTools()])`, or `memory.tools()`. The user comes from the run's
    `user_id`, or the memory's own, never from the model. Each tool runs under `run` and `arun`.
    Other keyword arguments go to Agno's `Toolkit`, such as
    `requires_confirmation_tools=["memory_add"]`."""

    def __init__(
        self, memory: AlexeinMemory | None = None, *, write: bool = False, **toolkit: Any
    ) -> None:
        self.memory = memory if memory is not None else _default
        sync, asynchronous = self._made(write)
        toolkit.setdefault("name", "alexein_memory")
        super().__init__(tools=sync, async_tools=asynchronous, **toolkit)

    def _tool(self, run_context: RunContext, ask: Ask, show: Show) -> str:
        user = self.memory.user(run_context)
        try:
            return show(ask(user))
        except AlexeinError as error:
            return shared.told(error, self.memory.strict)

    async def _atool(self, run_context: RunContext, ask: Ask, show: Show) -> str:
        if self.memory._sync is not None:  # pyright: ignore[reportPrivateUsage]
            return await asyncio.to_thread(self._tool, run_context, ask, show)
        user = self.memory.auser(run_context)
        try:
            return show(await ask(user))
        except AlexeinError as error:
            return shared.told(error, self.memory.strict)

    def _made(
        self, write: bool
    ) -> tuple[list[Callable[..., Any]], list[tuple[Callable[..., Any], str]]]:
        # `run_context` is filled in by Agno and never shown to the model.
        memory = self.memory

        def found(answer: SearchResult) -> str:
            return shared.found_text(answer, memory.max_chars)

        def saved(answer: Any) -> str:
            return shared.UNAVAILABLE if answer.failed else shared.SAVED

        def note(text: str, run_context: RunContext) -> Ask:
            session = run_context.session_id
            return lambda user: user.add(text, kind="note", session=session)

        def memory_search(query: str, run_context: RunContext) -> str:
            return self._tool(run_context, memory._search(query), found)  # pyright: ignore[reportPrivateUsage]

        async def amemory_search(query: str, run_context: RunContext) -> str:
            return await self._atool(run_context, memory._search(query), found)  # pyright: ignore[reportPrivateUsage]

        def memory_open(ref: str, run_context: RunContext) -> str:
            return self._tool(run_context, lambda user: user.open(ref), shared.opened_text)

        async def amemory_open(ref: str, run_context: RunContext) -> str:
            return await self._atool(run_context, lambda user: user.open(ref), shared.opened_text)

        def memory_add(text: str, run_context: RunContext) -> str:
            return self._tool(run_context, note(text, run_context), saved)

        async def amemory_add(text: str, run_context: RunContext) -> str:
            return await self._atool(run_context, note(text, run_context), saved)

        # Agno reads a tool's description, and its argument's, from the docstring.
        def describe(
            tools: tuple[Callable[..., Any], ...], said: str, arg: str, about: str
        ) -> None:
            for tool in tools:
                tool.__doc__ = f"{said}\n\nArgs:\n    {arg}: {about}\n"

        searches = (memory_search, amemory_search)
        opens = (memory_open, amemory_open)
        adds = (memory_add, amemory_add)
        describe(
            searches, shared.SEARCH_DESCRIPTION, "query", "What to look up, in plain language."
        )
        describe(opens, shared.OPEN_DESCRIPTION, "ref", "A ref memory_search gave.")
        describe(adds, shared.ADD_DESCRIPTION, "text", "One plain sentence.")
        made = [searches, opens, adds] if write else [searches, opens]
        return [m[0] for m in made], [(m[1], m[0].__name__) for m in made]


_default = AlexeinMemory()
recall = _default.recall
arecall = _default.arecall
remember = _default.remember
aremember = _default.aremember
memory_instructions = _default.instructions


def memory_tools(write: bool = False) -> AlexeinTools:
    """The default memory's toolkit: `memory_search`, `memory_open`, and `memory_add` with
    `write`."""
    return _default.tools(write=write)
