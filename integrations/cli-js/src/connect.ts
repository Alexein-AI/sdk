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
export const NAME = "alexein";
const DOCS = "https://docs.alexein.ai/mcp";

export interface Host {
  home: string;
  platform: NodeJS.Platform;
  env: NodeJS.ProcessEnv;
  has(command: string): boolean;
  run(command: string, args: string[]): { code: number; out: string };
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

function spawned(command: string, args: string[]): [string, string[], boolean] {
  if (process.platform !== "win32") return [command, args, false];
  const file = which(command, process.env, "win32") ?? command;
  return windowsCommand(file, args, process.env.ComSpec);
}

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
  remove?: boolean;
  json?: boolean;
  url?: string;
}

const at = (o: ConnectOptions) => o.url ?? URL;

interface Plan {
  how: string;
  steps: [string, string[]][];
  attach?: boolean;
  fallback?: Plan;
  hint?: string;
  autoUpdate?: [file: string, marketplace: string];
}

const NO_PLUGIN = "run connect again with --no-plugin to add the server alone";

interface Client {
  id: string;
  name: string;
  aliases?: string[];
  found(host: Host): boolean;
  present(host: Host): boolean;
  partly?(host: Host): boolean;
  refused?(host: Host): string | undefined;
  kept?(host: Host, o: ConnectOptions): string | undefined;
  leaves?(host: Host): string | undefined;
  where?(host: Host): string;
  keyFile?(host: Host): string;
  keyDocs?: string;
  plan(host: Host, o: ConnectOptions): Plan | undefined;
  update?(host: Host, o: ConnectOptions): Plan | string | undefined;
  write?(host: Host, o: ConnectOptions): string;
  file?(host: Host): string;
  install?(host: Host, o: ConnectOptions): string | undefined;
  installs?(host: Host, o: ConnectOptions): string | undefined;
  uninstall?(host: Host): string | undefined;
  uninstalls?: string;
  removal?(host: Host): Plan | undefined;
  unwrite?(host: Host): string | undefined;
  login?(o: ConnectOptions, host: Host): [string, string[]] | undefined;
  opens?: boolean;
  signedElsewhere?: string;
  signIn: string | ((o: ConnectOptions) => string);
}

const headers = (key: string) => ({ Authorization: `Bearer ${key}`, "X-Alexein-User": "me" });
const headerFlags = (flag: string, key: string) =>
  Object.entries(headers(key)).flatMap(([k, v]) => [flag, `${k}: ${v}`]);
const mentions = (out: string) => /\balexein(-ai)?\b/i.test(out);
const commands = (steps: [string, string[]][]) =>
  steps.map(([command, args]) => [command, ...args.slice(0, 2)].join(" ")).join(", ");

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

function readSettings(path: string): Record<string, unknown> | undefined {
  if (!existsSync(path)) return {};
  return asSettings(readFileSync(path, "utf8"));
}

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

function keepCopy(path: string) {
  if (!existsSync(`${path}.bak`)) copyFileSync(path, `${path}.bak`);
}

const LOCK_WAIT = 10_000;
const LOCK_STALE = 30_000;

const pause = (ms: number) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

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
    } catch {}
    if (Date.now() > until) throw new Error(`${path} is being changed by another run; try again`);
    pause(20);
  }
  try {
    return work();
  } finally {
    rmSync(lock, { force: true });
  }
}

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
    if (!fresh) chmodSync(temp, mode);
    renameSync(temp, path);
  } catch (error) {
    rmSync(temp, { force: true });
    throw error;
  }
}

interface Kept {
  secret?: boolean;
  copy?: boolean;
}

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
const claudeSettings = (host: Host) =>
  join(host.env.CLAUDE_CONFIG_DIR || join(host.home, ".claude"), "settings.json");
const copilotSettings = (host: Host) =>
  join(host.env.COPILOT_HOME || join(host.home, ".copilot"), "settings.json");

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
    return false;
  }
}

export const SHIPPED_SCRIPT = fileURLToPath(
  new globalThis.URL("../hooks/alexein_hooks.mjs", import.meta.url),
);
export const hooksScript = (host: Host) =>
  join(host.home, ".alexein", "hooks", "alexein_hooks.mjs");
const codexHooks = (host: Host) =>
  join(host.env.CODEX_HOME || join(host.home, ".codex"), "hooks.json");

export const SHIPPED_SKILL = fileURLToPath(
  new globalThis.URL("../hooks/memory-skill.md", import.meta.url),
);
const SKILL_NAME = "alexein-memory";
export const codexSkill = (host: Host) =>
  join(host.home, ".agents", "skills", SKILL_NAME, "SKILL.md");
const skillText = () =>
  readFileSync(SHIPPED_SKILL, "utf8").replace(/^---\n/, `---\nname: ${SKILL_NAME}\n`);
const oursSkill = (text: string) =>
  text.startsWith(`---\nname: ${SKILL_NAME}\n`) &&
  text.includes("Alexein is this person's own memory");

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

const CODEX_EVENTS: [string, string, string | undefined, number][] = [
  ["SessionStart", "session-start", "startup|resume|clear|compact", 10],
  ["UserPromptSubmit", "prompt", undefined, 10],
  ["PostToolUse", "tool", undefined, 10],
  ["Stop", "stop", undefined, 10],
  ["PreCompact", "flush", undefined, 10],
  ["SessionEnd", "flush", undefined, 2],
];
const ours = (command: unknown) =>
  typeof command === "string" && /alexein_hooks\.mjs"? run codex /.test(command);

interface HookGroup {
  matcher?: string;
  hooks?: { command?: unknown }[];
}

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

const holdsOurs = (settings: Record<string, unknown>) =>
  Object.values((settings.hooks ?? {}) as Record<string, unknown>)
    .flat()
    .some((group) => ((group as HookGroup)?.hooks ?? []).some((h) => ours(h.command)));

function placeScript(host: Host): string {
  const target = hooksScript(host);
  const shipped = readFileSync(SHIPPED_SCRIPT, "utf8");
  mkdirSync(dirname(target), { recursive: true, mode: 0o700 });
  update(target, () => shipped, { copy: false });
  return target;
}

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

interface CodexHas {
  plugin: boolean;
  server: boolean;
  hooks: boolean;
}

function codexHas(host: Host): CodexHas {
  const listed = host.run("codex", ["mcp", "list"]).out;
  return {
    plugin: /^\s*(?:\S*[:@/])?alexein-ai(\s|$)/m.test(listed),
    server: /^\s*alexein(\s|$)/m.test(listed),
    hooks: hasCodexHooks(host),
  };
}

const codexConnected = (has: CodexHas) => has.server || has.hooks;

const CODEX_PLUGIN =
  "has the Alexein AI plugin, which connect adds nothing beside (connect codex --remove takes out what connect added before, and keeps the plugin)";

const opencodeSettings = (host: Host) =>
  join(host.env.XDG_CONFIG_HOME || join(host.home, ".config"), "opencode", "opencode.json");

const dropOpencodeServer = (host: Host) =>
  dropCommented(opencodeSettings(host), ["mcp", "servers"]) ??
  dropCommented(opencodeSettings(host), ["mcp"]);

const OPENCODE_PLUGIN = "@alexein/opencode";
const OPENCLAW_PLUGIN = "npm:@alexein/openclaw";
const GROK_PLUGIN = "Alexein-AI/claude-plugins#plugins/alexein";
const withPlugin = (o: ConnectOptions) => o.plugins && !o.key;

const opencodeHasServer = (host: Host) =>
  NAME in commentedServers(opencodeSettings(host), ["mcp", "servers"]) ||
  NAME in commentedServers(opencodeSettings(host), ["mcp"]);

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

const openclawPlugin = (host: Host) =>
  host.run("openclaw", ["plugins", "inspect", NAME]).code === 0;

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

const setCommented = (
  path: string,
  field: string[],
  entry: Record<string, unknown>,
  o: ConnectOptions,
) => editCommented(path, (text) => setIn(text, [...field, NAME], entry), Boolean(o.key))!;

const entryOf = (path: string, field: string[]) =>
  JSON.stringify(commentedServers(path, field)[NAME] ?? "");

const dropCommented = (path: string, field: string[]) =>
  existsSync(path) ? editCommented(path, (text) => dropIn(text, [...field, NAME])) : undefined;

const configHome = (host: Host) => host.env.XDG_CONFIG_HOME || join(host.home, ".config");

function zedSettings(host: Host): string {
  if (host.platform === "win32")
    return join(host.env.APPDATA ?? join(host.home, "AppData", "Roaming"), "Zed", "settings.json");
  const base = host.platform === "linux" ? configHome(host) : join(host.home, ".config");
  return join(base, "zed", "settings.json");
}

const museSettings = (host: Host) => join(configHome(host), "muse", "settings.json");
const ampSettings = (host: Host) => join(host.home, ".config", "amp", "settings.json");
const kiroSettings = (host: Host) => join(host.home, ".kiro", "settings", "mcp.json");
const junieSettings = (host: Host) => join(host.home, ".junie", "mcp", "mcp.json");
const qwenSettings = (host: Host) => join(host.home, ".qwen", "settings.json");
const clineSettings = (host: Host) =>
  host.env.CLINE_MCP_SETTINGS_PATH ||
  join(host.home, ".cline", "data", "settings", "cline_mcp_settings.json");

function kiloSettings(host: Host): string {
  const dir = join(configHome(host), "kilo");
  const jsonc = join(dir, "kilo.jsonc");
  return !existsSync(jsonc) && existsSync(join(dir, "kilo.json")) ? join(dir, "kilo.json") : jsonc;
}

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
    login: (o) => (o.plugins && !o.key ? undefined : ["claude", ["mcp", "login", NAME]]),
    signIn: (o) =>
      o.plugins && !o.key
        ? "start a new session: its first start opens the sign-in (or run /alexein:sign-in)"
        : "run /mcp in Claude Code and sign in",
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
      if (o.url && !host.env.ALEXEIN_API_URL)
        return "its hooks need ALEXEIN_API_URL (and ALEXEIN_CONSOLE_URL) beside ALEXEIN_MCP_URL";
      return undefined;
    },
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
    update: (host, o) =>
      withPlugin(o) && mentions(host.run("agy", ["plugin", "list"]).out)
        ? "its CLI has no command that updates a plugin: run agy plugin uninstall alexein-ai, then connect again"
        : undefined,
    signIn: "open /plugin in Antigravity, expand alexein-ai and choose Sign in",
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
    unwrite: (host) => dropOpencodeServer(host),
  },
  {
    id: "openclaw",
    where: (host) => host.run("openclaw", ["mcp", "list"]).out,
    name: "OpenClaw",
    found: (host) => host.has("openclaw"),
    present: (host) => openclawPlugin(host) || mentions(host.run("openclaw", ["mcp", "list"]).out),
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
    id: "grok",
    where: (host) => host.run("grok", ["mcp", "list"]).out,
    name: "Grok Build terminal",
    found: (host) => host.has("grok"),
    present: (host) =>
      mentions(host.run("grok", ["plugin", "list"]).out) ||
      mentions(host.run("grok", ["mcp", "list"]).out),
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
    unwrite: (host) => dropCommented(qwenSettings(host), ["mcpServers"]),
  },
];

const canonical = (id: string) => CLIENTS.find((c) => c.id === id || c.aliases?.includes(id))?.id;

const WIDTH = Math.max(...CLIENTS.map((c) => c.name.length)) + 2;

const ELSEWHERE = "claude.ai, Claude Desktop and ChatGPT: add Alexein from the app";

export async function connect(
  given: ConnectOptions,
  console: Console,
  host: Host = localHost(),
): Promise<number> {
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
  const signIns: [Client, ConnectOptions][] = [];
  const steps = (plan: Plan) => {
    for (const [command, args] of plan.steps) {
      const done =
        plan.attach && console.interactive
          ? { code: host.attach(command, args), out: "" }
          : host.run(command, args);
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
          const keyFile = o.key ? c.keyFile?.(host) : undefined;
          if (keyFile && existsSync(keyFile)) chmodSync(keyFile, 0o600);
        } catch (error) {
          const why = (error as Error).message;
          if (!plan.fallback) throw new Error(plan.hint ? `${why}; ${plan.hint}` : why);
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

function reason(out: string): string {
  const lines = out
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  return lines.find((line) => /\b(fatal|error|failed|unable)\b/i.test(line)) ?? lines.at(-1) ?? "";
}

const KEY = /^(?:ax|tm)_(?=[A-Za-z0-9_-]{0,42}[A-Z0-9])[A-Za-z0-9_-]{43}$/;

function masked(text: string, key?: string): string {
  return key ? text.replaceAll(key, KEY.test(key) ? `${key.slice(0, 3)}***` : "***") : text;
}

function shown(command: string, args: string[], key?: string): string {
  const typed = args.map((a) => masked(a, key));
  return [command, ...typed.map((a) => (/[\s"{}]/.test(a) ? `'${a}'` : a))].join(" ");
}
