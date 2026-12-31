# 19. Small talk is not looked up, and a short or long message is searched by the part that asks

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A search for "thanks" returns lines that only fill the prompt. A reply such as "the second one" says nothing that a
search can find alone, and a pasted email is longer than the longest question the API takes. People write in every
script, and the memory that answers a question often shares no word with it.

## Decision

A message made only of greetings, thanks or a go-ahead is skipped, unless it answers a question. A short message is
searched together with the end of the reply before it, and a long one by its end, where the question usually is.
Letters and digits of every language count as words. What the search returns is shown even when it shares no word with
the question, and the voice package also shows the last excerpts from earlier calls.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_lines.py`

- `_WORDS = re.compile(r"[^\W_]+")`: Words in every script: the letters and digits of any language. A Latin-only pattern found none in Urdu, Russian or Chinese, so those turns were never searched and were dropped from recall.
- `SHORT = 4`: A reply like "yes" or "the second one" says nothing a search can find on its own; with the agent's question before it, it says what was asked. Shared by recall's query and its lines.
- `SMALL_TALK = frozenset(`: Small talk holds nothing to look up, and what a search returns for it only fills the prompt with noise - unless it answers a question ("yes", after "Shall I book?").

### `integrations/livekit/src/alexein_livekit/_recall.py`

- `MARK = "alexein"`: The last excerpts (`recall_recent`), newest first, are shown after what the search matched: the call before this one often holds what a question needs without naming it, such as the "I'm vegetarian" behind "suggest a dinner", or an appointment that moved. Fetched once a call, so no turn waits.

### `integrations/livekit/src/alexein_livekit/_tools.py`

- `hits = [*found.excerpts, *memory.recent]`: the last calls too: they hold what goes unnamed

### `integrations/livekit/tests/test_modes.py`

- `diet = (`: "suggest a dinner" shares no word with "I'm vegetarian": a search by words finds nothing, and the call before this one says it.

### `python/src/alexein/_gate.py`

- `ACK_WORDS = frozenset(`: Words a go-ahead, a thank-you or a greeting is made of. A message of these alone (and perhaps one name: "Thanks Claude!") asks nothing memory could answer.

### `python/src/alexein/_integration.py`

- `MAX_QUERY = 2000`: The longest question memory takes, in characters. A longer one - a pasted email - is searched by its end, where its question usually is.

### `python/src/alexein/wrap.py`

- `_QUERY_CHARS = 2000`: The longest question memory takes. A longer one - a pasted email - is searched by its end.
- `_SHORT = 60`: A message shorter than this ("yes, do that") is searched with the end of the reply before it.

### `python/tests/test_wrap.py`

- `ANSWERS = [`: Questions as people ask them, and the memory that answers each: the answer is shown, though it shares no word with the question.

### `typescript/src/integrations/shared.ts`

- `export const MAX_QUERY = 2000;`: The longest question the API takes; a longer one (a pasted email) is searched by its end.

### `typescript/src/wrap/gate.ts`

- `const ACK_WORDS = new Set(`: Words a go-ahead, a thank-you or a greeting is made of. A message of these alone (and perhaps one name: "Thanks Claude!") asks nothing memory could answer.

### `typescript/src/wrap/memory.ts`

- `const QUERY_CHARS = 2000;`: The longest question memory takes; a longer one (a pasted email) is searched by its end.
- `const SHORT = 60;`: A message shorter than this ("yes, do that") is searched with the end of the reply before it.

### `typescript/test/wrap.test.ts`

- `const ANSWERS: [string, string][] = [`: Questions as people ask them, and the memory that answers each, sharing no word with it.
