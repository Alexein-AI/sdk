# 24. What a model is told about its memory tools comes from real calls

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

In a real voice test, a small model that was told nothing searched on every statement, and each search cost 1 to 1.5
seconds for what was already in front of it. A model that was given only the rules left out details, and said it had
noted something that it had not saved.

## Decision

The voice package adds a short guide after the application's own instructions, with examples, because a model follows
the examples. The guide differs for the mode where recall runs by itself and the mode where the tools are the only
memory. When a save is refused or memory is down, the tool says so, so that the model does not tell the person that it
is saved.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_tools.py`

- `AUTO_GUIDE = (`: Said to the model in auto mode, after your instructions. Told nothing, gpt-4.1-mini searched on every statement a caller made in a real voice test, a model round trip of 1 to 1.5 s each, for what recall had put in front of it already.
- `GUIDE = (`: Said to the model in tools mode, after your instructions: the tools are its only memory there, and a model that is not told when to save rarely does (n8n's Add tool says as much). Told the rules alone, a small model left out details and said "I've noted that" with nothing saved; the examples are what it follows.
- `return NOT_SAVED`: refused: saying "Saved." would be a lie the caller hears

### `typescript/src/openai-agents/tools.ts`

- `function failed(strict: boolean) {`: What the model is told when a tool fails: that memory is down, or what was wrong with what it asked, so it can carry on or try again. A wrong key, a run with no user in its context, or an outage when strict throws: those are the developer's to fix.
