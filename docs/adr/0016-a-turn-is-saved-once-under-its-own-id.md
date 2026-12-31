# 16. A turn is saved once, under an id that a second attempt repeats

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A save can time out and still have landed, a framework can hand over the same session again, and a voice call can lose
its connection for minutes. Without fixed ids, each of these gives a second copy of what a person said. If what recall
added to a prompt were saved, memory would repeat itself as new.

## Decision

Each turn's id is made from its session, run or message, so sending it again edits what is there and does not add to
it. The voice package keeps turns in order while memory is away, up to a limit, and then drops the oldest with a
warning; one turn that the API refuses is put aside alone. It saves when the session closes, because the job can live
longer. What recall added is marked and never saved, and a message is saved after its own search, so a search does not
find the message that asked.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_agent.py`

- `self.memory.attach(self.session)`: In case the entrypoint did not: saving the turns must not hang on one line of setup.

### `integrations/livekit/src/alexein_livekit/_capture.py`

- `_BATCH = 20`: Turns wait while memory is down or the user is not yet known, up to `capture_buffer`; past it the oldest go, with a warning, so a long outage cannot grow a call's memory use without bound. A turn past `capture_max_chars` (a dictated paragraph is a few hundred) is cut, not refused.
- `_WRITE_SECONDS = 5.0`: A write that takes longer than this is tried again; ids make the second attempt replace the first.
- `oldest = next((t for t in self._waiting if not _among(t, self._sending)), None)`: The oldest turn not on its way already: one being sent may still land.
- `if len(batch) > 1:`: one bad turn: save them one by one, in order, until one must wait
- `if type(error).__name__ not in self._failed:`: Not the service's answer (a proxy's page, a closed client): like an outage, wait.

### `integrations/livekit/src/alexein_livekit/_memory.py`

- `task = asyncio.create_task(self.aclose(), name="alexein.close")`: The job may outlive its session by the room's departure timeout; save now, not then.

### `integrations/livekit/src/alexein_livekit/_recall.py`

- `MARK = "alexein"`: The marker on what recall adds to a prompt, so capture never saves it as something said.

### `integrations/livekit/src/alexein_livekit/_tools.py`

- `memory.note(note)`: its id makes a second landing of the first attempt a no-op

### `integrations/livekit/tests/test_modes.py`

- `assert [(i["kind"], i["role"], i["text"]) for i in service.added] == [`: The agent's own line in the call, so it keeps its time: "lives in Berlin" and, a call later, "moved to Lisbon" are then told apart by when, not shown as equally recent.

### `python/src/alexein/google_adk.py`

- `self._saved: dict[tuple[str, str], set[str]] = {}`: The events of each session already saved, so a session added again sends only what is new. Sent again from another process, an event edits what was saved, never copies.

### `python/src/alexein/llama_index.py`

- `if self.save:`: after the search, so it never finds the message it was asked

### `typescript/src/openai-agents/run.ts`

- `function turnOf(result: SavedResult): string {`: What sets this run's saves apart from another's with the same words: the model's response id, or - from a model that gives none, as Chat Completions does - one made for this result, so that saving it again still edits rather than adds.
