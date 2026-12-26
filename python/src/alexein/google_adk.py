# pyright: reportMissingImports=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUntypedBaseClass=false
# Google ADK is tested in an environment of its own (pyproject.toml): where it is not installed,
# its types are unknown, and these checks would fail on that alone.
"""Long-term memory for Google's Agent Development Kit: `pip install "alexein[google-adk]"`.

`AlexeinMemoryService` is ADK's own memory service, kept in Alexein: give it to your `Runner`,
and ADK's `load_memory` and `preload_memory` tools, and `search_memory` and
`add_session_to_memory` on a callback's context, read and write the app user's memory.

```python
from alexein.google_adk import AlexeinMemoryService

memory = AlexeinMemoryService()
agent = LlmAgent(
    name="assistant",
    model=...,
    before_model_callback=memory.recall,   # what memory holds for the user's message
    after_agent_callback=memory.remember,  # save the turn
    tools=memory.tools(),                  # or ADK's own load_memory
)
runner = Runner(agent=agent, app_name="app", session_service=sessions, memory_service=memory)
runner.run_async(user_id="dana", session_id="conv-7", new_message=...)
```

`recall` searches once a turn, with the user's message, and adds what it finds to the
instructions of every model call in that turn, so it never lands in the session. ADK's
`preload_memory` tool works too, and searches before every model call instead. With several
agents, give each that answers the two callbacks.

Whose memory is read is decided by your code, never by the model: it is the `user_id` your code
runs the session with. The session's id is the session what is saved belongs to. ADK's
`app_name` is not used: memory belongs to the key's project and the app user.

Needs `google-adk` 1.26 or newer. `recall`, `remember` and `memory_tools` at module level use
one `AlexeinMemoryService()`, which reads ALEXEIN_API_KEY on first use.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime

from google.adk.agents.callback_context import CallbackContext
from google.adk.events.event import Event
from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.models.llm_request import LlmRequest
from google.adk.sessions.session import Session
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from alexein import _integration as shared
from alexein._async_user import AsyncUser
from alexein._client import AsyncMemory
from alexein._errors import AlexeinError, NotFoundError
from alexein._memories import AnyMemory, Excerpt, Fact, SearchResult
from alexein._types import Item

__all__ = ["AlexeinMemoryService", "memory_tools", "recall", "remember"]

# How many turns' recalls, and sessions' saved events, are kept.
_KEPT = 1000
# What the API takes as an item's `at`.
_DATED = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _text(content: types.Content | None) -> str:
    """What a message says: its text parts, without the model's thoughts."""
    if content is None or not content.parts:
        return ""
    return "\n".join(p.text for p in content.parts if p.text and not p.thought)


def _said(event: Event) -> tuple[str, str | None] | None:
    """(role, author) for a message worth saving - what the user said, or an agent's reply that
    calls no tool - else None. Tool calls, their results and streamed chunks are not saved."""
    if event.partial or not _text(event.content).strip():
        return None
    if event.author == "user":
        return "user", None
    if event.get_function_calls() or event.get_function_responses():
        return None
    return "assistant", event.author


def _at(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, UTC).isoformat(timespec="seconds")


def _entry(memory: AnyMemory) -> MemoryEntry:
    date = memory.date if isinstance(memory, (Fact, Excerpt)) else None
    return MemoryEntry(
        id=memory.ref,
        content=types.Content(role="user", parts=[types.Part(text=memory.text)]),
        timestamp=date,
        custom_metadata={"type": memory.type},
    )


def _entries(found: SearchResult, max_chars: int) -> list[MemoryEntry]:
    """What a search found, as ADK's memory entries: its notes for the model first, then each
    memory that fits in `max_chars`, best first, its ref as the entry's id."""
    kept = found.fitting(max_chars)
    if not kept:
        return []
    entries = [_entry(m) for m in kept]
    if found.notes:
        note = types.Content(role="user", parts=[types.Part(text="\n".join(found.notes))])
        entries.insert(0, MemoryEntry(content=note, custom_metadata={"type": "note"}))
    return entries


class AlexeinMemoryService(BaseMemoryService):
    """ADK's memory service, kept in Alexein: `memory_service=` on a `Runner`. Also `recall` as
    an agent's `before_model_callback`, `remember` as its `after_agent_callback`, and `tools()`
    for a model to call.

    `client` is an `AsyncMemory`; without one, one is made on first use, failing open, with a
    10 s timeout. `check=True` checks each memory against the question, at one paid model call.
    `max_chars` bounds what a search gives back. `strict` raises when memory is down, where by
    default a turn goes on without it. A wrong key raises either way. `timeout` is the seconds
    each attempt of the client made on first use may take."""

    def __init__(
        self,
        client: AsyncMemory | None = None,
        *,
        check: bool = False,
        fast: bool | None = None,  # the old name for `check`, the other way round: still taken
        max_chars: int = 4000,
        strict: bool = False,
        timeout: float = shared.TIMEOUT,
    ) -> None:
        self.check = shared.checking(check, fast)
        self.max_chars = max_chars
        self.strict = strict
        self.timeout = timeout
        self._client = client
        # What `recall` found for each turn, for the model calls after its first (a tool loop,
        # another agent). Per turn, so two turns in flight for one user keep their own.
        self._recalled: dict[tuple[str, str], str] = {}
        # The events of each session already saved, so a session added again sends only what
        # is new. Sent again from another process, an event edits what was saved, never copies.
        self._saved: dict[tuple[str, str], set[str]] = {}
        self._tools: dict[bool, list[FunctionTool]] = {}

    def user(self, user_id: str) -> AsyncUser:
        """The app user a session is for: its `user_id`, set by your code."""
        if not user_id:
            raise shared.missing_user('run the session with user_id="..."')
        if self._client is None:
            self._client = shared.made_async("google-adk", self.strict, self.timeout)
        return self._client.user(user_id)

    async def _search(self, user: AsyncUser, query: str) -> SearchResult | None:
        try:
            found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
        except NotFoundError:  # nothing saved for this user yet
            return None
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return None
        return None if found.failed else found

    async def _add(self, user: AsyncUser, items: list[Item], session: str | None) -> bool:
        """Save `items`; False when memory was down and they were not."""
        try:
            saved = await user.add(items, session=session)
        except AlexeinError as error:
            shared.ride_out(error, self.strict)
            return False
        return not saved.failed

    # ------------------------------------------------------------------- the memory service --

    async def search_memory(
        self, *, app_name: str, user_id: str, query: str
    ) -> SearchMemoryResponse:
        """What memory holds for `query`, for ADK's `load_memory` and `preload_memory` and a
        callback's `search_memory`: known lines, facts and excerpts, each a `MemoryEntry` with
        its ref as `id` and its date as `timestamp`. Empty when memory is down."""
        if not query.strip():
            return SearchMemoryResponse()
        found = await self._search(self.user(user_id), query)
        return SearchMemoryResponse(memories=_entries(found, self.max_chars) if found else [])

    async def add_session_to_memory(self, session: Session) -> None:
        """Save what was said in a session: each user message and each agent's reply, under the
        agent's name. Tool calls and their results are not saved. Adding a session again sends
        only what is new. Needs a key that writes."""
        await self._save(session.user_id, session.id, session.events)

    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Save some of a session's events - the latest turn, say - as `add_session_to_memory`
        saves a session. `custom_metadata` is not used."""
        await self._save(user_id, session_id, events)

    async def _save(self, user_id: str, session_id: str | None, events: Iterable[Event]) -> None:
        user = self.user(user_id)
        key = (user.id, session_id or "")
        saved = self._saved.get(key, set())
        new = [(e, said) for e in events if e.id not in saved and (said := _said(e))]
        if not new:
            return
        items: list[Item] = []
        for event, (role, author) in new:
            item = Item(
                id=hashlib.sha256(f"{session_id}|{event.id}".encode()).hexdigest()[:24],
                role=role,
                text=_text(event.content),
                at=_at(event.timestamp),
            )
            if author:
                item["author"] = author
            items.append(item)
        if not await self._add(user, items, session_id):
            return  # sent again on the next save
        self._saved.pop(key, None)  # to the end, so the oldest are dropped first
        self._saved[key] = saved | {e.id for e, _ in new}
        while len(self._saved) > _KEPT:
            self._saved.pop(next(iter(self._saved)))

    async def add_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memories: Sequence[MemoryEntry],
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Save memories as notes: what a callback's `add_memory` hands over. An entry's `id`
        makes saving it again an edit, its `author` says whose words they are, and an ISO date
        in `timestamp` when it was said. `custom_metadata` is not used."""
        items: list[Item] = []
        for memory in memories:
            text = _text(memory.content)
            if not text.strip():
                continue
            item = Item(text=text, kind="note")
            if memory.id:
                item["id"] = memory.id
            if memory.author:
                item["author"] = memory.author
            if memory.timestamp and _DATED.match(memory.timestamp):
                item["at"] = memory.timestamp[:40]
            items.append(item)
        if items:
            await self._add(self.user(user_id), items, None)

    async def delete_memory(
        self, *, app_name: str, user_id: str, memory_id: str | None = None
    ) -> None:
        """Erase one memory by the ref `search_memory` gave as its `id`, with everything learned
        from it, for good. Needs a key that writes."""
        if memory_id:
            await self.user(user_id).forget(refs=[memory_id])

    # -------------------------------------------------------------------------- callbacks --

    async def recall(self, callback_context: CallbackContext, llm_request: LlmRequest) -> None:
        """`before_model_callback=memory.recall`: before the model, what memory holds for the
        user's message, added to the instructions. Searches once a turn; every model call in
        it, in a tool loop or in another agent given `recall` too, gets the same. Already have
        a `before_model_callback`? Give a list: `[memory.recall, yours]`."""
        user = self.user(callback_context.user_id)
        turn = (callback_context.invocation_id, user.id)
        if turn not in self._recalled:
            asked = _text(callback_context.user_content).strip()
            if not asked:  # a turn resumed without a new message: the user's last one
                said = [e for e in callback_context.session.events if e.author == "user"]
                asked = _text(said[-1].content).strip() if said else ""
            found = await self._search(user, asked) if asked else None
            self._recalled[turn] = shared.prompt(found.context(self.max_chars) if found else "")
            while len(self._recalled) > _KEPT:
                self._recalled.pop(next(iter(self._recalled)))
        if block := self._recalled[turn]:
            llm_request.append_instructions([block])

    async def remember(self, callback_context: CallbackContext) -> None:
        """`after_agent_callback=memory.remember`: once the agent has answered, save what is new
        in the session - the user's message and the agent's reply. With several agents, give it
        to each that answers: an agent that transfers the turn to another is not called back,
        and what was saved is never saved twice. Needs a key that writes."""
        await self.add_session_to_memory(callback_context.session)

    # ------------------------------------------------------------------------------ tools --

    def tools(self, write: bool = False) -> list[FunctionTool]:
        """`memory_search` and `memory_open` for a model to call, and `memory_add` with `write`.
        The user is the session's, never the model's to choose."""
        if write not in self._tools:
            self._tools[write] = self._made_tools(write)
        return self._tools[write]

    def _made_tools(self, write: bool) -> list[FunctionTool]:
        # ADK fills in `tool_context` and never shows it to the model.
        async def memory_search(query: str, tool_context: ToolContext) -> str:
            user = self.user(tool_context.user_id)
            try:
                found = await user.search(query[-shared.MAX_QUERY :], check=self.check or None)
            except NotFoundError:
                return shared.NOTHING_FOUND
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.found_text(found, self.max_chars)

        async def memory_open(ref: str, tool_context: ToolContext) -> str:
            try:
                return shared.opened_text(await self.user(tool_context.user_id).open(ref))
            except AlexeinError as error:
                return shared.told(error, self.strict)

        async def memory_add(text: str, tool_context: ToolContext) -> str:
            user = self.user(tool_context.user_id)
            try:
                saved = await user.add(text, kind="note", session=tool_context.session.id)
            except AlexeinError as error:
                return shared.told(error, self.strict)
            return shared.UNAVAILABLE if saved.failed else shared.SAVED

        memory_search.__doc__ = _described(
            shared.SEARCH_DESCRIPTION, "query: What to look up, in plain language."
        )
        memory_open.__doc__ = _described(shared.OPEN_DESCRIPTION, "ref: A ref memory_search gave.")
        memory_add.__doc__ = _described(shared.ADD_DESCRIPTION, "text: One plain sentence.")
        tools = [FunctionTool(memory_search), FunctionTool(memory_open)]
        return [*tools, FunctionTool(memory_add)] if write else tools


def _described(description: str, argument: str) -> str:
    return f"{description}\n\nArgs:\n    {argument}"


_default = AlexeinMemoryService()
recall = _default.recall
remember = _default.remember


def memory_tools(write: bool = False) -> list[FunctionTool]:
    """The default memory's tools: `memory_search`, `memory_open`, and `memory_add` with
    `write`."""
    return _default.tools(write=write)
