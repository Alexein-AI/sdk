# 10. A person's settings file is changed whole, under a lock, with a copy kept

Status: accepted. Written down on 2026-12-31 from comments in the code.

## Context

A settings file can hold comments, other servers and years of choices. It can be a link into a dotfiles folder, and two
runs of `connect` can happen at the same time. A file that is written by halves, or from an old reading, loses the
person's work.

## Decision

A file is read and written under a lock that both CLIs take by the same name, and put in place in one step. The first
copy is never replaced, because it is the file as the person had it. Links, hard links and the file's own permissions are
kept. An edit is made in the text and read back, and it is refused if it would change any other value or lose a comment.
Parsing the file and writing it out again was turned down, because comments and layout would go.

## Where it applies

### `integrations/cli-js/src/connect.ts`

- `function keepCopy(path: string) {`: A copy of a settings file kept beside it before it is changed: the first one, which holds the file as the person had it, is never replaced by a later run's.
- `function locked<T>(path: string, work: () => T): T {`: `work` done while this run alone holds `path`: a lock file beside it, made only where none is, which alexein-cli (Python) takes by the same name. Two runs at once - this CLI's, the other's, or both - each read the file only once the other has written it.
- `function resolved(path: string): string {`: The file `path` stands for: what a symlink points to, followed even where that is not there yet (a dotfiles link made before its file), so the link stays and its target gets the text.
- `function replaceFile(path: string, text: string, mode: number, fresh: boolean): void {`: `text` put in place of `path` whole: written beside it, then renamed over it, so nobody ever reads it half-written.
- `if (!fresh) chmodSync(temp, mode);`: A file that was there keeps its own mode, whatever the umask would make of it.
- `function update(`: The file at `path` changed by `change`, which gets its text (undefined when it is not there) and gives the text it should hold, or undefined to leave it: read and written under its lock, and replaced whole, so a run at the same time neither reads it half-written nor writes over what this one changed. A symlink stays one: what it points to is changed. A file there keeps its own mode, and one it makes gets 0644; a key makes either 0600. A copy is kept first (`Kept.copy`). Whether it changed.
- `if (there && statSync(target).nlink > 1) {`: A file with another name (a hard link, as some dotfiles managers make) is written where it is, under the lock, so every name keeps it: a rename would leave the others the old text.

### `integrations/cli-js/src/jsonc.ts`

- `interface Member {`: Settings files in JSON with comments and trailing commas (Zed's, Kilo's, Amp's ...): read, and one member set or taken out by editing the text where it stands, so the rest of the file - its comments, order, spacing and line endings - stays as the person wrote it. Every edit is read back before it is kept: one that would change any other value, or lose a comment, is refused.
- `function checked(`: The text, read back to hold exactly `value` under `path`, and every comment `before` held but those in `gone`, the span the edit replaced; throws if it would not.

### `integrations/cli-python/src/alexein_cli/connect.py`

- `if not fresh:`: A file that was there keeps its own mode, whatever the umask would make of it.
- `if there and target.stat().st_nlink > 1:`: A file with another name (a hard link, as some dotfiles managers make) is written where it is, under the lock, so every name keeps it: a rename would leave the others the old text.
