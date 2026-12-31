# 11. The JavaScript and Python CLIs are one tool with one login

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

People install the CLI from npm or from PyPI, and some have both. Both give the same `alexein` command, and a person
does not expect a second login or a different answer. `npx` runs a package from its cache and does not leave a command
behind.

## Decision

Both CLIs keep the login in the same file and the same keychain entry, use the same rule for whose memory a command
reads, and ship the same guide, which a test compares. A personal key reads the person's own memory by default, and a
project's key must name a user. `alexein` is put on the PATH only after the person says yes, once, at a terminal. The
versions of the two packages are never compared, because each has its own.

## Where it applies

### `integrations/cli-js/src/credentials.ts`

- `import { spawnSync } from "node:child_process";`: Where `alexein login` keeps a key, and where the memory commands find it again: the key in the system's keychain where there is one - macOS's through `security`, Linux's through `secret-tool` - else in a file only its owner can read; and beside it, in `credentials.json`, what is not secret: where the key is kept, the address, the app user to use, and what the key is. `alexein-cli` (Python) reads and writes the same file and keychain entry, so a login with either CLI serves both.

### `integrations/cli-js/src/env.ts`

- `export function described(me: Me): string {`: The key as the console names it - its organisation and project by name, else by id - whether it is a personal key, and whether it writes. The Python CLI says the same.

### `integrations/cli-js/src/import.ts`

- `export function retryAfter(header: string | null, now = Date.now()): number | undefined {`: Seconds to wait: `Retry-After` as seconds or as an HTTP date; undefined for anything else, so the backoff applies. alexein-cli (Python) reads it the same way.

### `integrations/cli-js/src/install.ts`

- `import { existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs"`: The `alexein` command on PATH for good, so that after one `npx @alexein/cli ...` it is typed directly. npx runs the CLI from its cache and never keeps it on PATH: `install` installs it with npm, globally, where npm keeps the commands it installs - and the setup commands offer to, once, when they run through npx at a terminal. `alexein-cli install` (Python) does the same through `uv tool install`.
- `export function installed(host: Host): boolean {`: Whether `alexein` is on PATH for good. npx puts its cache's `node_modules/.bin` on the PATH of the command it runs, and every project's above it, so those are not counted: they are this run's copy, or a project's, not a command a new terminal has.
- `export function staleNote(`: Where this run is not the installed `alexein` (npx's copy) and that one is this package at an older version, a line that says so and how to update it: what `install` put on PATH stays at the version it installed. An `alexein` from alexein-cli (PyPI) is left alone: its versions are its own, and no update of it could reach this one's. `self` is the file this run was started from, so the installed copy itself is not run again.
- `export async function offerInstall(`: After a setup command that did what it was asked, at a terminal: when `alexein` is not on PATH, ask once - Enter is yes - to install it. A no is kept, and it is not asked again. Never asked where nobody can answer, or where what is printed goes somewhere other than a terminal.

### `integrations/cli-js/src/memory.ts`

- `import { chmodSync, closeSync, openSync, writeSync } from "node:fs";`: The memory commands - `alexein search`, `add`, `latest`, `open`, `subject`, `summary`, `history`, `status`, `forget` and `export` - each one route of the memory API through `@alexein/sdk`, and `login`, `logout` and `whoami` for the key they use. Each prints what came back for a person to read, or with `--json` the API's JSON as it came, for a script or an agent. The key is `--key`, else `ALEXEIN_API_KEY`, else the one `alexein login` kept. Whose memory is `--user`, else `ALEXEIN_USER`, else the one `login --user` kept, else `me` for a personal key - the person's own memory, as the console and every connected app name it. A project's key has no such default: its app users are its project's, and a command names one.

### `integrations/cli-python/src/alexein_cli/__init__.py`

- `from alexein_cli import connect as connecting`: The modules, not their functions: `create` and `doctor` are names of both, and binding the function here would hide the module of the same name from `alexein_cli.create`.
- `SKILL = TEMPLATES / "skill" / "SKILL.md"`: What `alexein skill` prints: the same file as `@alexein/cli skill`'s.
