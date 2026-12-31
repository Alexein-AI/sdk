# 20. Memory never holds up a reply and never makes one fail

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

The packages sit between a person and a model that is answering them. Memory can be slow, unreachable or return
something a version cannot read. In a voice call even a second of silence is noticed. A free search took about one
second end to end when it was measured on 2026-11-04, so a budget of half a second left every reply without memory.

## Decision

A lookup has a time budget, 1.5 seconds in the voice package, and past it the reply goes on without memory. The voice
package turns off the client's own retries, because waiting between them would be silence. Lookups that run at once
and saves that wait are limited in number. Each kind of failure is logged once in a while, and the voice package never
names the user in it. A wrong key or a run with no user still raises an error, because the developer has to correct
it.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_memory.py`

- `self.client = client or AsyncMemory(`: No retries of the client's own: its back-off would turn a dead host into seconds of silence on a turn, and capture retries writes itself. Not `fail_open` either: this package rides out an outage itself, and logs it once a call, never naming the user.
- `except Exception as error:`: a reply is never stopped by memory

### `integrations/livekit/src/alexein_livekit/_recall.py`

- `self._done(now, 0, timed_out=True, reused=reused)`: The lookup goes on: a preemptive retry or a tool's follow-up may still use it.
- `kind = type(error).__name__`: Once per kind of failure: an outage would otherwise log every turn of every call. The service's own words are left out, since they name the app user.

### `integrations/livekit/src/alexein_livekit/_settings.py`

- `recall_timeout: float = 1.5`: 1.5 s: on api.alexein.ai a free search for a caller with history took about 0.7 s at the service and about 1 s end to end (2026-11-04), so 0.5 s left every reply without memory.

### `integrations/livekit/tests/test_live.py`

- `await asyncio.sleep(2)`: A caller speaks after the greeting and speech-to-text, never the instant the call opens: by then the call's own lookup at the start has the connection open. Asked at once, the first recall opens a second connection and pays TLS within its budget.

### `python/src/alexein/wrap.py`

- `_IN_FLIGHT = threading.BoundedSemaphore(16)`: Lookups running at once, across every wrapped client: past it, a call goes without memory rather than wait in a queue.
- `_QUEUED = 256`: Saves waiting at once: past it, the oldest is dropped, with a warning.
- `_EXIT_WAIT = 2.0`: How long the process waits at exit for saves still queued, in seconds.
- `_WARN_EVERY = 60.0`: A warning of one kind is logged at most this often; the rest go to debug.
- `except Exception as error:`: the interpreter shutting down
- `except Exception as error:`: a helper this version does not know: no save, no error

### `python/tests/test_wrap.py`

- `assert "Turn 9 about Lisbon" in saved`: Kept, not last: two threads drain the queue, so the last saves can land in either order.

### `typescript/src/user.ts`

- `private rideOut(error: unknown, what: string): void {`: Throw `error` unless this client fails open and it is an outage; then log it, and the caller answers empty. Memory being down costs a reply its memory, not the reply.

### `typescript/src/wrap/index.ts`

- `}`: an event this version cannot read: it is handed on all the same
- `}`: a reply this version cannot read is not saved

### `typescript/src/wrap/memory.ts`

- `search.catch(() => {});`: a late failure is nobody's: the call went on
