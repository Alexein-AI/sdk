/**
 * `@alexein/cli connect`: Alexein AI's memory server added to the AI tools on this computer -
 * Claude Code, Grok Build (formerly Cursor), VS Code, GitHub Copilot CLI, Codex, Gemini CLI,
 * Antigravity, Devin Desktop, OpenCode, OpenClaw, Grok Build terminal, Kiro, Zed, Cline, Muse Code,
 * Amp, Factory Droid, Kilo Code, Junie and Qwen Code - so each searches the person's memory and saves what it learns.
 *
 * Each tool is told through its own command where it has one (`claude mcp add`, `code --add-mcp`),
 * so it writes its own settings; the others (Grok Build, Zed, Muse Code, Amp, Kilo Code, Junie, and
 * Devin Desktop and Kiro without their CLIs) have their file edited, the `alexein` entry alone,
 * after a copy of the file is kept. A file that may hold comments is edited in its text, so they
 * stay. Where a tool has an Alexein AI plugin, the plugin goes in instead: the same server, and
 * the guidance on when to search and save. Nothing is replaced that is already there, short of
 * `--force`; but where Alexein's plugin is there, running `connect` again updates it with the
 * tool's own command, and where `connect` put files in place (Codex's hooks script, the memory
 * skill), it puts in the ones this version ships. Where the tool documents an opt-in to update a
 * plugin by itself, it is turned on.
 *
 * `--remove` takes out what this adds - the plugin, the `alexein` server, or its entry in a file -
 * through the tool's own command where it has one, and leaves anything else named for Alexein.
 *
 * Codex has no Alexein plugin to install, so it gets what a plugin carries: Alexein's hooks script
 * (`hooks/alexein_hooks.mjs`, a copy of the plugins' own) put in `~/.alexein/hooks/`, its hooks in
 * `~/.codex/hooks.json`, the memory tools as that script's local server, and the plugin's memory
 * skill (`hooks/memory-skill.md`) in `~/.agents/skills/alexein-memory/`. The script signs in
 * once, through the browser, for the hooks and the tools alike.
 *
 * The tools sign in to Alexein themselves, so no key is written anywhere. `--key` is for where
 * nobody is there to sign in: then each gets the key in a header, and no plugin.
 */

import { spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  accessSync,
  chmodSync,
  closeSync,
  constants,
  copyFileSync,
  existsSync,
  fsyncSync,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  readlinkSync,
  realpathSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
  writeSync,
} from "node:fs";
import { homedir } from "node:os";
import { basename, delimiter, dirname, isAbsolute, join } from "node:path";
import { fileURLToPath } from "node:url";

import { dropIn, readJsonc, setIn } from "./jsonc.js";
import type { Console } from "./ui.js";
import { VERSION } from "./version.js";

export const URL = "https://api.alexein.ai/v1/mcp";
/** The server's name in every tool. A plugin's server is named by the plugin. */
export const NAME = "alexein";
const DOCS = "https://docs.alexein.ai/mcp";

/** What `connect` needs of the computer: a test hands in one over a scratch home. */
export interface Host {
  home: string;
  platform: NodeJS.Platform;
  env: NodeJS.ProcessEnv;
  /** Whether a command is on PATH. */
  has(command: string): boolean;
  /** A command run quietly: its exit code and what it printed. */
  run(command: string, args: string[]): { code: number; out: string };
  /** A command run in the terminal, for a sign-in that opens the browser. */
  attach(command: string, args: string[]): number;
}

export const localHost = (): Host => ({
  home: homedir(),
  platform: process.platform,
  env: process.env,
  has: (command) => onPath(command, process.env, process.platform),
  run(command, args) {
    const [file, line, verbatim] = spawned(command, args);
    const done = spawnSync(file, line, {
      encoding: "utf8",
      timeout: 120_000,
      windowsVerbatimArguments: verbatim,
    });
    return { code: done.status ?? 1, out: `${done.stdout ?? ""}${done.stderr ?? ""}` };
  },
  attach(command, args) {
    const [file, line, verbatim] = spawned(command, args);
    return (
      spawnSync(file, line, { stdio: "inherit", windowsVerbatimArguments: verbatim }).status ?? 1
    );
  },
});

/** Where a command is on PATH: on Windows, with each extension PATHEXT names. */
export function which(
  command: string,
  env: NodeJS.ProcessEnv,
  platform: NodeJS.Platform,
): string | undefined {
  const extensions = (env.PATHEXT ?? ".COM;.EXE;.BAT;.CMD").split(";").filter(Boolean);
  const names =
    platform === "win32" && !extensions.some((e) => command.toLowerCase().endsWith(e.toLowerCase()))
      ? extensions.map((e) => `${command}${e.toLowerCase()}`)
      : [command];
  for (const dir of (env.PATH ?? "").split(delimiter).filter(Boolean))
    for (const name of names) if (existsSync(join(dir, name))) return join(dir, name);
  return undefined;
}

export const onPath = (command: string, env: NodeJS.ProcessEnv, platform: NodeJS.Platform) =>
  which(command, env, platform) !== undefined;

/** A command as it is spawned here: as it is, or on Windows by its path on PATH. */
function spawned(command: string, args: string[]): [string, string[], boolean] {
  if (process.platform !== "win32") return [command, args, false];
  const file = which(command, process.env, "win32") ?? command;
  return windowsCommand(file, args, process.env.ComSpec);
}

/**
 * How Windows runs `file` with `args`, with no shell joining them unquoted: an `.exe` as it is,
 * Node quoting each argument; a `.cmd` or `.bat` (npm's shims) through cmd.exe, each argument in
 * double quotes, a quote in it doubled and `%` kept from expanding, so a header or a JSON argument
 * arrives whole - as cross-spawn does, and as Rust does since BatBadBut. The last item: the line
 * is passed as it is.
 */
export function windowsCommand(
  file: string,
  args: string[],
  comspec = "cmd.exe",
): [string, string[], boolean] {
  if (!/\.(cmd|bat)$/i.test(file)) return [file, args, false];
  const plain = (text: string) => {
    if (/[\r\n]/.test(text)) throw new Error("a command for cmd.exe cannot hold a line break");
    return text.replace(/%/g, "%%cd:~,%");
  };
  const quoted = (arg: string) =>
    plain(`"${arg.replace(/(\\*)"/g, '$1$1""').replace(/(\\+)$/, "$1$1")}"`);
  const line = [`"${plain(file)}"`, ...args.map(quoted)].join(" ");
  return [comspec, ["/d", "/e:on", "/v:off", "/s", "/c", `"${line}"`], true];
}

export interface ConnectOptions {
  only?: string[];
  key?: string;
  plugins: boolean;
  force: boolean;
  list: boolean;
  dryRun: boolean;
  /** Take out what `connect` added, instead of adding it. */
  remove?: boolean;
  /** With `list`: the same, as JSON. */
  json?: boolean;
  /** The memory server's address, when it is not Alexein's (`ALEXEIN_MCP_URL`). */
  url?: string;
}

/** The address the servers `connect` adds are given. */
const at = (o: ConnectOptions) => o.url ?? URL;

/** What a tool is told, in one of the ways `Client.add` knows. */
interface Plan {
  how: string;
  steps: [string, string[]][];
  /** Run in the terminal when there is one, for what the tool asks the person to review. */
  attach?: boolean;
  /** What is added instead when the steps fail: the server alone, when a plugin did not install. */
  fallback?: Plan;
  /** Said after why the steps failed, where there is no fallback: what to do instead. */
  hint?: string;
  /** The settings file, and the marketplace in it, whose entry gets `autoUpdate` once the steps
   *  succeed, so later releases of the plugin arrive by themselves. */
  autoUpdate?: [file: string, marketplace: string];
}

/** Said when a plugin does not install and nothing is added in its place. */
const NO_PLUGIN = "run connect again with --no-plugin to add the server alone";

interface Client {
  id: string;
  name: string;
  /** Other ids `connect` takes for it, named after it: an older one, kept working. */
  aliases?: string[];
  /** Whether it is on this computer. */
  found(host: Host): boolean;
  /** Whether Alexein is in it already, under any name. */
  present(host: Host): boolean;
  /** Whether some of what `plan` adds is here, though not all (Codex's server without its hooks):
   *  `connect` finishes it, and `--remove` takes it out. */
  partly?(host: Host): boolean;
  /** Why it cannot be added here (a version too old), or undefined. */
  refused?(host: Host): string | undefined;
  /** Why `connect` adds nothing here though nothing failed (Alexein's plugin is there already, which
   *  it would double), or undefined. */
  kept?(host: Host, o: ConnectOptions): string | undefined;
  /** What `--remove` leaves of Alexein, said after it (a plugin it did not install), or undefined. */
  leaves?(host: Host): string | undefined;
  /** What says where its `alexein` server points: its entry, or the tool's listing. With
   *  ALEXEIN_MCP_URL, Alexein counts as there only where this holds that address. */
  where?(host: Host): string;
  /** The file the tool's own command writes a key into: made readable by its owner alone after. */
  keyFile?(host: Host): string;
  /** Where its own page says how to add a key by hand, when `plan` adds nothing with one. */
  keyDocs?: string;
  /** The commands that add it: with the plugin when there is one and plugins are on. */
  plan(host: Host, o: ConnectOptions): Plan | undefined;
  /** Where Alexein is there already: what `connect` runs again to bring it up to date (the
   *  plugin's own update; or no steps, for the files `install` puts in place), or, where the tool
   *  has no command that updates a plugin, what to do by hand. Undefined for nothing to update. */
  update?(host: Host, o: ConnectOptions): Plan | string | undefined;
  /** Edits a settings file instead of running a command. */
  write?(host: Host, o: ConnectOptions): string;
  /** The settings file `write` edits, for `--dry-run` to name. */
  file?(host: Host): string;
  /** Files put in place, or taken out, before `plan` runs (Codex's hooks and their script), or
   *  after `write` has edited the settings (Muse Code's skill); what it changed. */
  install?(host: Host, o: ConnectOptions): string | undefined;
  /** What `install` would change, for `--dry-run` to say; undefined for nothing. */
  installs?(host: Host, o: ConnectOptions): string | undefined;
  /** Files taken out after `removal` runs; what it changed, or undefined for nothing. */
  uninstall?(host: Host): string | undefined;
  /** What `uninstall` takes out, for `--dry-run` to say. */
  uninstalls?: string;
  /** The commands that take out what `plan` added, of what is here; undefined when none is. */
  removal?(host: Host): Plan | undefined;
  /** Takes the `alexein` entry out of a settings file; undefined when it has none by that name. */
  unwrite?(host: Host): string | undefined;
  /** A sign-in run from the terminal, when the tool has one for what `plan` added. */
  login?(o: ConnectOptions, host: Host): [string, string[]] | undefined;
  /** The sign-in only starts, in the browser or at an address it prints, and returns, rather than
   *  waiting for it. */
  opens?: boolean;
  /** Where the person signs in when the sign-in printed an address to open elsewhere. */
  signedElsewhere?: string;
  /** Where the person signs in otherwise, for what `plan` added. */
  signIn: string | ((o: ConnectOptions) => string);
}

const headers = (key: string) => ({ Authorization: `Bearer ${key}`, "X-Alexein-User": "me" });
const headerFlags = (flag: string, key: string) =>
  Object.entries(headers(key)).flatMap(([k, v]) => [flag, `${k}: ${v}`]);
const mentions = (out: string) => /\balexein(-ai)?\b/i.test(out);
/** What steps run, by each command's first words: `claude plugin uninstall`. */
const commands = (steps: [string, string[]][]) =>
  steps.map(([command, args]) => [command, ...args.slice(0, 2)].join(" ")).join(", ");

/** Whether ALEXEIN_MCP_URL can be used: https, or plain http only to this computer. */
function usableUrl(text: string): boolean {
  if (/\s/.test(text)) return false;
  let parsed: globalThis.URL;
  try {
    parsed = new globalThis.URL(text);
  } catch {
    return false;
  }
  return (
    parsed.protocol === "https:" ||
    (parsed.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname))
  );
}

/** A JSON settings file, or `{}` when it is not there; undefined when it is not JSON. */
function readSettings(path: string): Record<string, unknown> | undefined {
  if (!existsSync(path)) return {};
  return asSettings(readFileSync(path, "utf8"));
}

/** A JSON file's text as an object; undefined when it is not one. */
function asSettings(text: string): Record<string, unknown> | undefined {
  try {
    const parsed: unknown = JSON.parse(text);
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : undefined;
  } catch {
    return undefined;
  }
}

/** A copy of a settings file kept beside it before it is changed: the first one, which holds the
 *  file as the person had it, is never replaced by a later run's. */
function keepCopy(path: string) {
  if (!existsSync(`${path}.bak`)) copyFileSync(path, `${path}.bak`);
}

/** How long a run waits for another to finish with a file, and when a lock left behind (by a run
 *  that was killed) no longer counts. */
const LOCK_WAIT = 10_000;
const LOCK_STALE = 30_000;

const pause = (ms: number) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

/**
 * `work` done while this run alone holds `path`: a lock file beside it, made only where none is,
 * which alexein-cli (Python) takes by the same name. Two runs at once - this CLI's, the other's, or
 * both - each read the file only once the other has written it.
 */
function locked<T>(path: string, work: () => T): T {
  const lock = `${path}.alexein-lock`;
  const until = Date.now() + LOCK_WAIT;
  for (;;) {
    try {
      closeSync(openSync(lock, "wx"));
      break;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== "EEXIST") throw error;
    }
    try {
      if (Date.now() - statSync(lock).mtimeMs > LOCK_STALE) rmSync(lock, { force: true });
    } catch {
      // Gone already: try again.
    }
    if (Date.now() > until) throw new Error(`${path} is being changed by another run; try again`);
    pause(20);
  }
  try {
    return work();
  } finally {
    rmSync(lock, { force: true });
  }
}

/** The file `path` stands for: what a symlink points to, followed even where that is not there yet
 *  (a dotfiles link made before its file), so the link stays and its target gets the text. */
function resolved(path: string): string {
  let at = path;
  for (let hops = 0; hops < 40; hops++) {
    let link: string;
    try {
      if (!lstatSync(at).isSymbolicLink()) break;
      link = readlinkSync(at);
    } catch {
      break;
    }
    at = isAbsolute(link) ? link : join(dirname(at), link);
  }
  return existsSync(at) ? realpathSync(at) : at;
}

/** `text` put in place of `path` whole: written beside it, then renamed over it, so nobody ever
 *  reads it half-written. */
function replaceFile(path: string, text: string, mode: number, fresh: boolean): void {
  const temp = join(dirname(path), `.${basename(path)}.${randomBytes(6).toString("hex")}.tmp`);
  const fd = openSync(temp, "wx", mode);
  try {
    writeSync(fd, text);
    fsyncSync(fd);
  } finally {
    closeSync(fd);
  }
  try {
    // A file that was there keeps its own mode, whatever the umask would make of it.
    if (!fresh) chmodSync(temp, mode);
    renameSync(temp, path);
  } catch (error) {
    rmSync(temp, { force: true });
    throw error;
  }
}

interface Kept {
  /** A file that holds a key: readable by its owner alone, even where it was not before. */
  secret?: boolean;
  /** Keep a copy of the file as it was before the first change (settings, not Alexein's own). */
  copy?: boolean;
}

/**
 * The file at `path` changed by `change`, which gets its text (undefined when it is not there) and
 * gives the text it should hold, or undefined to leave it: read and written under its lock, and
 * replaced whole, so a run at the same time neither reads it half-written nor writes over what
 * this one changed. A symlink stays one: what it points to is changed. A file there keeps its own
 * mode, and one it makes gets 0644; a key makes either 0600. A copy is kept first (`Kept.copy`).
 * Whether it changed.
 */
function update(
  path: string,
  change: (text: string | undefined) => string | undefined,
  { secret = false, copy = true }: Kept = {},
): boolean {
  const target = resolved(path);
  if (!existsSync(dirname(target))) {
    if (change(undefined) === undefined) return false;
    mkdirSync(dirname(target), { recursive: true });
  }
  return locked(target, () => {
    const there = existsSync(target);
    const before = there ? readFileSync(target, "utf8") : undefined;
    const after = change(before);
    if (after === undefined || after === before) {
      if (secret && there) chmodSync(target, 0o600);
      return false;
    }
    if (there) {
      try {
        accessSync(target, constants.W_OK);
      } catch {
        throw new Error(`${path} is read-only; change it by hand`);
      }
      if (copy) keepCopy(path);
    }
    const mode = secret ? 0o600 : there ? statSync(target).mode & 0o7777 : 0o644;
    // A file with another name (a hard link, as some dotfiles managers make) is written where it
    // is, under the lock, so every name keeps it: a rename would leave the others the old text.
    if (there && statSync(target).nlink > 1) {
      writeFileSync(target, after);
      chmodSync(target, mode);
    } else replaceFile(target, after, mode, !there);
    return true;
  });
}

function vscodeSettings(host: Host): string {
  if (host.platform === "darwin")
    return join(host.home, "Library", "Application Support", "Code", "User", "mcp.json");
  if (host.platform === "win32")
    return join(
      host.env.APPDATA ?? join(host.home, "AppData", "Roaming"),
      "Code",
      "User",
      "mcp.json",
    );
  return join(host.home, ".config", "Code", "User", "mcp.json");
}

function devinSettings(host: Host): string {
  return host.platform === "win32"
    ? join(host.env.APPDATA ?? join(host.home, "AppData", "Roaming"), "devin", "mcp_config.json")
    : join(host.home, ".config", "devin", "mcp_config.json");
}

const cursorSettings = (host: Host) => join(host.home, ".cursor", "mcp.json");
/** Claude Code's and Copilot CLI's user settings, where their `plugin marketplace add` declares a
 *  marketplace under `extraKnownMarketplaces`. */
const claudeSettings = (host: Host) =>
  join(host.env.CLAUDE_CONFIG_DIR || join(host.home, ".claude"), "settings.json");
const copilotSettings = (host: Host) =>
  join(host.env.COPILOT_HOME || join(host.home, ".copilot"), "settings.json");

/**
 * `autoUpdate: true` set on a marketplace's `extraKnownMarketplaces` entry, the opt-in Claude Code
 * and Copilot CLI document for a marketplace the person added, so its plugins update at the start
 * of a session. Only an entry that is there (the tool's `marketplace add` wrote it) and that the
 * person has not set either way is changed. Whether it is on.
 */
function autoUpdated([path, marketplace]: [string, string]): boolean {
  const entry = commentedServers(path, ["extraKnownMarketplaces"])[marketplace];
  if (typeof entry !== "object" || entry === null) return false;
  if ("autoUpdate" in entry) return (entry as { autoUpdate: unknown }).autoUpdate === true;
  try {
    editCommented(path, (text) =>
      setIn(text, ["extraKnownMarketplaces", marketplace, "autoUpdate"], true),
    );
    return true;
  } catch {
    // A file it cannot change: the plugin is in, and updates by hand.
    return false;
  }
}

/** Alexein's hooks script as this package ships it: a copy of the plugins' own. */
export const SHIPPED_SCRIPT = fileURLToPath(
  new globalThis.URL("../hooks/alexein_hooks.mjs", import.meta.url),
);
/** Where `connect` keeps it for the agents it wires without a plugin: a place that outlives npx's. */
export const hooksScript = (host: Host) =>
  join(host.home, ".alexein", "hooks", "alexein_hooks.mjs");
const codexHooks = (host: Host) =>
  join(host.env.CODEX_HOME || join(host.home, ".codex"), "hooks.json");

/** The memory skill as this package ships it: a copy of the Claude Code plugin's own. */
export const SHIPPED_SKILL = fileURLToPath(
  new globalThis.URL("../hooks/memory-skill.md", import.meta.url),
);
const SKILL_NAME = "alexein-memory";
/** Where Codex finds a skill of the person's own: their skills folder, one folder a skill. */
export const codexSkill = (host: Host) =>
  join(host.home, ".agents", "skills", SKILL_NAME, "SKILL.md");
/** The shipped skill with the `name` Codex needs (the plugin names it by its folder). */
const skillText = () =>
  readFileSync(SHIPPED_SKILL, "utf8").replace(/^---\n/, `---\nname: ${SKILL_NAME}\n`);
/** A skill file `connect` wrote, and none of the person's own under that name. */
const oursSkill = (text: string) =>
  text.startsWith(`---\nname: ${SKILL_NAME}\n`) &&
  text.includes("Alexein is this person's own memory");

/** The memory skill put where Codex finds it, replaced when the shipped copy differs; a skill of
 *  the person's own under that name is left as it is. */
function placeSkill(host: Host): void {
  const shipped = skillText();
  update(
    codexSkill(host),
    (kept) => (kept === undefined || oursSkill(kept) ? shipped : undefined),
    {
      copy: false,
    },
  );
}

/** The memory skill taken out of the person's skills, when `connect` put it there and no other
 *  tool it went to for still has Alexein (Codex and Muse Code share it): `except` is the one
 *  taken out. */
function dropSkill(host: Host, except: "codex" | "muse"): string | undefined {
  const target = codexSkill(host);
  const others =
    except === "codex"
      ? NAME in commentedServers(museSettings(host), ["mcp_servers"])
      : host.has("codex") && codexConnected(codexHas(host));
  if (others) return undefined;
  if (!existsSync(target) || !oursSkill(readFileSync(target, "utf8"))) return undefined;
  rmSync(dirname(target), { recursive: true, force: true });
  return dirname(target);
}

/** Codex's events, and the script's action for each: Claude Code's hooks, which Codex's match. */
/** Event, action, matcher, and the seconds Codex gives the hook: SessionEnd allows at most 3, so
 *  its send is handed off at once (as the plugins' SessionEnd does, in 2). */
const CODEX_EVENTS: [string, string, string | undefined, number][] = [
  ["SessionStart", "session-start", "startup|resume|clear|compact", 10],
  ["UserPromptSubmit", "prompt", undefined, 10],
  ["PostToolUse", "tool", undefined, 10],
  ["Stop", "stop", undefined, 10],
  ["PreCompact", "flush", undefined, 10],
  ["SessionEnd", "flush", undefined, 2],
];
/** A hook command `connect` wrote: one that runs Alexein's script, wherever it is kept. Both CLIs
 *  know Alexein's hooks by it, whichever of them wrote them. */
const ours = (command: unknown) =>
  typeof command === "string" && /alexein_hooks\.mjs"? run codex /.test(command);

interface HookGroup {
  matcher?: string;
  hooks?: { command?: unknown }[];
}

/** The groups under each event of a hooks file, with Alexein's taken out. */
function othersHooks(settings: Record<string, unknown>): Record<string, HookGroup[]> {
  const events = (settings.hooks ?? {}) as Record<string, unknown>;
  const kept: Record<string, HookGroup[]> = {};
  for (const [event, groups] of Object.entries(events)) {
    if (!Array.isArray(groups)) continue;
    const left = (groups as HookGroup[])
      .map((group) => ({ ...group, hooks: (group.hooks ?? []).filter((h) => !ours(h.command)) }))
      .filter((group) => group.hooks.length);
    if (left.length) kept[event] = left;
  }
  return kept;
}

/** Whether a hooks file holds any of Alexein's hooks. */
const holdsOurs = (settings: Record<string, unknown>) =>
  Object.values((settings.hooks ?? {}) as Record<string, unknown>)
    .flat()
    .some((group) => ((group as HookGroup)?.hooks ?? []).some((h) => ours(h.command)));

/** The script put where the hooks run it, replaced when the shipped copy differs. */
function placeScript(host: Host): string {
  const target = hooksScript(host);
  const shipped = readFileSync(SHIPPED_SCRIPT, "utf8");
  mkdirSync(dirname(target), { recursive: true, mode: 0o700 });
  update(target, () => shipped, { copy: false });
  return target;
}

/** Alexein's hooks set in Codex's hooks.json, anything else in it kept, and a copy. */
function writeCodexHooks(host: Host): string {
  const path = codexHooks(host);
  const script = placeScript(host);
  update(path, (text) => {
    const settings = text === undefined ? {} : asSettings(text);
    if (!settings) throw new Error(`${path} is not valid JSON; fix it, or add Alexein by hand`);
    const events = othersHooks(settings);
    for (const [event, action, matcher, timeout] of CODEX_EVENTS) {
      const hook = { type: "command", command: `node "${script}" run codex ${action}`, timeout };
      events[event] = [
        ...(events[event] ?? []),
        { ...(matcher ? { matcher } : {}), hooks: [hook] },
      ];
    }
    return JSON.stringify({ ...settings, hooks: events }, null, 2) + "\n";
  });
  return path;
}

/** Alexein's hooks taken out of Codex's hooks.json, with a copy; undefined when it has none. It
 *  is read again after: `--remove` never says the hooks went while any are left. */
function dropCodexHooks(host: Host): string | undefined {
  const path = codexHooks(host);
  if (!existsSync(path)) return undefined;
  const changed = update(path, (text = "") => {
    const settings = asSettings(text);
    if (!settings) throw new Error(`${path} is not valid JSON; take Alexein's hooks out by hand`);
    if (!holdsOurs(settings)) return undefined;
    return JSON.stringify({ ...settings, hooks: othersHooks(settings) }, null, 2) + "\n";
  });
  if (hasCodexHooks(host))
    throw new Error(`Alexein's hooks are still in ${path}; take them out by hand`);
  return changed ? path : undefined;
}

const hasCodexHooks = (host: Host) => holdsOurs(readSettings(codexHooks(host)) ?? {});

/** What Codex holds of Alexein, read the same way by alexein-cli (Python): the Alexein AI plugin,
 *  whose server `codex mcp list` names `alexein-ai`; the `alexein` server `connect` adds; and the
 *  hooks this CLI adds beside it. */
interface CodexHas {
  plugin: boolean;
  server: boolean;
  hooks: boolean;
}

function codexHas(host: Host): CodexHas {
  const listed = host.run("codex", ["mcp", "list"]).out;
  return {
    // Named `alexein-ai`, maybe after the plugin's own prefix; not `alexein-ai-dev`, a server of
    // the person's own.
    plugin: /^\s*(?:\S*[:@/])?alexein-ai(\s|$)/m.test(listed),
    server: /^\s*alexein(\s|$)/m.test(listed),
    hooks: hasCodexHooks(host),
  };
}

/** Whether Codex has Alexein as `connect` adds it, by either CLI: its server or its hooks. */
const codexConnected = (has: CodexHas) => has.server || has.hooks;

/** Why `connect` adds nothing to Codex: the plugin is there, which `connect` would only double. */
const CODEX_PLUGIN =
  "has the Alexein AI plugin, which connect adds nothing beside (connect codex --remove takes out what connect added before, and keeps the plugin)";

/** OpenCode's global settings, which `opencode mcp add --global` writes and has no command to undo. */
const opencodeSettings = (host: Host) =>
  join(host.env.XDG_CONFIG_HOME || join(host.home, ".config"), "opencode", "opencode.json");

/** The `alexein` server taken out of OpenCode's settings, which may hold comments, in its version
 *  2 place (`mcp.servers`) or its version 1 one (`mcp`), with a copy kept; undefined when it has
 *  none by that name. */
const dropOpencodeServer = (host: Host) =>
  dropCommented(opencodeSettings(host), ["mcp", "servers"]) ??
  dropCommented(opencodeSettings(host), ["mcp"]);

/** The plugins `connect` installs where plugins are on and no key is given. */
const OPENCODE_PLUGIN = "@alexein/opencode";
const OPENCLAW_PLUGIN = "npm:@alexein/openclaw";
/** Grok Build's terminal app runs the Claude Code plugin as it is. */
const GROK_PLUGIN = "Alexein-AI/claude-plugins#plugins/alexein";
const withPlugin = (o: ConnectOptions) => o.plugins && !o.key;

/** Whether OpenCode's settings hold the `alexein` server, in its version 2 or version 1 place. */
const opencodeHasServer = (host: Host) =>
  NAME in commentedServers(opencodeSettings(host), ["mcp", "servers"]) ||
  NAME in commentedServers(opencodeSettings(host), ["mcp"]);

/** OpenCode's server alone, as `connect` added it before the plugin. */
const opencodeServer = (o: ConnectOptions): Plan => ({
  how: "opencode mcp add",
  steps: [
    [
      "opencode",
      [
        "mcp",
        "add",
        "--global",
        "--url",
        at(o),
        ...(o.key
          ? Object.entries(headers(o.key)).flatMap(([k, v]) => ["--header", `${k}=${v}`])
          : []),
        NAME,
      ],
    ],
  ],
});

/** Grok Build's server alone. */
const grokServer = (o: ConnectOptions): Plan => ({
  how: "grok mcp add",
  steps: [
    [
      "grok",
      [
        "mcp",
        "add",
        "--transport",
        "http",
        NAME,
        at(o),
        ...(o.key ? headerFlags("--header", o.key) : []),
      ],
    ],
  ],
});

/** Whether OpenClaw has Alexein's plugin loaded. */
const openclawPlugin = (host: Host) =>
  host.run("openclaw", ["plugins", "inspect", NAME]).code === 0;

/** OpenClaw's server alone: `mcp set` saves the definition as given, with no probe that would
 *  need the sign-in first. */
const openclawServer = (o: ConnectOptions): Plan => ({
  how: "openclaw mcp set",
  steps: [
    [
      "openclaw",
      [
        "mcp",
        "set",
        NAME,
        JSON.stringify({
          url: at(o),
          transport: "streamable-http",
          ...(o.key ? { headers: headers(o.key) } : { auth: "oauth" }),
        }),
      ],
    ],
  ],
});

/** A settings file that may hold comments, as a JSON value; `{}` when it is not there, undefined
 *  when it cannot be read. */
function readCommented(path: string): Record<string, unknown> | undefined {
  if (!existsSync(path)) return {};
  try {
    const parsed = readJsonc(readFileSync(path, "utf8"));
    return typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : undefined;
  } catch {
    return undefined;
  }
}

/** The servers under `field` (a path of keys) in a settings file that may hold comments. */
function commentedServers(path: string, field: string[]): Record<string, unknown> {
  let value: unknown = readCommented(path);
  for (const key of field)
    value =
      typeof value === "object" && value !== null
        ? (value as Record<string, unknown>)[key]
        : undefined;
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

const hasCommented = (path: string, field: string[]) =>
  Object.keys(commentedServers(path, field)).some((name) => mentions(name));

/** A settings file changed by `edit`, in its text, so its comments and layout stay; a copy kept.
 *  Undefined when `edit` had nothing to change. */
function editCommented(
  path: string,
  edit: (text: string) => string | undefined,
  secret = false,
): string | undefined {
  let found = true;
  update(
    path,
    (text = "") => {
      let next: string | undefined;
      try {
        next = edit(text);
      } catch (error) {
        throw new Error(`${path}: ${(error as Error).message}; change it by hand`);
      }
      found = next !== undefined;
      return next;
    },
    { secret },
  );
  return found ? path : undefined;
}

/** `entry` set as `NAME` under `field`, everything else in the file as it was, and a copy kept. */
const setCommented = (
  path: string,
  field: string[],
  entry: Record<string, unknown>,
  o: ConnectOptions,
) => editCommented(path, (text) => setIn(text, [...field, NAME], entry), Boolean(o.key))!;

/** The `alexein` entry under `field`, as JSON; "" when there is none. */
const entryOf = (path: string, field: string[]) =>
  JSON.stringify(commentedServers(path, field)[NAME] ?? "");

/** `NAME` taken out from under `field`, with a copy kept; undefined when it has none by that name. */
const dropCommented = (path: string, field: string[]) =>
  existsSync(path) ? editCommented(path, (text) => dropIn(text, [...field, NAME])) : undefined;

const configHome = (host: Host) => host.env.XDG_CONFIG_HOME || join(host.home, ".config");

/** Zed's settings: `~/.config/zed` on macOS and Linux (XDG_CONFIG_HOME on Linux), `%APPDATA%\Zed`
 *  on Windows. */
function zedSettings(host: Host): string {
  if (host.platform === "win32")
    return join(host.env.APPDATA ?? join(host.home, "AppData", "Roaming"), "Zed", "settings.json");
  const base = host.platform === "linux" ? configHome(host) : join(host.home, ".config");
  return join(base, "zed", "settings.json");
}

/** Muse Code's user settings, in XDG_CONFIG_HOME when it is set. */
const museSettings = (host: Host) => join(configHome(host), "muse", "settings.json");
const ampSettings = (host: Host) => join(host.home, ".config", "amp", "settings.json");
const kiroSettings = (host: Host) => join(host.home, ".kiro", "settings", "mcp.json");
const junieSettings = (host: Host) => join(host.home, ".junie", "mcp", "mcp.json");
const qwenSettings = (host: Host) => join(host.home, ".qwen", "settings.json");
const clineSettings = (host: Host) =>
  host.env.CLINE_MCP_SETTINGS_PATH ||
  join(host.home, ".cline", "data", "settings", "cline_mcp_settings.json");

/** Kilo's global settings: `kilo.jsonc`, or `kilo.json` where that is the one there. */
function kiloSettings(host: Host): string {
  const dir = join(configHome(host), "kilo");
  const jsonc = join(dir, "kilo.jsonc");
  return !existsSync(jsonc) && existsSync(join(dir, "kilo.json")) ? join(dir, "kilo.json") : jsonc;
}

/** Kiro's servers, by its CLI when it has it: it knows where its global settings are. */
const kiroListed = (host: Host) =>
  host.has("kiro-cli") && mentions(host.run("kiro-cli", ["mcp", "list", "global"]).out);

const keyed = (o: ConnectOptions) => (o.key ? { headers: headers(o.key) } : {});

export const CLIENTS: Client[] = [
  {
    id: "claude-code",
    where: (host) => host.run("claude", ["mcp", "get", NAME]).out,
    name: "Claude Code",
    found: (host) => host.has("claude"),
    present: (host) =>
      host.run("claude", ["mcp", "get", NAME]).code === 0 ||
      /alexein@alexein/.test(host.run("claude", ["plugin", "list"]).out),
    // The plugin, or the server alone where it does not install (no git, GitHub out of reach). A
    // server at the user scope goes first: the plugin brings its own, and with --force Claude Code
    // will not add a name it holds, so a new key could not take the old one's place.
    plan: (host, o) => {
      const before = /Scope: User/.test(host.run("claude", ["mcp", "get", NAME]).out)
        ? [["claude", ["mcp", "remove", "--scope", "user", NAME]] as [string, string[]]]
        : [];
      const server: [string, string[]] = [
        "claude",
        [
          "mcp",
          "add",
          "--transport",
          "http",
          "--scope",
          "user",
          NAME,
          at(o),
          // After the name and address: Claude Code's --header takes every value after it.
          ...(o.key ? headerFlags("--header", o.key) : []),
        ],
      ];
      return withPlugin(o)
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ...before,
              ["claude", ["plugin", "marketplace", "add", "Alexein-AI/claude-plugins"]],
              ["claude", ["plugin", "install", "alexein@alexein"]],
            ],
            autoUpdate: [claudeSettings(host), "alexein"],
            fallback: { how: "claude mcp add", steps: [server] },
          }
        : { how: "claude mcp add", steps: [...before, server] };
    },
    // Its marketplace first: `plugin update` reads the catalog as it was last fetched.
    update: (host, o) =>
      withPlugin(o) && /alexein@alexein/.test(host.run("claude", ["plugin", "list"]).out)
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ["claude", ["plugin", "marketplace", "update", "alexein"]],
              ["claude", ["plugin", "update", "alexein@alexein"]],
            ],
            autoUpdate: [claudeSettings(host), "alexein"],
          }
        : undefined,
    // The plugin signs itself in, for its hooks and its memory tools alike: there is no server
    // sign-in to run for it.
    login: (o) => (o.plugins && !o.key ? undefined : ["claude", ["mcp", "login", NAME]]),
    signIn: (o) =>
      o.plugins && !o.key
        ? "start a new session: its first start opens the sign-in (or run /alexein:sign-in)"
        : "run /mcp in Claude Code and sign in",
    // The plugin, and the server at the user scope `plan` adds it at: never a project's own.
    removal: (host) => {
      const steps: [string, string[]][] = [];
      if (/alexein@alexein/.test(host.run("claude", ["plugin", "list"]).out))
        steps.push(["claude", ["plugin", "uninstall", "alexein@alexein"]]);
      if (host.run("claude", ["mcp", "get", NAME]).code === 0)
        steps.push(["claude", ["mcp", "remove", "--scope", "user", NAME]]);
      return steps.length ? { how: commands(steps), steps } : undefined;
    },
  },
  {
    id: "cursor",
    where: (host) => entryOf(cursorSettings(host), ["mcpServers"]),
    name: "Grok Build",
    found: (host) => host.has("cursor") || existsSync(join(host.home, ".cursor")),
    present: (host) => hasCommented(cursorSettings(host), ["mcpServers"]),
    plan: () => undefined,
    write: (host, o) =>
      setCommented(cursorSettings(host), ["mcpServers"], { url: at(o), ...keyed(o) }, o),
    file: cursorSettings,
    // Grok Build's desktop app, as Cursor is now: its servers are managed from Customize.
    signIn: "open Customize in the sidebar and sign in to alexein there",
    unwrite: (host) => dropCommented(cursorSettings(host), ["mcpServers"]),
  },
  {
    id: "vscode",
    where: (host) => entryOf(vscodeSettings(host), ["servers"]),
    name: "VS Code",
    found: (host) => host.has("code"),
    present: (host) => hasCommented(vscodeSettings(host), ["servers"]),
    plan: (_host, o) => ({
      how: "code --add-mcp",
      steps: [
        [
          "code",
          [
            "--add-mcp",
            JSON.stringify({
              name: NAME,
              type: "http",
              url: at(o),
              ...(o.key ? { headers: headers(o.key) } : {}),
            }),
          ],
        ],
      ],
    }),
    signIn: "run MCP: List Servers, start alexein and allow the sign-in",
    // `code` adds a server but has no command that takes one out: its file is edited instead, in
    // its text, as it may hold comments.
    unwrite: (host) => dropCommented(vscodeSettings(host), ["servers"]),
  },
  {
    id: "copilot",
    where: (host) => host.run("copilot", ["mcp", "list"]).out,
    name: "GitHub Copilot CLI",
    found: (host) => host.has("copilot"),
    present: (host) => mentions(host.run("copilot", ["mcp", "list"]).out),
    plan: (host, o) =>
      o.plugins && !o.key
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ["copilot", ["plugin", "marketplace", "add", "Alexein-AI/copilot-plugin"]],
              ["copilot", ["plugin", "install", "alexein-ai@alexein-ai"]],
            ],
            hint: NO_PLUGIN,
            autoUpdate: [copilotSettings(host), "alexein-ai"],
          }
        : {
            how: "copilot mcp add",
            steps: [
              [
                "copilot",
                [
                  "mcp",
                  "add",
                  "--transport",
                  "http",
                  NAME,
                  at(o),
                  // After the name and address, as for Claude Code: --header takes every value after it.
                  ...(o.key ? headerFlags("--header", o.key) : []),
                ],
              ],
            ],
          },
    update: (host, o) =>
      withPlugin(o) && mentions(host.run("copilot", ["plugin", "list"]).out)
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ["copilot", ["plugin", "marketplace", "update", "alexein-ai"]],
              ["copilot", ["plugin", "update", "alexein-ai@alexein-ai"]],
            ],
            autoUpdate: [copilotSettings(host), "alexein-ai"],
          }
        : undefined,
    signIn: (o) =>
      o.plugins && !o.key
        ? "start copilot: the sign-in opens once"
        : "run /mcp in copilot and authenticate",
    // The plugin's server goes with the plugin: `mcp remove` refuses it.
    removal: (host) =>
      mentions(host.run("copilot", ["plugin", "list"]).out)
        ? {
            how: "copilot plugin uninstall",
            steps: [["copilot", ["plugin", "uninstall", "alexein-ai@alexein-ai"]]],
          }
        : { how: "copilot mcp remove", steps: [["copilot", ["mcp", "remove", NAME]]] },
  },
  {
    id: "codex",
    name: "Codex",
    found: (host) => host.has("codex"),
    // The plugin, or both the server and the hooks: a Codex with one alone (connect 0.5.0's
    // server, alexein-cli's, or a run cut short) is finished by `connect`, which replaces the
    // server with the hooks script's own.
    present: (host) => {
      const has = codexHas(host);
      return has.plugin || (has.server && has.hooks);
    },
    partly: (host) => {
      const has = codexHas(host);
      return !has.plugin && codexConnected(has);
    },
    kept: (host, o) => {
      if (codexHas(host).plugin) return CODEX_PLUGIN;
      // The hooks reach Alexein where the script is told to: with another server address, there too.
      if (o.url && !host.env.ALEXEIN_API_URL)
        return "its hooks need ALEXEIN_API_URL (and ALEXEIN_CONSOLE_URL) beside ALEXEIN_MCP_URL";
      return undefined;
    },
    // Without a key: Alexein's hooks, and the memory tools as the hooks script's own server, so
    // one sign-in serves both. With one: nothing, as a key goes in Codex's settings by hand.
    keyDocs: `${DOCS}/codex#with-a-personal-key-for-scripts-and-ci`,
    plan: (host, o) =>
      o.key
        ? undefined
        : {
            how: "Alexein's hooks and codex mcp add",
            steps: [
              [
                "codex",
                ["mcp", "add", NAME, "--", "node", hooksScript(host), "run", "codex", "mcp"],
              ],
            ],
          },
    install: (host) => {
      placeSkill(host);
      return writeCodexHooks(host);
    },
    installs: () => "Alexein's hooks in its settings",
    // The hooks script and the memory skill this version ships, put in by `install`.
    update: (host, o) =>
      o.key || codexHas(host).plugin
        ? undefined
        : { how: "Alexein's hooks script and memory skill", steps: [] },
    login: (_o, host) => ["node", [hooksScript(host), "run", "codex", "sign-in"]],
    opens: true,
    signIn: "run /hooks in Codex and trust Alexein's hooks; its sign-in opens in your browser",
    signedElsewhere:
      "run /hooks in Codex and trust Alexein's hooks; sign in at the address above, then give back the code",
    removal: (host) =>
      codexHas(host).server
        ? { how: "codex mcp remove", steps: [["codex", ["mcp", "remove", NAME]]] }
        : undefined,
    uninstall: (host) =>
      [dropCodexHooks(host), dropSkill(host, "codex")].filter(Boolean).join(", ") || undefined,
    uninstalls: "Alexein's hooks taken out of its settings",
    leaves: (host) =>
      codexHas(host).plugin
        ? "its Alexein AI plugin stays: take it out with Codex's own plugin commands"
        : undefined,
  },
  {
    id: "gemini-cli",
    keyFile: (host) => join(host.home, ".gemini", "settings.json"),
    where: (host) => host.run("gemini", ["mcp", "list"]).out,
    name: "Gemini CLI",
    aliases: ["gemini"],
    found: (host) => host.has("gemini"),
    present: (host) => mentions(host.run("gemini", ["mcp", "list"]).out),
    plan: (_host, o) => ({
      how: "gemini mcp add",
      steps: [
        [
          "gemini",
          [
            "mcp",
            "add",
            "--transport",
            "http",
            "--scope",
            "user",
            ...(o.key ? headerFlags("--header", o.key) : []),
            NAME,
            at(o),
          ],
        ],
      ],
    }),
    signIn: "start Gemini CLI; it opens the sign-in (or run /mcp auth alexein)",
    // The user scope `plan` adds it at: without one, `gemini mcp remove` looks in the project's.
    removal: () => ({
      how: "gemini mcp remove",
      steps: [["gemini", ["mcp", "remove", "--scope", "user", NAME]]],
    }),
  },
  {
    id: "antigravity",
    where: (host) => host.run("agy", ["mcp", "list"]).out,
    name: "Antigravity",
    found: (host) => host.has("agy"),
    present: (host) =>
      mentions(host.run("agy", ["plugin", "list"]).out) ||
      mentions(host.run("agy", ["mcp", "list"]).out),
    plan: (_host, o) =>
      o.plugins && !o.key
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ["agy", ["plugin", "install", "https://github.com/Alexein-AI/antigravity-plugin"]],
            ],
            hint: NO_PLUGIN,
          }
        : {
            how: "agy mcp add",
            steps: [
              [
                "agy",
                ["mcp", "add", ...(o.key ? headerFlags("--header", o.key) : []), NAME, at(o)],
              ],
            ],
          },
    // Its CLI documents no command that updates a plugin, nor reinstalling as the way to.
    update: (host, o) =>
      withPlugin(o) && mentions(host.run("agy", ["plugin", "list"]).out)
        ? "its CLI has no command that updates a plugin: run agy plugin uninstall alexein-ai, then connect again"
        : undefined,
    signIn: "open /plugin in Antigravity, expand alexein-ai and choose Sign in",
    // The plugin, by its name. A server alone is taken out in Antigravity's settings: its CLI
    // documents no command for that.
    removal: (host) =>
      mentions(host.run("agy", ["plugin", "list"]).out)
        ? {
            how: "agy plugin uninstall",
            steps: [["agy", ["plugin", "uninstall", "alexein-ai"]]],
          }
        : undefined,
  },
  {
    id: "devin",
    where: (host) => entryOf(devinSettings(host), ["mcpServers"]),
    name: "Devin Desktop",
    found: (host) => host.has("devin") || existsSync(dirname(devinSettings(host))),
    present: (host) => hasCommented(devinSettings(host), ["mcpServers"]),
    plan: (host, o) =>
      host.has("devin") && !o.key
        ? { how: "devin mcp add", steps: [["devin", ["mcp", "add", NAME, at(o), "-s", "user"]]] }
        : undefined,
    write: (host, o) =>
      setCommented(
        devinSettings(host),
        ["mcpServers"],
        { url: at(o), transport: "http", ...keyed(o) },
        o,
      ),
    file: devinSettings,
    signIn: "open Customize › MCPs and select Authenticate on alexein",
    // Its CLI where it has it, at the user scope `plan` adds it at: that writes the file `present`
    // reads, which is edited instead without the CLI.
    removal: (host) =>
      host.has("devin") && NAME in commentedServers(devinSettings(host), ["mcpServers"])
        ? {
            how: "devin mcp remove",
            steps: [["devin", ["mcp", "remove", "-s", "user", NAME]]],
          }
        : undefined,
    unwrite: (host) => dropCommented(devinSettings(host), ["mcpServers"]),
  },
  {
    id: "opencode",
    where: (host) =>
      entryOf(opencodeSettings(host), ["mcp", "servers"]) +
      entryOf(opencodeSettings(host), ["mcp"]) +
      host.run("opencode", ["mcp", "list"]).out,
    name: "OpenCode",
    found: (host) => host.has("opencode"),
    present: (host) =>
      mentions(host.run("opencode", ["plugin", "list"]).out) ||
      mentions(host.run("opencode", ["mcp", "list"]).out),
    // OpenCode 1 asks its `mcp add` questions at the terminal instead of taking the flags.
    refused: (host) =>
      /^v?[01]\./.test(host.run("opencode", ["--version"]).out.trim())
        ? "needs OpenCode 2 or newer: update it, then run connect again"
        : undefined,
    plan: (_host, o) =>
      withPlugin(o)
        ? {
            how: "the Alexein AI plugin",
            steps: [["opencode", ["plugin", "add", OPENCODE_PLUGIN]]],
            fallback: opencodeServer(o),
          }
        : opencodeServer(o),
    // The server an earlier `connect` added goes first: the plugin brings its own, which signs in
    // with its hooks. If the plugin does not install, the fallback adds the server again.
    install: (host, o) =>
      withPlugin(o) && opencodeHasServer(host) ? dropOpencodeServer(host) : undefined,
    installs: (host, o) =>
      withPlugin(o) && opencodeHasServer(host)
        ? "the alexein server connect added before taken out of its settings"
        : undefined,
    update: (host, o) =>
      withPlugin(o) && mentions(host.run("opencode", ["plugin", "list"]).out)
        ? {
            how: "the Alexein AI plugin",
            steps: [["opencode", ["plugin", "update", OPENCODE_PLUGIN]]],
          }
        : undefined,
    login: (o) => (withPlugin(o) ? undefined : ["opencode", ["mcp", "auth", NAME]]),
    signIn: (o) =>
      withPlugin(o)
        ? "start OpenCode and allow the sign-in in your browser (or run /alexein-sign-in)"
        : "run opencode mcp auth alexein",
    removal: (host) =>
      mentions(host.run("opencode", ["plugin", "list"]).out)
        ? {
            how: "opencode plugin remove",
            steps: [["opencode", ["plugin", "remove", OPENCODE_PLUGIN]]],
          }
        : undefined,
    // OpenCode has no command that takes a server out: its global settings are edited instead.
    unwrite: (host) => dropOpencodeServer(host),
  },
  {
    id: "openclaw",
    where: (host) => host.run("openclaw", ["mcp", "list"]).out,
    name: "OpenClaw",
    found: (host) => host.has("openclaw"),
    present: (host) => openclawPlugin(host) || mentions(host.run("openclaw", ["mcp", "list"]).out),
    // The plugin's install asks the person to review its access to conversations, so it runs in
    // the terminal where there is one. A server `connect` set before goes first: it would take the
    // place of the plugin's.
    plan: (host, o) =>
      withPlugin(o)
        ? {
            how: "the Alexein AI plugin",
            steps: [
              ...(!openclawPlugin(host) && mentions(host.run("openclaw", ["mcp", "list"]).out)
                ? [["openclaw", ["mcp", "unset", NAME]] as [string, string[]]]
                : []),
              ["openclaw", ["plugins", "install", OPENCLAW_PLUGIN]],
            ],
            attach: true,
            fallback: openclawServer(o),
          }
        : openclawServer(o),
    // In the terminal where there is one, as the install: it asks to confirm a package that
    // differs from what npm lists.
    update: (host, o) =>
      withPlugin(o) && openclawPlugin(host)
        ? {
            how: "the Alexein AI plugin",
            steps: [["openclaw", ["plugins", "update", NAME]]],
            attach: true,
          }
        : undefined,
    login: (o) => (withPlugin(o) ? undefined : ["openclaw", ["mcp", "login", NAME]]),
    signIn: (o) =>
      withPlugin(o) ? "send /alexein sign-in to your agent" : "run openclaw mcp login alexein",
    removal: (host) =>
      openclawPlugin(host)
        ? {
            how: "openclaw plugins uninstall",
            steps: [["openclaw", ["plugins", "uninstall", NAME]]],
          }
        : { how: "openclaw mcp unset", steps: [["openclaw", ["mcp", "unset", NAME]]] },
  },
  {
    // Grok Build's terminal app, where the Cursor CLI went: user scope is its default.
    id: "grok",
    where: (host) => host.run("grok", ["mcp", "list"]).out,
    name: "Grok Build terminal",
    found: (host) => host.has("grok"),
    present: (host) =>
      mentions(host.run("grok", ["plugin", "list"]).out) ||
      mentions(host.run("grok", ["mcp", "list"]).out),
    // A server `connect` added before goes first: the plugin brings its own, by the same name.
    // The install asks to trust the plugin's hooks, which `--trust` answers, so it runs where
    // nobody is there to answer; the line it adds says so.
    plan: (host, o) =>
      !withPlugin(o)
        ? grokServer(o)
        : {
            how: "the Alexein AI plugin, its hooks trusted with --trust",
            steps: [
              ...(mentions(host.run("grok", ["mcp", "list"]).out)
                ? [["grok", ["mcp", "remove", NAME]] as [string, string[]]]
                : []),
              ["grok", ["plugin", "install", "--trust", GROK_PLUGIN]],
            ],
            fallback: grokServer(o),
          },
    // With no fallback: Grok refuses to install it twice, and a failed update leaves it in place.
    update: (host, o) =>
      withPlugin(o) && mentions(host.run("grok", ["plugin", "list"]).out)
        ? { how: "the Alexein AI plugin", steps: [["grok", ["plugin", "update", NAME]]] }
        : undefined,
    signIn: (o) =>
      withPlugin(o)
        ? "start grok: the sign-in opens in your browser (or run /alexein:sign-in)"
        : "start grok: the sign-in opens in your browser (or open /mcps and press i on alexein)",
    removal: (host) =>
      mentions(host.run("grok", ["plugin", "list"]).out)
        ? { how: "grok plugin uninstall", steps: [["grok", ["plugin", "uninstall", NAME]]] }
        : { how: "grok mcp remove", steps: [["grok", ["mcp", "remove", NAME]]] },
  },
  {
    // Its CLI where it has it, at the global scope; the IDE alone, or a key (which `kiro-cli mcp
    // add` takes no header for), gets the entry in its global mcp.json.
    id: "kiro",
    where: (host) =>
      entryOf(kiroSettings(host), ["mcpServers"]) +
      (host.has("kiro-cli") ? host.run("kiro-cli", ["mcp", "list", "global"]).out : ""),
    name: "Kiro",
    found: (host) => host.has("kiro-cli") || existsSync(join(host.home, ".kiro")),
    present: (host) => hasCommented(kiroSettings(host), ["mcpServers"]) || kiroListed(host),
    plan: (host, o) =>
      host.has("kiro-cli") && !o.key
        ? {
            how: "kiro-cli mcp add",
            steps: [
              ["kiro-cli", ["mcp", "add", "--name", NAME, "--url", at(o), "--scope", "global"]],
            ],
          }
        : undefined,
    write: (host, o) =>
      setCommented(kiroSettings(host), ["mcpServers"], { url: at(o), ...keyed(o) }, o),
    file: kiroSettings,
    signIn: "start kiro-cli chat or open Kiro: it opens alexein's sign-in in your browser",
    removal: (host) =>
      kiroListed(host)
        ? {
            how: "kiro-cli mcp remove",
            steps: [["kiro-cli", ["mcp", "remove", "--name", NAME, "--scope", "global"]]],
          }
        : undefined,
    unwrite: (host) => dropCommented(kiroSettings(host), ["mcpServers"]),
  },
  {
    // Zed's settings hold comments: the entry is written into the text, the rest kept as it is.
    id: "zed",
    where: (host) => entryOf(zedSettings(host), ["context_servers"]),
    name: "Zed",
    found: (host) => host.has("zed") || existsSync(dirname(zedSettings(host))),
    present: (host) => hasCommented(zedSettings(host), ["context_servers"]),
    plan: () => undefined,
    write: (host, o) =>
      setCommented(zedSettings(host), ["context_servers"], { url: at(o), ...keyed(o) }, o),
    file: zedSettings,
    signIn: "open Zed's agent panel: Zed asks you to sign in to alexein",
    unwrite: (host) => dropCommented(zedSettings(host), ["context_servers"]),
  },
  {
    id: "cline",
    keyFile: clineSettings,
    where: (host) => entryOf(clineSettings(host), ["mcpServers"]),
    name: "Cline",
    found: (host) => host.has("cline"),
    present: (host) => hasCommented(clineSettings(host), ["mcpServers"]),
    plan: (_host, o) => ({
      how: "cline mcp add",
      steps: [
        [
          "cline",
          [
            "mcp",
            "add",
            NAME,
            at(o),
            "--transport",
            "http",
            ...(o.key ? headerFlags("--header", o.key) : []),
            "--yes",
          ],
        ],
      ],
    }),
    signIn: "run cline mcp, choose alexein and Authorize OAuth",
    removal: () => ({ how: "cline mcp remove", steps: [["cline", ["mcp", "remove", NAME]]] }),
  },
  {
    // Muse Code has no command that adds a server: its settings get the entry, with the
    // `schema_version` they need, and the memory skill goes where it reads skills.
    id: "muse",
    where: (host) => entryOf(museSettings(host), ["mcp_servers"]),
    name: "Muse Code",
    found: (host) => host.has("muse") || existsSync(dirname(museSettings(host))),
    present: (host) => hasCommented(museSettings(host), ["mcp_servers"]),
    plan: () => undefined,
    write: (host, o) =>
      editCommented(
        museSettings(host),
        (text) => {
          const added = setIn(text, ["mcp_servers", NAME], {
            transport: "streamable_http",
            url: at(o),
            ...keyed(o),
          });
          // Its settings need a schema version: the first one, where they have none.
          return "schema_version" in ((readJsonc(text) ?? {}) as object)
            ? added
            : setIn(added, ["schema_version"], 1);
        },
        Boolean(o.key),
      )!,
    file: museSettings,
    install: (host) => {
      placeSkill(host);
      return codexSkill(host);
    },
    installs: () => "Alexein's memory skill in ~/.agents/skills",
    update: () => ({ how: "Alexein's memory skill", steps: [] }),
    login: () => ["muse", ["mcp", "login", NAME]],
    signIn: "run muse mcp login alexein",
    unwrite: (host) => dropCommented(museSettings(host), ["mcp_servers"]),
    uninstall: (host) => dropSkill(host, "muse"),
    uninstalls: "Alexein's memory skill taken out",
  },
  {
    // `amp mcp add` documents neither the file it writes nor a command to take a server out: the
    // entry goes in Amp's user settings, which it documents.
    id: "amp",
    where: (host) => entryOf(ampSettings(host), ["amp.mcpServers"]),
    name: "Amp",
    found: (host) => host.has("amp") || existsSync(dirname(ampSettings(host))),
    present: (host) => hasCommented(ampSettings(host), ["amp.mcpServers"]),
    plan: () => undefined,
    write: (host, o) =>
      setCommented(ampSettings(host), ["amp.mcpServers"], { url: at(o), ...keyed(o) }, o),
    file: ampSettings,
    signIn: "start amp: it opens alexein's sign-in in your browser",
    unwrite: (host) => dropCommented(ampSettings(host), ["amp.mcpServers"]),
  },
  {
    id: "droid",
    where: (host) => host.run("droid", ["mcp", "list"]).out,
    name: "Factory Droid",
    found: (host) => host.has("droid"),
    present: (host) => mentions(host.run("droid", ["mcp", "list"]).out),
    plan: (_host, o) => ({
      how: "droid mcp add",
      steps: [
        [
          "droid",
          [
            "mcp",
            "add",
            NAME,
            at(o),
            "--type",
            "http",
            ...(o.key ? [...headerFlags("--header", o.key), "--no-oauth"] : []),
          ],
        ],
      ],
    }),
    login: () => ["droid", ["mcp", "auth"]],
    signIn: "run droid mcp auth (or /mcp in droid)",
    removal: () => ({ how: "droid mcp remove", steps: [["droid", ["mcp", "remove", NAME]]] }),
  },
  {
    // Kilo documents its settings, not a command that adds a server to them.
    id: "kilo",
    where: (host) => entryOf(kiloSettings(host), ["mcp"]),
    name: "Kilo Code",
    found: (host) => host.has("kilo") || existsSync(join(configHome(host), "kilo")),
    present: (host) => hasCommented(kiloSettings(host), ["mcp"]),
    plan: () => undefined,
    write: (host, o) =>
      setCommented(
        kiloSettings(host),
        ["mcp"],
        // With a key, its own sign-in off: Kilo starts one for a server that offers it.
        {
          type: "remote",
          url: at(o),
          enabled: true,
          ...(o.key ? { oauth: false, ...keyed(o) } : {}),
        },
        o,
      ),
    file: kiloSettings,
    signIn: "start Kilo: it starts alexein's sign-in when it connects",
    unwrite: (host) => dropCommented(kiloSettings(host), ["mcp"]),
  },
  {
    // Junie documents its settings, not a command that adds a server to them.
    id: "junie",
    where: (host) => entryOf(junieSettings(host), ["mcpServers"]),
    name: "Junie",
    found: (host) => host.has("junie") || existsSync(join(host.home, ".junie")),
    present: (host) => hasCommented(junieSettings(host), ["mcpServers"]),
    plan: () => undefined,
    write: (host, o) =>
      setCommented(junieSettings(host), ["mcpServers"], { url: at(o), ...keyed(o) }, o),
    file: junieSettings,
    signIn: "run /mcp in Junie, select alexein and choose Authorize",
    unwrite: (host) => dropCommented(junieSettings(host), ["mcpServers"]),
  },
  {
    id: "qwen",
    keyFile: qwenSettings,
    where: (host) =>
      entryOf(qwenSettings(host), ["mcpServers"]) + host.run("qwen", ["mcp", "list"]).out,
    name: "Qwen Code",
    found: (host) => host.has("qwen"),
    present: (host) =>
      hasCommented(qwenSettings(host), ["mcpServers"]) ||
      mentions(host.run("qwen", ["mcp", "list"]).out),
    plan: (_host, o) => ({
      how: "qwen mcp add",
      steps: [
        [
          "qwen",
          [
            "mcp",
            "add",
            "--scope",
            "user",
            "--transport",
            "http",
            NAME,
            at(o),
            ...(o.key ? headerFlags("--header", o.key) : []),
          ],
        ],
      ],
    }),
    signIn: "open /mcp in Qwen Code and sign in to alexein",
    file: qwenSettings,
    // `qwen mcp remove` documents no scope: the user settings `plan` writes are edited instead.
    unwrite: (host) => dropCommented(qwenSettings(host), ["mcpServers"]),
  },
];

/** A tool's id, for an id or one of its aliases. */
const canonical = (id: string) => CLIENTS.find((c) => c.id === id || c.aliases?.includes(id))?.id;

/** The tool names' column, for the sign-in lines. */
const WIDTH = Math.max(...CLIENTS.map((c) => c.name.length)) + 2;

/** The chat apps, which are added from the app itself. */
const ELSEWHERE = "claude.ai, Claude Desktop and ChatGPT: add Alexein from the app";

/** 0 when every tool asked for was set up or already had Alexein; 1 when any failed. */
export async function connect(
  given: ConnectOptions,
  console: Console,
  host: Host = localHost(),
): Promise<number> {
  // Another server address, for testing against another deployment: the servers alone go to it,
  // as a plugin's server is at Alexein's own address.
  const elsewhere = host.env.ALEXEIN_MCP_URL?.trim();
  if (elsewhere && !usableUrl(elsewhere)) {
    console.fail(
      `ALEXEIN_MCP_URL is not an https address (or http on this computer): ${elsewhere}`,
    );
    return 2;
  }
  const o: ConnectOptions = elsewhere ? { ...given, url: elsewhere, plugins: false } : given;
  const unknown = (o.only ?? []).filter((id) => !canonical(id));
  if (unknown.length) {
    console.fail(
      `no tool called ${unknown.join(", ")}; there is: ${CLIENTS.map((c) => c.id).join(", ")}`,
    );
    return 2;
  }
  const only = o.only?.map(canonical);
  const asked = CLIENTS.filter((c) => !only?.length || only.includes(c.id));
  const found = asked.filter((c) => c.found(host));
  // With ALEXEIN_MCP_URL, Alexein counts as there only where it points at that address: an entry
  // at Alexein's own is moved, not left for a tester to use unknowingly.
  const moved = new Set<string>();
  const has = (c: Client) => {
    if (!c.present(host)) return false;
    if (!o.url || !c.where || c.where(host).includes(o.url)) return true;
    moved.add(c.id);
    return false;
  };
  if (o.json) {
    const present = new Set(found.filter(has).map((c) => c.id));
    const tools = asked.map((c) => ({
      id: c.id,
      name: c.name,
      found: found.includes(c),
      added: found.includes(c) ? present.has(c.id) : null,
    }));
    console.line(JSON.stringify({ tools }, null, 2));
    return 0;
  }
  console.line(`@alexein/cli ${VERSION} - Alexein AI for the AI tools on this computer`);
  if (elsewhere) console.line(`  Servers go to ${elsewhere} (ALEXEIN_MCP_URL), and no plugins.`);
  console.line();
  if (!found.length) {
    console.line("  No AI tools found that connect from here.");
    console.line(`  ${ELSEWHERE}: ${DOCS}`);
    return o.only?.length ? 1 : 0;
  }
  const present = new Set(found.filter(has).map((c) => c.id));
  for (const c of found)
    console.step(
      present.has(c.id) ? "has" : "found",
      moved.has(c.id) ? `${c.name} (alexein at another address)` : c.name,
    );
  for (const c of asked.filter((c) => !found.includes(c))) console.step("missing", c.name);
  console.line();
  if (o.list) return 0;
  if (o.remove)
    return remove(
      found.filter((c) => present.has(c.id) || c.partly?.(host)),
      o,
      console,
      host,
    );

  // Where Alexein is there, what brings it up to date: that runs instead of adding it again.
  const updates = new Map<string, Plan | string>();
  for (const c of found) {
    const update = present.has(c.id) ? c.update?.(host, o) : undefined;
    if (update) updates.set(c.id, update);
  }
  const todo = found.filter((c) => o.force || !present.has(c.id) || updates.has(c.id));
  if (!todo.length) {
    console.line("  Every tool found has Alexein already. --force adds it again.");
    return 0;
  }
  const names = (some: Client[]) => some.map((c) => c.name).join(", ");
  const adding = todo.filter((c) => !updates.has(c.id));
  const updating = todo.filter((c) => typeof updates.get(c.id) === "object");
  const question = [
    adding.length ? `Add Alexein AI to ${names(adding)}` : "",
    updating.length
      ? `${adding.length ? "update it in" : "Update Alexein AI in"} ${names(updating)}`
      : "",
  ]
    .filter(Boolean)
    .join(", and ");
  if (question && !o.dryRun && !(await console.confirm(`${question}?`))) {
    console.line(
      console.interactive
        ? "  Nothing changed."
        : "  Nothing changed: run it at a terminal, or pass --yes.",
    );
    return 1;
  }

  let failed = 0;
  let updated = 0;
  /** Each tool to sign in to, with the options it was in the end added with. */
  const signIns: [Client, ConnectOptions][] = [];
  const steps = (plan: Plan) => {
    for (const [command, args] of plan.steps) {
      const done =
        plan.attach && console.interactive
          ? { code: host.attach(command, args), out: "" }
          : host.run(command, args);
      // A marketplace already added, or a plugin already at its newest, is fine.
      const settled = args.includes("marketplace") || args[1] === "update";
      if (done.code !== 0 && !(settled && /already/i.test(done.out)))
        throw new Error(masked(reason(done.out), o.key) || `${command} ${args[0]} failed`);
    }
  };
  for (const c of todo) {
    const refused = c.refused?.(host);
    if (refused) {
      failed++;
      console.step("skipped", `${c.name}: ${refused}`);
      continue;
    }
    const kept = c.kept?.(host, o);
    if (kept) {
      console.step("skipped", `${c.name}: ${kept}`);
      continue;
    }
    const update = updates.get(c.id);
    if (typeof update === "string") {
      console.step("skipped", `${c.name}: ${update}`);
      continue;
    }
    const plan = update ?? c.plan(host, o);
    if (!plan && !c.write) {
      console.step(
        "skipped",
        `${c.name}: a key goes in its settings by hand - see ${c.keyDocs ?? DOCS}`,
      );
      continue;
    }
    if (o.dryRun) {
      const entry = c.file
        ? `an alexein entry in ${c.file(host).replace(host.home, "~")}`
        : "an entry in its settings";
      const also = c.installs?.(host, o);
      const run = (p: Plan) =>
        p.steps.length
          ? p.steps.map(([cmd, args]) => shown(cmd, args, o.key)).join(" && ")
          : `${p.how} this version ships`;
      const auto = plan?.autoUpdate
        ? `, then auto-update on in ${plan.autoUpdate[0].replace(host.home, "~")}`
        : "";
      const how = plan
        ? `${also ? `${also}, then ` : ""}${run(plan)}${auto}${plan.fallback ? `; if that fails, ${run(plan.fallback)}` : ""}`
        : `${entry}${also ? `, then ${also}` : ""}`;
      console.step("would", `${update ? "update" : "add"} ${c.name}, with ${how}`);
      continue;
    }
    try {
      let how: string;
      let added = o;
      if (plan) {
        c.install?.(host, o);
        try {
          steps(plan);
          how = plan.how;
          if (plan.autoUpdate && autoUpdated(plan.autoUpdate)) how += ", auto-update on";
          // The tool wrote the key itself, in a file others may read.
          const keyFile = o.key ? c.keyFile?.(host) : undefined;
          if (keyFile && existsSync(keyFile)) chmodSync(keyFile, 0o600);
        } catch (error) {
          const why = (error as Error).message;
          if (!plan.fallback) throw new Error(plan.hint ? `${why}; ${plan.hint}` : why);
          // The plugin did not install: the server alone instead, as with --no-plugin.
          try {
            steps(plan.fallback);
          } catch (alone) {
            throw new Error(
              `${(alone as Error).message} (the plugin did not install either: ${why})`,
            );
          }
          how = `${plan.fallback.how}: the plugin did not install (${why})`;
          added = { ...o, plugins: false };
        }
      } else {
        how = c.write!(host, o).replace(host.home, "~");
        c.install?.(host, o);
      }
      if (update) {
        updated++;
        console.step("updated", `${c.name} (${how})`);
      } else {
        console.step("added", `${c.name} (${how})`);
        if (!o.key) signIns.push([c, added]);
      }
    } catch (error) {
      failed++;
      console.step("failed", `${c.name}: ${(error as Error).message}`);
    }
  }
  if (o.dryRun) return 0;

  if (updated) {
    console.line();
    console.line("  Start a new session in each tool updated, so it loads what changed.");
  }
  if (signIns.length) {
    console.line();
    console.line("  Sign in to Alexein from each, and keep Read and save so it can save:");
    for (const [c, added] of signIns) {
      const login = c.login?.(added, host);
      let signIn = typeof c.signIn === "string" ? c.signIn : c.signIn(added);
      if (login && console.interactive && (await console.confirm(`Sign in to ${c.name} now?`))) {
        if (!c.opens) {
          if (host.attach(...login) === 0) {
            console.step("signed in", c.name);
            continue;
          }
        } else {
          // It only starts the sign-in and says how it went: the browser opening, or, where none
          // can open here (SSH, no display), an address to open elsewhere and a code to give back.
          const done = host.run(...login);
          for (const line of done.out.trimEnd().split("\n")) console.line(`  ${line}`.trimEnd());
          if (done.code === 0 && /browser is opening/i.test(done.out))
            console.step("opened", `${c.name}'s sign-in, in your browser`);
          else if (c.signedElsewhere && /open this address/i.test(done.out))
            signIn = c.signedElsewhere;
        }
      }
      console.line(`  ${c.name.padEnd(WIDTH)}${signIn}`);
    }
  }
  console.line();
  console.line(`  ${ELSEWHERE}: ${DOCS}`);
  return failed ? 1 : 0;
}

/**
 * `--remove`: what `connect` added taken out of each tool in `todo`, the ones that have Alexein -
 * the plugin, the `alexein` server, or its settings entry. A server under another name was not
 * added here and is left, with a line saying so. Memory and the tool's sign-in are untouched.
 */
async function remove(
  todo: Client[],
  o: ConnectOptions,
  console: Console,
  host: Host,
): Promise<number> {
  if (!todo.length) {
    console.line("  No tool found has Alexein: nothing to take out.");
    return 0;
  }
  const names = todo.map((c) => c.name).join(", ");
  if (!o.dryRun && !(await console.confirm(`Take Alexein AI out of ${names}?`))) {
    console.line(
      console.interactive
        ? "  Nothing changed."
        : "  Nothing changed: run it at a terminal, or pass --yes.",
    );
    return 1;
  }
  const byHand = (c: Client) =>
    console.step("skipped", `${c.name}: take Alexein out in its own settings`);
  let failed = 0;
  for (const c of todo) {
    try {
      const plan = c.removal?.(host);
      if (!plan && !c.unwrite && !c.uninstall) {
        byHand(c);
        continue;
      }
      if (o.dryRun) {
        console.step(
          "would",
          `remove ${c.name}, with ${[
            plan && plan.steps.map(([cmd, args]) => shown(cmd, args)).join(" && "),
            !plan &&
              c.unwrite &&
              `its alexein entry taken out of ${c.file ? c.file(host).replace(host.home, "~") : "its settings"}`,
            c.uninstalls,
          ]
            .filter(Boolean)
            .join(" and ")}`,
        );
        continue;
      }
      let how: string | undefined;
      if (plan) {
        for (const [command, args] of plan.steps) {
          const done = host.run(command, args);
          if (done.code !== 0)
            throw new Error(masked(reason(done.out), o.key) || `${command} ${args[0]} failed`);
        }
        how = plan.how;
      } else if (c.unwrite) how = c.unwrite(host)?.replace(host.home, "~");
      const hooks = c.uninstall?.(host)?.split(host.home).join("~");
      if (hooks) how = how ? `${how}, ${hooks}` : hooks;
      const left = c.leaves?.(host);
      if (how !== undefined) console.step("removed", `${c.name} (${how})`);
      if (left) console.step("skipped", `${c.name}: ${left}`);
      else if (how === undefined) byHand(c);
    } catch (error) {
      failed++;
      console.step("failed", `${c.name}: ${(error as Error).message}`);
    }
  }
  if (o.dryRun) return 0;
  console.line();
  console.line(
    "  Your memory is as it was. To end a tool's sign-in too, disconnect it in My memory.",
  );
  return failed ? 1 : 0;
}

/** Why a command failed, from what it printed: the first line that names an error (git's
 *  `fatal: unable to access ...`, not the advice after it), else its last line. */
function reason(out: string): string {
  const lines = out
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  return lines.find((line) => /\b(fatal|error|failed|unable)\b/i.test(line)) ?? lines.at(-1) ?? "";
}

/** An Alexein key's shape: `ax_` or `tm_`, then exactly 43 characters, one a capital or a digit. */
const KEY = /^(?:ax|tm)_(?=[A-Za-z0-9_-]{0,42}[A-Z0-9])[A-Za-z0-9_-]{43}$/;

/** `text` with the key masked: to its prefix (`ax_***`, `tm_***`) when it has a key's shape, else
 *  to `***`. What a command printed goes through it too: a tool may repeat its arguments. */
function masked(text: string, key?: string): string {
  return key ? text.replaceAll(key, KEY.test(key) ? `${key.slice(0, 3)}***` : "***") : text;
}

/** A command as it would be typed, with the key masked. */
function shown(command: string, args: string[], key?: string): string {
  const typed = args.map((a) => masked(a, key));
  return [command, ...typed.map((a) => (/[\s"{}]/.test(a) ? `'${a}'` : a))].join(" ");
}
