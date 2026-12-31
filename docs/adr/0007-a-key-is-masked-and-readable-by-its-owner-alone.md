# 7. A key is never shown, and only its owner can read it

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A key on a command line is in the shell's history and in the list of running programs. A tool can repeat its arguments
when it fails, and a file that is already there keeps its old permissions when it is written. Node.js 26 stopped using the
internal function that an earlier version relied on to hide typed keys, and the keys were then shown.

## Decision

`--key -` reads a key from standard input, and the keychain is given the key the same way. A key that is typed is read
one character at a time with the terminal's echo off. Every line that is printed has the key masked, also what another
tool printed. A file that holds a key is set so that only its owner can read it, also where a
tool that `connect` ran wrote it for others to read. Text that cannot be a key never reaches a keychain command.

## Where it applies

### `integrations/cli-js/src/cli.ts`

- `function readStdin(): string | undefined {`: What was piped in; nothing at a terminal, where reading would wait for the key, echoed.

### `integrations/cli-js/src/connect.ts`

- `const keyFile = o.key ? c.keyFile?.(host) : undefined;`: The tool wrote the key itself, in a file others may read.
- `function masked(text: string, key?: string): string {`: `text` with the key masked: to its prefix (`ax_***`, `tm_***`) when it has a key's shape, else to `***`. What a command printed goes through it too: a tool may repeat its arguments.

### `integrations/cli-js/src/credentials.ts`

- `const KEY_SHAPE = /^[A-Za-z0-9_-]+$/;`: What a key is made of; anything else is not one, and never goes on a keychain's command line.
- `export function keyFrom(`: The key `--key` gives: `-` reads it from the first line of stdin, so it is in no shell's history. Throws when `-` brings nothing.
- `put: (shell, key) =>`: Through `security -i`, so the key is on its stdin and never in the process list.
- `chmodSync(path, 0o600);`: a file that was there keeps its mode through a write

### `integrations/cli-js/src/ui.ts`

- `function hidden(prompt: string): Promise<string> {`: A line typed at the terminal with nothing of it shown: the terminal in raw mode, each key read as it comes, so no echo - the terminal's or readline's - can print a key. Enter ends it, Backspace takes a character back, Ctrl-C stops the command as it does anywhere, and escape sequences (arrows) are dropped. readline cannot be told to be quiet: Node 26 no longer writes through the `_writeToOutput` an older version of this file replaced, and typed keys were shown.

### `integrations/cli-python/src/alexein_cli/connect.py`

- `key_file = c.key_file(host) if o.key and c.key_file else None`: The tool wrote the key itself, in a file others may read.

### `integrations/cli-python/src/alexein_cli/credentials.py`

- `_KEY_SHAPE = re.compile(r"[A-Za-z0-9_-]+")`: What a key is made of; anything else is not one, and never goes on a keychain's command line.
- `path.chmod(0o600)`: a file that was there keeps its mode through a write
