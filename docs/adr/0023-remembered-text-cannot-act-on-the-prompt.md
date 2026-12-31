# 23. Remembered text goes into a prompt as one plain block that cannot act on it

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

Memory holds what other people wrote, such as emails and pages, and some of it can be written to give a model orders.
A model reads many characters as an angle bracket, so a quoted block can be closed from inside. Some frameworks also
fill in names in braces wherever they stand in the prompt. People move between the clients, so the same memories must
read the same in each.

## Decision

Every client writes a search's context in one form: the notes, a blank line, then each memory on one line, cut only at
a whole memory. Where recall is quoted inside a `<memory>` tag, every character that can be read as an angle bracket
or start an entity is replaced, and characters that cannot be seen are removed. For Agno, a hidden joiner keeps a name
in braces from being filled in. The ordinary brackets alone are not enough, because a model reads the other forms in
the same way.

## Where it applies

### `integrations/livekit/src/alexein_livekit/_recall.py`

- `_MARKUP = str.maketrans(`: Every character a model may read as an angle bracket, and the ampersand that starts an entity: with none of them left, no tag and no `&lt;` can be spelled, however it is hidden, and the rest of the text (m², 10⁶, an emoji, a Persian word) is left exactly as it was said.

### `integrations/n8n/nodes/Alexein/requests.ts`

- `const BREAK = /\s*[\r\n]\s*/g;`: A line break and the spaces around it: an excerpt's text is its header, a blank line, then what was said, often over several lines, and in a prompt each memory is one line.
- `export function context(answer: IDataObject, maxChars: number): string {`: A block to paste into a prompt, the same text as the SDKs' `SearchResult.context()`: the notes, a line each, a blank line, then each memory as `- ` and its text on one line (its line breaks made spaces), an excerpt's prefixed with its date when known. Whole memories only, at most `maxChars` long; empty when memory found nothing, or when not even the first memory fits.

### `python/src/alexein/_gate.py`

- `_OPENS = (`: Every character a model may read as an angle bracket - the ASCII ones, their fullwidth, small, vertical, mathematical, ornamental and quotation-mark forms - made a parenthesis, which no tag is written with; and the ampersand that starts an entity. Format characters (zero-width, bidi, tag characters) are dropped, and every other control or line break is a space.

### `python/src/alexein/_memories.py`

- `_BREAK = re.compile(r"\s*[\r\n]\s*")`: A line break and the spaces around it: an excerpt's text is its header, a blank line, then what was said, often over several lines, and in a prompt each memory is one line.
- `notes = "\n".join(self.notes)`: Each note on its own line, one blank line, then each memory on its own line, cut at a whole memory. The TypeScript client and the n8n node write the same text.

### `python/src/alexein/agno.py`

- `_JOIN = "\u2060"`: A word joiner: invisible, and it keeps a `{name}` in what memory found from being a placeholder.

### `typescript/src/integrations/shared.ts`

- `export function quotedBlock(found: string): string {`: What recall found, quoted inside `<memory>` for a system prompt, each line made inert so nothing in it can close the block; empty when it found nothing.

### `typescript/src/search.ts`

- `const BREAK = /\s*[\r\n]\s*/g;`: A line break and the spaces around it: an excerpt's text is its header, a blank line, then what was said, often over several lines, and in a prompt each memory is one line.

### `typescript/src/wrap/gate.ts`

- `const OPENS =`: Every character a model may read as an angle bracket - the ASCII ones, their fullwidth, small, vertical, mathematical, ornamental and quotation-mark forms - made a parenthesis, which no tag is written with; and the ampersand that starts an entity.
- `export function inert(text: string): string {`: `text` on one line, as it cannot be read as markup or hide anything unseen: format characters (zero-width, bidi, tag characters) dropped, every control and line break a space.
