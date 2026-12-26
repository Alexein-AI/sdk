"""Long-term memory for a LangChain agent: `pip install "alexein[langchain]"`.

`AlexeinMiddleware` is LangChain's own agent middleware, kept in Alexein: give it to
`create_agent`, and the agent recalls what memory holds before the model, saves the turn after
the run, and has the memory tools.

```python
from langchain.agents import create_agent
from alexein.langchain import AlexeinMiddleware, MemoryContext

agent = create_agent(
    model, tools=[...], middleware=[AlexeinMiddleware()], context_schema=MemoryContext
)
agent.invoke(
    {"messages": [{"role": "user", "content": "Where do I live?"}]},
    config={"configurable": {"thread_id": "conv-7"}},
    context={"user_id": "dana"},
)
```

Once a run, before the agent starts, memory is searched with the user's latest message; what it
finds is added to the system prompt of every model call in that run, quoted, and never to the
messages, so it is not saved in your history or checkpoints. After the run, the user's message
and the agent's final answer are saved. The model also gets `memory_search` and `memory_open`
(and `memory_add` with `write=True`) to call when it decides to.

Whose memory is read is decided by your code, never by the model: the user id comes from the
run's `context` (`{"user_id": ...}`, or any object with a `user_id`); a tool also takes
`config["configurable"]["user_id"]`. The thread id is the session what is saved belongs to.

Middleware that sets the system prompt itself (`@dynamic_prompt`) goes before this one in the
list, so memory is added to its prompt rather than replaced by it. The agent runs under `invoke`
and `ainvoke` alike, with a `Memory`; an `AsyncMemory` needs `ainvoke`. Needs `langchain` 1.2.11
or later, with `langgraph` 1.2 or later.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, NotRequired

from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
)
from langchain.agents.middleware.types import ModelCallResult, PrivateStateAttr
from langchain_core.messages import SystemMessage
from langgraph.runtime import Runtime

from alexein import _integration as shared
from alexein._client import AsyncMemory, Memory
from alexein.langgraph import AlexeinMemory, MemoryContext

__all__ = ["AlexeinMiddleware", "MemoryAgentState", "MemoryContext"]

# Where a run keeps what recall found, for each model call in it. Private to the middleware: it
# is not part of the agent's input or output.
_KEY = "alexein_memory"


class MemoryAgentState(AgentState[Any]):
    """The agent's state with room for what recall found, for each model call of a run."""

    alexein_memory: NotRequired[Annotated[str, PrivateStateAttr]]


class _AgentMemory(AlexeinMemory):
    """`alexein.langgraph`'s memory, as an agent's middleware runs it."""

    _integration = "langchain"
    _async_hint = (
        "this AlexeinMiddleware holds an AsyncMemory: run the agent with ainvoke or astream, "
        "or give it a Memory"
    )


def _with(request: ModelRequest[Any], block: str) -> ModelRequest[Any]:
    """`request` with `block` after its system prompt (one more part, if it is in parts), or as
    its system prompt."""
    given = request.system_message
    if given is None or not given.text:
        return request.override(system_message=SystemMessage(block))
    content: Any = given.content
    if isinstance(content, str):
        content = f"{content}\n\n{block}"
    else:
        content = [*content, {"type": "text", "text": f"\n\n{block}"}]
    return request.override(system_message=given.model_copy(update={"content": content}))


class AlexeinMiddleware(AgentMiddleware[MemoryAgentState, Any]):
    """Memory for `create_agent`: recall before the model, the turn saved after the run, and the
    memory tools.

    `client` is a `Memory`, or an `AsyncMemory` for an agent run with `ainvoke`; without one, a
    `Memory` is made on first use, failing open, with a 10 s timeout. `tools=False` leaves the
    model without memory tools; `write=True` adds `memory_add` to them. `check=True` checks each
    memory against the question, at one paid model call. `max_chars` bounds what goes into the
    system prompt. `strict` raises when memory is down, where by default a turn goes on without
    it. A wrong key raises either way. `timeout` is the seconds each attempt of the client made
    on first use may take."""

    state_schema = MemoryAgentState

    def __init__(
        self,
        client: Memory | AsyncMemory | None = None,
        *,
        tools: bool = True,
        write: bool = False,
        check: bool = False,
        fast: bool | None = None,  # the old name for `check`, the other way round: still taken
        max_chars: int = 4000,
        strict: bool = False,
        timeout: float = shared.TIMEOUT,
    ) -> None:
        super().__init__()
        self.memory = _AgentMemory(
            client,
            check=check,
            fast=fast,
            max_chars=max_chars,
            strict=strict,
            timeout=timeout,
        )
        self.tools = self.memory.tools(write=write) if tools else []

    def before_agent(self, state: MemoryAgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        """What memory holds for the user's latest message, kept for this run's model calls."""
        return {_KEY: self.memory.recall(state, runtime=runtime)["memory"]}  # type: ignore[arg-type]

    async def abefore_agent(
        self, state: MemoryAgentState, runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        return {_KEY: (await self.memory.arecall(state, runtime=runtime))["memory"]}  # type: ignore[arg-type]

    def wrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], ModelResponse[Any]],
    ) -> ModelCallResult[Any]:
        """The model call, with what recall found quoted after the system prompt."""
        return handler(self._recalled(request))

    async def awrap_model_call(
        self,
        request: ModelRequest[Any],
        handler: Callable[[ModelRequest[Any]], Awaitable[ModelResponse[Any]]],
    ) -> ModelCallResult[Any]:
        return await handler(self._recalled(request))

    def after_agent(self, state: MemoryAgentState, runtime: Runtime[Any]) -> dict[str, Any] | None:
        """Save the turn: the user's latest message and the agent's final answer, under each
        message's id, so a turn run again edits rather than duplicates. Tool calls and tool
        results are not saved. Needs a key that writes."""
        self.memory.remember(state, runtime=runtime)  # type: ignore[arg-type]
        return None

    async def aafter_agent(
        self, state: MemoryAgentState, runtime: Runtime[Any]
    ) -> dict[str, Any] | None:
        await self.memory.aremember(state, runtime=runtime)  # type: ignore[arg-type]
        return None

    def _recalled(self, request: ModelRequest[Any]) -> ModelRequest[Any]:
        found: Any = request.state.get(_KEY)
        block = shared.quoted(found) if isinstance(found, str) else ""
        return _with(request, block) if block else request
