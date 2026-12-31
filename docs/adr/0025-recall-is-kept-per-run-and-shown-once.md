# 25. One lookup serves a whole turn, and a memory is shown once in a session

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

One turn can call the model several times: for tools, for a handoff or for a resumed run. The later calls no longer
end with the person's message. Two turns for the same person can also run at the same time, and an application may
wrap its client again for each request.

## Decision

What a lookup found is kept for the run, not for the user, and the later calls of that run use it again. It is kept in
private state that is not part of the agent's input, output or history. A run that is resumed in another process looks
again. The wrapped clients keep a list of what each session was already shown, outside the wrapper, so a memory is
shown once however many times the client is wrapped.

## Where it applies

### `python/src/alexein/agno.py`

- `self._recalled: dict[str, str | Exception] = {}`: What `recall` found for each run, by run id, until its system message is built: a block for the instructions, or what went wrong, raised there to end the run.

### `python/src/alexein/google_adk.py`

- `self._recalled: dict[tuple[str, str], str] = {}`: What `recall` found for each turn, for the model calls after its first (a tool loop, another agent). Per turn, so two turns in flight for one user keep their own.
- `if not asked:`: a turn resumed without a new message: the user's last one

### `python/src/alexein/langchain.py`

- `_KEY = "alexein_memory"`: Where a run keeps what recall found, for each model call in it. Private to the middleware: it is not part of the agent's input or output.

### `python/src/alexein/llama_index.py`

- `_FRESH = 120.0`: How long one recall serves the same message: the reads of one tool loop share it.

### `python/src/alexein/openai_agents.py`

- `self._recalled: dict[tuple[int, str], str] = {}`: What `recall` found for each run - its context object - and user, for the model calls after a turn's first (a tool loop, a handoff), whose input no longer ends with the user's message. Per run, so two turns in flight for one user keep their own.
- `said = [_text(i).strip() for i in model.input if _role(i) == "user"]`: A run resumed after an approval, or in another process: nothing kept for it.

### `python/src/alexein/pydantic_ai.py`

- `if not asked:`: resumed, or continued without a prompt: recalled when it was asked

### `python/src/alexein/strands.py`

- `self._key = f"alexein:{id(self)}"`: Where this provider keeps an invocation's recall and turn: in the invocation's own state, so two agents, or two providers on one agent, never share them.

### `python/src/alexein/wrap.py`

- `_REUSE_SECONDS = 120.0`: How long one lookup serves the same message: the calls of one tool loop share it.
- `_shown: collections.OrderedDict[tuple[str, str], collections.deque[str]] = collections.Ord`: The memories already shown, by (app user, session): shown once per session, wherever the client is wrapped again for the next call.

### `typescript/src/langchain/index.ts`

- `stateSchema: z.object({ _alexeinMemory: z.string().optional() }),`: Underscored: private to the middleware, never in the agent's input or output.

### `typescript/src/openai-agents/index.ts`

- `readonly #recalled = new WeakMap<object, string>();`: What `recall` found for each run - its context object - for the model calls after the first in a turn (a tool loop, a handoff), whose input no longer ends with the user's message. Per run, so two turns in flight for one user keep their own.
- `const said = modelData.input.findLast(saidByUser);`: A run resumed after an approval, or in another process: nothing kept for it.

### `typescript/src/wrap/memory.ts`

- `const REUSE_MS = 120_000;`: How long one lookup serves the same message: the calls of one tool loop share it.
- `const shownBySession = new Map<string, string[]>();`: The memories already shown, by app user and session, wherever the client is wrapped again.
- `#missed(asking: string, started: number, fields: Partial<RecallInfo>): string {`: No memory for this call; the calls after it for the same message go without too.
