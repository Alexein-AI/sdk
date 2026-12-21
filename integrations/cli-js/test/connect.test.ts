/** `connect`: which tools it finds, what it runs or writes for each, and what it leaves alone. */

import {
  chmodSync,
  existsSync,
  linkSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import {
  codexSkill,
  connect,
  hooksScript,
  NAME,
  SHIPPED_SCRIPT,
  SHIPPED_SKILL,
  URL,
  which,
  windowsCommand,
  type ConnectOptions,
  type Host,
} from "../src/connect.js";
import { Console } from "../src/ui.js";

const homes: string[] = [];
afterEach(() => homes.splice(0).forEach((home) => rmSync(home, { recursive: true, force: true })));

/** A computer with `commands` on PATH, each answering `list` with `listed`, over a scratch home. */
class Computer implements Host {
  readonly home = mkdtempSync(join(tmpdir(), "home-"));
  platform: NodeJS.Platform = "linux";
  env: NodeJS.ProcessEnv = {};
  readonly ran: string[] = [];
  readonly attached: string[] = [];
  failing = new Set<string>();

  constructor(
    readonly commands: string[],
    readonly listed: Record<string, string> = {},
  ) {
    homes.push(this.home);
  }

  has(command: string): boolean {
    return this.commands.includes(command);
  }

  run(command: string, args: string[]) {
    const line = [command, ...args].join(" ");
    const reading = ["list", "get", "inspect"].includes(args[1] ?? "") || args[0] === "--version";
    if (!reading) this.ran.push(line);
    if (reading) {
      const out = this.listed[`${command} ${args[0]}`] ?? "";
      return { code: ["get", "inspect"].includes(args[1] ?? "") && !out ? 1 : 0, out };
    }
    // A command fails by its name, or by the start of its line: `opencode plugin`.
    const fails = [...this.failing].some((f) => f === command || line.startsWith(`${f} `));
    return fails
      ? { code: 1, out: "something went wrong\nError: not signed in" }
      : { code: 0, out: "" };
  }

  attach(command: string, args: string[]): number {
    const line = [command, ...args].join(" ");
    this.attached.push(line);
    return [...this.failing].some((f) => line.startsWith(`${f} `)) ? 1 : 0;
  }

  file(path: string, text: string): this {
    mkdirSync(dirname(join(this.home, path)), { recursive: true });
    writeFileSync(join(this.home, path), text);
    return this;
  }

  json(path: string): Record<string, any> {
    return JSON.parse(readFileSync(join(this.home, path), "utf8"));
  }

  text(path: string): string {
    return readFileSync(join(this.home, path), "utf8");
  }
}

/** A computer whose failing commands print the line they were run with, as some tools do. */
class Echoing extends Computer {
  override run(command: string, args: string[]) {
    const done = super.run(command, args);
    return done.code ? { code: 1, out: `error: ${[command, ...args].join(" ")}` } : done;
  }
}

const OPTIONS: ConnectOptions = {
  plugins: true,
  force: false,
  list: false,
  dryRun: false,
};

async function run(computer: Computer, o: Partial<ConnectOptions> = {}, answers: string[] = []) {
  const console = new Console({
    interactive: answers.length > 0,
    yes: !answers.length,
    answers,
    out: () => {},
  });
  const code = await connect({ ...OPTIONS, ...o }, console, computer);
  return { code, said: console.said.join("\n") };
}

describe("connect", () => {
  it("installs the plugin where a tool has one, and the server where it has not", async () => {
    const computer = new Computer(["claude", "copilot", "codex", "gemini", "code"]);
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "claude plugin marketplace add Alexein-AI/claude-plugins",
      "claude plugin install alexein@alexein",
      `code --add-mcp {"name":"${NAME}","type":"http","url":"${URL}"}`,
      "copilot plugin marketplace add Alexein-AI/copilot-plugin",
      "copilot plugin install alexein-ai@alexein-ai",
      `codex mcp add ${NAME} -- node ${hooksScript(computer)} run codex mcp`,
      `gemini mcp add --transport http --scope user ${NAME} ${URL}`,
    ]);
    expect(said).toContain("added    Claude Code (the Alexein AI plugin)");
    expect(said).toMatch(/Codex\s+run \/hooks in Codex and trust Alexein's hooks/);
    expect(said).toContain("claude.ai, Claude Desktop and ChatGPT");
  });

  it("adds the server alone with --no-plugin", async () => {
    const computer = new Computer(["claude", "copilot", "agy"]);
    await run(computer, { plugins: false });
    expect(computer.ran).toEqual([
      `claude mcp add --transport http --scope user ${NAME} ${URL}`,
      `copilot mcp add --transport http ${NAME} ${URL}`,
      `agy mcp add ${NAME} ${URL}`,
    ]);
  });

  it("leaves a tool that has Alexein already, unless --force", async () => {
    const computer = new Computer(["copilot", "gemini"], {
      "copilot mcp": "User servers:\n  alexein (http)",
    });
    const { said } = await run(computer);
    expect(said).toMatch(/has\s+GitHub Copilot CLI/);
    expect(computer.ran).toEqual([`gemini mcp add --transport http --scope user ${NAME} ${URL}`]);

    const again = new Computer(["copilot"], { "copilot mcp": "alexein-ai (http)" });
    await run(again, { force: true, plugins: false });
    expect(again.ran).toEqual([`copilot mcp add --transport http ${NAME} ${URL}`]);
  });

  it("merges into Cursor's mcp.json, keeping its other servers and a copy", async () => {
    const computer = new Computer([]).file(
      ".cursor/mcp.json",
      JSON.stringify({ mcpServers: { other: { url: "https://x.test/mcp" } }, theme: "dark" }),
    );
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(computer.json(".cursor/mcp.json")).toEqual({
      mcpServers: { other: { url: "https://x.test/mcp" }, [NAME]: { url: URL } },
      theme: "dark",
    });
    expect(existsSync(join(computer.home, ".cursor/mcp.json.bak"))).toBe(true);
    expect(said).toContain("added    Grok Build (~/.cursor/mcp.json)");

    // Again: the copy kept is still the file as the person had it, not this run's.
    const first = readFileSync(join(computer.home, ".cursor/mcp.json.bak"), "utf8");
    await run(computer, { force: true });
    expect(readFileSync(join(computer.home, ".cursor/mcp.json.bak"), "utf8")).toBe(first);
  });

  it("does not touch a settings file that is not JSON", async () => {
    const computer = new Computer([]).file(".cursor/mcp.json", "{ not json");
    const { code, said } = await run(computer);
    expect(code).toBe(1);
    expect(readFileSync(join(computer.home, ".cursor/mcp.json"), "utf8")).toBe("{ not json");
    expect(said).toMatch(
      /failed\s+Grok Build: .*mcp\.json: not JSON at character \d+; change it by hand/,
    );
  });

  it("writes Devin Desktop's file when its CLI is not installed", async () => {
    const computer = new Computer([]).file(".config/devin/mcp_config.json", "{}");
    await run(computer);
    expect(computer.json(".config/devin/mcp_config.json").mcpServers[NAME]).toEqual({
      url: URL,
      transport: "http",
    });
  });

  it("takes Claude Code's server out first when --force gives it a new key", async () => {
    const computer = new Computer(["claude"], {
      "claude mcp": "alexein:\n  Scope: User config (available in all your projects)",
    });
    await run(computer, { key: "tm_new", force: true });
    expect(computer.ran).toEqual([
      `claude mcp remove --scope user ${NAME}`,
      `claude mcp add --transport http --scope user ${NAME} ${URL} --header Authorization: Bearer tm_new --header X-Alexein-User: me`,
    ]);
  });

  it("puts Copilot's headers after its name and address", async () => {
    // Copilot's --header, like Claude Code's, takes every value after it.
    const computer = new Computer(["copilot"]);
    await run(computer, { key: "tm_secret" });
    expect(computer.ran).toEqual([
      `copilot mcp add --transport http ${NAME} ${URL} --header Authorization: Bearer tm_secret --header X-Alexein-User: me`,
    ]);
  });

  it("sends a key in headers with --key, installs no plugin, and skips Codex", async () => {
    const computer = new Computer(["claude", "codex"]).file(".cursor/mcp.json", "{}");
    const { said } = await run(computer, { key: "tm_secret" });
    expect(computer.ran).toEqual([
      `claude mcp add --transport http --scope user ${NAME} ${URL} --header Authorization: Bearer tm_secret --header X-Alexein-User: me`,
    ]);
    expect(computer.json(".cursor/mcp.json").mcpServers[NAME].headers).toEqual({
      Authorization: "Bearer tm_secret",
      "X-Alexein-User": "me",
    });
    expect(said).toContain("skipped  Codex");
    expect(said).toContain(
      "see https://docs.alexein.ai/mcp/codex#with-a-personal-key-for-scripts-and-ci",
    );
    expect(said).not.toContain("tm_secret");
  });

  it("changes nothing with --dry-run or --list, and masks the key", async () => {
    const computer = new Computer(["gemini"]).file(".cursor/mcp.json", "{}");
    const { said } = await run(computer, {
      dryRun: true,
      key: "ax_8o8FLLeZz8h4gp4qJ0ByijxWsa8RdFAXdrXgUCGGgdM",
    });
    expect(computer.ran).toEqual([]);
    expect(computer.json(".cursor/mcp.json")).toEqual({});
    expect(said).toMatch(/would\s+add/);
    expect(said).toContain("ax_***");
    expect(said).not.toContain("8o8FLLeZ");

    const listing = await run(computer, { list: true });
    expect(computer.ran).toEqual([]);
    expect(listing.said).toMatch(/found\s+Gemini CLI/);
  });

  it("runs only the tools named with --only, and refuses a name it does not know", async () => {
    const computer = new Computer(["claude", "gemini"]);
    await run(computer, { only: ["gemini"] });
    expect(computer.ran).toEqual([`gemini mcp add --transport http --scope user ${NAME} ${URL}`]);
    expect((await run(computer, { only: ["emacs"] })).code).toBe(2);
  });

  it("says what failed and goes on to the next tool", async () => {
    const computer = new Computer(["claude", "gemini"]);
    computer.failing.add("claude");
    const { code, said } = await run(computer);
    expect(code).toBe(1);
    expect(said).toContain("failed   Claude Code: Error: not signed in");
    expect(said).toContain("added    Gemini CLI");
  });

  it("asks before adding, and offers a sign-in where the tool has one", async () => {
    const computer = new Computer(["codex"]);
    const { code } = await run(computer, {}, ["y", "y"]);
    expect(code).toBe(0);
    expect(computer.ran.at(-1)).toBe(`node ${hooksScript(computer)} run codex sign-in`);

    const declined = new Computer(["codex"]);
    const { said } = await run(declined, {}, ["n"]);
    expect(declined.ran).toEqual([]);
    expect(said).toContain("Nothing changed.");
  });

  it("leaves the plugins' sign-in to the plugin, and signs in a bare server", async () => {
    const computer = new Computer(["claude", "copilot"]);
    const { said } = await run(computer, {}, ["y"]);
    expect(computer.attached).toEqual([]);
    expect(said).toMatch(
      /Claude Code\s+start a new session: its first start opens the sign-in \(or run \/alexein:sign-in\)/,
    );
    expect(said).toMatch(/GitHub Copilot CLI\s+start copilot: the sign-in opens once/);
    expect(said).not.toContain("plugin:alexein:alexein");

    const bare = new Computer(["claude", "copilot"]);
    const plain = await run(bare, { plugins: false }, ["y", "y"]);
    expect(bare.attached).toEqual([`claude mcp login ${NAME}`]);
    expect(plain.said).toMatch(/GitHub Copilot CLI\s+run \/mcp in copilot and authenticate/);
  });

  it("takes out what it added with --remove: the plugin, the user server, the entries", async () => {
    const other = { url: "https://x.test/mcp" };
    const computer = new Computer(["claude", "code"], {
      "claude plugin": "alexein@alexein  enabled",
      "claude mcp": "alexein:\n  Scope: User config",
    })
      .file(".cursor/mcp.json", JSON.stringify({ mcpServers: { [NAME]: { url: URL }, other } }))
      .file(".config/Code/User/mcp.json", JSON.stringify({ servers: { [NAME]: { url: URL } } }));
    const { code, said } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "claude plugin uninstall alexein@alexein",
      `claude mcp remove --scope user ${NAME}`,
    ]);
    expect(computer.json(".cursor/mcp.json")).toEqual({ mcpServers: { other } });
    expect(existsSync(join(computer.home, ".cursor/mcp.json.bak"))).toBe(true);
    expect(computer.json(".config/Code/User/mcp.json")).toEqual({});
    expect(said).toContain("removed  Claude Code (claude plugin uninstall, claude mcp remove)");
    expect(said).toContain("removed  Grok Build (~/.cursor/mcp.json)");
    expect(said).toContain("disconnect it in My memory");
  });

  it("takes Alexein out of the other tools with their own commands, at the scope it added it", async () => {
    const computer = new Computer(["copilot", "codex", "gemini", "agy", "devin"], {
      "copilot plugin": "alexein-ai@alexein-ai",
      "copilot mcp": "alexein-ai (plugin)",
      "codex mcp": "alexein  https://api.alexein.ai/v1/mcp",
      "gemini mcp": "alexein (http)",
      "agy plugin": "alexein-ai",
    }).file(
      ".config/devin/mcp_config.json",
      JSON.stringify({ mcpServers: { [NAME]: { url: URL } } }),
    );
    const { code } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "copilot plugin uninstall alexein-ai@alexein-ai",
      `codex mcp remove ${NAME}`,
      `gemini mcp remove --scope user ${NAME}`,
      "agy plugin uninstall alexein-ai",
      `devin mcp remove -s user ${NAME}`,
    ]);

    const servers = new Computer(["copilot", "agy"], {
      "copilot mcp": "alexein (http)",
      "agy mcp": "alexein",
    }).file(
      ".config/devin/mcp_config.json",
      JSON.stringify({ mcpServers: { [NAME]: { url: URL } } }),
    );
    const { said } = await run(servers, { remove: true });
    expect(servers.ran).toEqual([`copilot mcp remove ${NAME}`]);
    expect(said).toContain("skipped  Antigravity: take Alexein out in its own settings");
    expect(servers.json(".config/devin/mcp_config.json")).toEqual({});
  });

  it("leaves a server it did not add, under another name, and says so", async () => {
    const theirs = JSON.stringify({ mcpServers: { "alexein-ai": { url: URL } } });
    const computer = new Computer([]).file(".cursor/mcp.json", theirs);
    const { code, said } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(readFileSync(join(computer.home, ".cursor/mcp.json"), "utf8")).toBe(theirs);
    expect(said).toContain("skipped  Grok Build: take Alexein out in its own settings");
  });

  it("changes nothing with --remove --dry-run, and has nothing to take from a tool without it", async () => {
    const computer = new Computer(["claude"], { "claude mcp": "alexein:" }).file(
      ".cursor/mcp.json",
      JSON.stringify({ mcpServers: { [NAME]: { url: URL } } }),
    );
    const { said } = await run(computer, { remove: true, dryRun: true });
    expect(computer.ran).toEqual([]);
    expect(computer.json(".cursor/mcp.json").mcpServers[NAME]).toEqual({ url: URL });
    expect(said).toMatch(/would\s+remove Claude Code, with claude mcp remove --scope user alexein/);
    expect(said).toMatch(/would\s+remove Grok Build/);

    const bare = new Computer(["gemini"]);
    const nothing = await run(bare, { remove: true });
    expect(nothing.code).toBe(0);
    expect(bare.ran).toEqual([]);
    expect(nothing.said).toContain("nothing to take out");
  });

  it("asks before taking anything out", async () => {
    const computer = new Computer(["claude"], { "claude mcp": "alexein:" });
    const { code, said } = await run(computer, { remove: true }, ["n"]);
    expect(code).toBe(1);
    expect(computer.ran).toEqual([]);
    expect(said).toContain("Take Alexein AI out of Claude Code?");
  });

  it("lists the tools as JSON with --list --json, and runs nothing", async () => {
    const computer = new Computer(["claude"], { "claude mcp": "alexein:" });
    const { code, said } = await run(computer, {
      list: true,
      json: true,
      only: ["claude-code", "gemini-cli"],
    });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([]);
    expect(JSON.parse(said)).toEqual({
      tools: [
        { id: "claude-code", name: "Claude Code", found: true, added: true },
        { id: "gemini-cli", name: "Gemini CLI", found: false, added: null },
      ],
    });
  });

  it("takes gemini as Gemini CLI's older id", async () => {
    const computer = new Computer(["claude", "gemini"]);
    await run(computer, { only: ["gemini"] });
    expect(computer.ran).toEqual([`gemini mcp add --transport http --scope user ${NAME} ${URL}`]);
    const listed = await run(computer, { list: true, json: true, only: ["gemini"] });
    expect(JSON.parse(listed.said).tools.map((t: { id: string }) => t.id)).toEqual(["gemini-cli"]);
  });

  it("says where Cursor, now Grok Build's desktop app, signs in", async () => {
    const computer = new Computer([]).file(".cursor/mcp.json", "{}");
    const { said } = await run(computer, {}, ["y"]);
    expect(said).toMatch(/Grok Build\s+open Customize in the sidebar and sign in to alexein there/);
  });

  it("gives Codex Alexein's hooks and their script, keeping its other hooks", async () => {
    const theirs = { type: "command", command: "python3 ~/.codex/hooks/lint.py" };
    const computer = new Computer(["codex"]).file(
      ".codex/hooks.json",
      JSON.stringify({
        description: "mine",
        hooks: { Stop: [{ hooks: [theirs] }], PostToolUse: [{ matcher: "Bash", hooks: [theirs] }] },
      }),
    );
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    const script = hooksScript(computer);
    expect(readFileSync(script, "utf8")).toBe(readFileSync(SHIPPED_SCRIPT, "utf8"));
    const written = computer.json(".codex/hooks.json");
    expect(written.description).toBe("mine");
    expect(Object.keys(written.hooks)).toEqual([
      "Stop",
      "PostToolUse",
      "SessionStart",
      "UserPromptSubmit",
      "PreCompact",
      "SessionEnd",
    ]);
    expect(written.hooks.SessionStart).toEqual([
      {
        matcher: "startup|resume|clear|compact",
        hooks: [
          { type: "command", command: `node "${script}" run codex session-start`, timeout: 10 },
        ],
      },
    ]);
    expect(written.hooks.Stop).toEqual([
      { hooks: [theirs] },
      { hooks: [{ type: "command", command: `node "${script}" run codex stop`, timeout: 10 }] },
    ]);
    expect(written.hooks.PostToolUse[0]).toEqual({ matcher: "Bash", hooks: [theirs] });
    expect(written.hooks.UserPromptSubmit[0].hooks[0].command).toBe(
      `node "${script}" run codex prompt`,
    );
    expect(written.hooks.SessionEnd[0].hooks[0].command).toBe(`node "${script}" run codex flush`);
    // Codex allows SessionEnd at most 3 seconds.
    expect(written.hooks.SessionEnd[0].hooks[0].timeout).toBe(2);
    expect(existsSync(join(computer.home, ".codex/hooks.json.bak"))).toBe(true);
    expect(computer.ran).toEqual([`codex mcp add ${NAME} -- node ${script} run codex mcp`]);
    expect(said).toContain("added    Codex (Alexein's hooks and codex mcp add)");

    // Again, with --force: the same hooks once, not twice, and the script as shipped.
    writeFileSync(script, "old");
    await run(computer, { force: true });
    const again = computer.json(".codex/hooks.json");
    expect(again.hooks.SessionStart).toHaveLength(1);
    expect(again.hooks.Stop).toHaveLength(2);
    expect(readFileSync(script, "utf8")).toBe(readFileSync(SHIPPED_SCRIPT, "utf8"));
  });

  it("gives Codex the memory skill, named as Codex needs, and keeps a skill of the person's own", async () => {
    const computer = new Computer(["codex"]);
    await run(computer);
    const skill = readFileSync(codexSkill(computer), "utf8");
    expect(codexSkill(computer)).toBe(
      join(computer.home, ".agents", "skills", "alexein-memory", "SKILL.md"),
    );
    expect(skill).toBe(
      readFileSync(SHIPPED_SKILL, "utf8").replace(/^---\n/, "---\nname: alexein-memory\n"),
    );
    expect(skill).toMatch(/^---\nname: alexein-memory\ndescription: /);

    // An older copy is replaced; a skill of their own under that name is left as it is.
    writeFileSync(codexSkill(computer), skill.replace("Save as you go", "Save"));
    await run(computer, { force: true });
    expect(readFileSync(codexSkill(computer), "utf8")).toBe(skill);
    writeFileSync(codexSkill(computer), "---\nname: alexein-memory\n---\nmine\n");
    await run(computer, { force: true });
    expect(readFileSync(codexSkill(computer), "utf8")).toBe(
      "---\nname: alexein-memory\n---\nmine\n",
    );
    const listed = new Computer(["codex"], { "codex mcp": "alexein  node ..." });
    Object.assign(listed, { home: computer.home });
    await run(listed, { remove: true });
    expect(existsSync(codexSkill(computer))).toBe(true);
  });

  it("finishes a Codex that has the server without the hooks, as connect 0.5.0 left it", async () => {
    const computer = new Computer(["codex"], {
      "codex mcp": "alexein  https://api.alexein.ai/v1/mcp",
    });
    const { said } = await run(computer, {}, ["y", "n"]);
    expect(said).toMatch(/found\s+Codex/);
    expect(computer.ran).toEqual([
      `codex mcp add ${NAME} -- node ${hooksScript(computer)} run codex mcp`,
    ]);
    expect(Object.keys(computer.json(".codex/hooks.json").hooks)).toContain("SessionStart");
  });

  it("takes Alexein's hooks out of Codex, and leaves the rest", async () => {
    const theirs = { type: "command", command: "python3 ~/.codex/hooks/lint.py" };
    const computer = new Computer(["codex"]).file(
      ".codex/hooks.json",
      JSON.stringify({ hooks: { Stop: [{ hooks: [theirs] }] } }),
    );
    await run(computer);
    const listed = new Computer(["codex"], { "codex mcp": "alexein  node ..." });
    Object.assign(listed, { home: computer.home });
    const { code, said } = await run(listed, { remove: true });
    expect(code).toBe(0);
    expect(listed.ran).toEqual([`codex mcp remove ${NAME}`]);
    expect(listed.json(".codex/hooks.json")).toEqual({ hooks: { Stop: [{ hooks: [theirs] }] } });
    expect(said).toContain(
      "removed  Codex (codex mcp remove, ~/.codex/hooks.json, ~/.agents/skills/alexein-memory)",
    );
    expect(existsSync(codexSkill(listed))).toBe(false);

    // Hooks alone, the server already gone: found by its hooks, and they go.
    const hooksOnly = new Computer(["codex"]);
    await run(hooksOnly);
    const left = await run(hooksOnly, { remove: true });
    expect(hooksOnly.ran.at(-1)).toBe(
      `codex mcp add ${NAME} -- node ${hooksScript(hooksOnly)} run codex mcp`,
    );
    expect(left.said).toContain(
      "removed  Codex (~/.codex/hooks.json, ~/.agents/skills/alexein-memory)",
    );
    expect(hooksOnly.json(".codex/hooks.json")).toEqual({ hooks: {} });
  });

  it("says what Codex would get with --dry-run, and writes nothing", async () => {
    const computer = new Computer(["codex"]);
    const { said } = await run(computer, { dryRun: true });
    expect(computer.ran).toEqual([]);
    expect(existsSync(join(computer.home, ".codex/hooks.json"))).toBe(false);
    expect(existsSync(hooksScript(computer))).toBe(false);
    expect(said).toMatch(
      /would\s+add Codex, with Alexein's hooks in its settings, then codex mcp add/,
    );
  });

  it("adds OpenCode and OpenClaw with their own commands, and signs in from the terminal", async () => {
    const computer = new Computer(["opencode", "openclaw"]);
    const { code } = await run(computer, { plugins: false }, ["y", "y", "y"]);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      `opencode mcp add --global --url ${URL} ${NAME}`,
      `openclaw mcp set ${NAME} {"url":"${URL}","transport":"streamable-http","auth":"oauth"}`,
    ]);
    expect(computer.attached).toEqual([`opencode mcp auth ${NAME}`, `openclaw mcp login ${NAME}`]);

    const keyed = new Computer(["opencode", "openclaw"]);
    const { said } = await run(keyed, { key: "tm_secret" });
    expect(keyed.ran).toEqual([
      `opencode mcp add --global --url ${URL} --header Authorization=Bearer tm_secret --header X-Alexein-User=me ${NAME}`,
      `openclaw mcp set ${NAME} {"url":"${URL}","transport":"streamable-http","headers":{"Authorization":"Bearer tm_secret","X-Alexein-User":"me"}}`,
    ]);
    expect(said).not.toContain("tm_secret");
  });

  it("asks for OpenCode 2, whose mcp add takes its flags, and goes on with the rest", async () => {
    const computer = new Computer(["opencode", "openclaw"], { "opencode --version": "1.14.2" });
    const { code, said } = await run(computer, { plugins: false });
    expect(code).toBe(1);
    expect(said).toContain("skipped  OpenCode: needs OpenCode 2 or newer");
    expect(computer.ran).toEqual([
      `openclaw mcp set ${NAME} {"url":"${URL}","transport":"streamable-http","auth":"oauth"}`,
    ]);
    expect(said).toMatch(/OpenClaw\s+run openclaw mcp login alexein$/m);
  });

  it("takes Alexein out of OpenCode's settings and OpenClaw's registry", async () => {
    const other = { type: "remote", url: "https://x.test/mcp" };
    const computer = new Computer(["opencode", "openclaw"], {
      "opencode mcp": "alexein  connected",
      "openclaw mcp": "alexein",
    }).file(
      ".config/opencode/opencode.json",
      JSON.stringify({
        mcp: { servers: { [NAME]: { type: "remote", url: URL }, other } },
        theme: "x",
      }),
    );
    const { code, said } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.json(".config/opencode/opencode.json")).toEqual({
      mcp: { servers: { other } },
      theme: "x",
    });
    expect(computer.ran).toEqual([`openclaw mcp unset ${NAME}`]);
    expect(said).toContain("removed  OpenCode (~/.config/opencode/opencode.json)");

    const v1 = new Computer(["opencode"], { "opencode mcp": "alexein" }).file(
      ".config/opencode/opencode.json",
      JSON.stringify({ mcp: { [NAME]: { type: "remote", url: URL }, other } }),
    );
    await run(v1, { remove: true });
    expect(v1.json(".config/opencode/opencode.json")).toEqual({ mcp: { other } });

    const jsonc = new Computer(["opencode"], { "opencode mcp": "alexein" }).file(
      ".config/opencode/opencode.jsonc",
      "{ // mine\n}",
    );
    const left = await run(jsonc, { remove: true });
    expect(left.said).toContain("skipped  OpenCode: take Alexein out in its own settings");
  });

  it("installs Alexein's plugins for OpenCode and OpenClaw, which sign themselves in", async () => {
    const computer = new Computer(["opencode", "openclaw"]);
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "opencode plugin add @alexein/opencode",
      "openclaw plugins install npm:@alexein/openclaw",
    ]);
    expect(said).toContain("added    OpenCode (the Alexein AI plugin)");
    expect(said).toMatch(
      /OpenCode\s+start OpenCode and allow the sign-in in your browser \(or run \/alexein-sign-in\)/,
    );
    expect(said).toMatch(/OpenClaw\s+send \/alexein sign-in to your agent/);

    // At a terminal, OpenClaw's install runs there, for the person to review what it asks for;
    // neither offers a sign-in of its own.
    const asked = new Computer(["openclaw"]);
    await run(asked, {}, ["y"]);
    expect(asked.attached).toEqual(["openclaw plugins install npm:@alexein/openclaw"]);
    expect(asked.ran).toEqual([]);
  });

  it("takes out the server an earlier connect added before installing the plugin", async () => {
    const other = { type: "remote", url: "https://x.test/mcp" };
    const computer = new Computer(["opencode", "openclaw"], {
      "opencode mcp": "alexein  connected",
      "openclaw mcp": "alexein",
    }).file(
      ".config/opencode/opencode.json",
      JSON.stringify({ mcp: { servers: { [NAME]: { type: "remote", url: URL }, other } } }),
    );
    const { said } = await run(computer, { force: true });
    expect(computer.json(".config/opencode/opencode.json")).toEqual({
      mcp: { servers: { other } },
    });
    expect(computer.ran).toEqual([
      "opencode plugin add @alexein/opencode",
      `openclaw mcp unset ${NAME}`,
      "openclaw plugins install npm:@alexein/openclaw",
    ]);
    expect(said).toContain("added    OpenClaw (the Alexein AI plugin)");

    // Where the plugin is in already, it is updated, even with --force, and the server listed is
    // its own: there is none of connect's to take out.
    const again = new Computer(["openclaw"], {
      "openclaw plugins": "alexein  loaded",
      "openclaw mcp": "alexein (plugin)",
    });
    await run(again, { force: true });
    expect(again.ran).toEqual([`openclaw plugins update ${NAME}`]);
  });

  it("installs OpenCode's plugin where its opencode.json holds comments, keeping them", async () => {
    const commented = new Computer(["opencode"]).file(
      ".config/opencode/opencode.json",
      '{\n  // my config\n  "theme": "x",\n}\n',
    );
    const { code } = await run(commented);
    expect(code).toBe(0);
    expect(commented.ran).toEqual(["opencode plugin add @alexein/opencode"]);
    expect(existsSync(join(commented.home, ".config/opencode/opencode.json.bak"))).toBe(false);

    const earlier = new Computer(["opencode"], { "opencode mcp": "alexein  connected" }).file(
      ".config/opencode/opencode.json",
      '{\n  // my config\n  "mcp": {\n    "other": {}, // keep\n    "alexein": { "type": "remote" },\n  },\n}\n',
    );
    await run(earlier, { force: true });
    expect(earlier.text(".config/opencode/opencode.json")).toBe(
      '{\n  // my config\n  "mcp": {\n    "other": {}, // keep\n  },\n}\n',
    );
    expect(earlier.ran).toEqual(["opencode plugin add @alexein/opencode"]);
  });

  it("adds the server alone where a plugin does not install, and says why", async () => {
    const computer = new Computer(["opencode", "openclaw"]);
    computer.failing.add("opencode plugin").add("openclaw plugins");
    const { code, said } = await run(computer, {}, ["y", "n", "n"]);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "opencode plugin add @alexein/opencode",
      `opencode mcp add --global --url ${URL} ${NAME}`,
      `openclaw mcp set ${NAME} {"url":"${URL}","transport":"streamable-http","auth":"oauth"}`,
    ]);
    expect(computer.attached).toContain("openclaw plugins install npm:@alexein/openclaw");
    expect(said).toContain(
      "added    OpenCode (opencode mcp add: the plugin did not install (Error: not signed in))",
    );
    expect(said).toMatch(/OpenCode\s+run opencode mcp auth alexein/);
    expect(said).toContain("Sign in to OpenCode now?");
    // OpenClaw's install ran in the terminal, so all there is to say is that it failed.
    expect(said).toContain("openclaw plugins failed");
    expect(said).toMatch(/OpenClaw\s+run openclaw mcp login alexein/);
  });

  it("takes the plugins out of OpenCode and OpenClaw with their own commands", async () => {
    const computer = new Computer(["opencode", "openclaw"], {
      "opencode plugin": "alexein  npm",
      "openclaw plugins": "alexein  loaded",
    });
    const { code } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "opencode plugin remove @alexein/opencode",
      `openclaw plugins uninstall ${NAME}`,
    ]);
  });

  it("says what OpenCode and OpenClaw would get with --dry-run, and the fallback", async () => {
    const computer = new Computer(["opencode", "openclaw"]).file(
      ".config/opencode/opencode.json",
      JSON.stringify({ mcp: { [NAME]: { type: "remote", url: URL } } }),
    );
    const { said } = await run(computer, { dryRun: true });
    expect(computer.ran).toEqual([]);
    expect(computer.json(".config/opencode/opencode.json").mcp[NAME]).toBeDefined();
    expect(said).toContain(
      `would    add OpenCode, with the alexein server connect added before taken out of its settings, then opencode plugin add @alexein/opencode; if that fails, opencode mcp add --global --url ${URL} ${NAME}`,
    );
    expect(said).toContain(
      "would    add OpenClaw, with openclaw plugins install npm:@alexein/openclaw; if that fails, openclaw mcp set",
    );
  });

  it("finds nothing on a bare computer and points at the chat apps", async () => {
    const { code, said } = await run(new Computer([]));
    expect(code).toBe(0);
    expect(said).toContain("No AI tools found");
  });
});

describe("connect on Windows", () => {
  it("finds a command by the extensions PATHEXT names", () => {
    const dir = mkdtempSync(join(tmpdir(), "path-"));
    homes.push(dir);
    writeFileSync(join(dir, "grok.cmd"), "");
    const env = { PATH: dir, PATHEXT: ".COM;.EXE;.BAT;.CMD" };
    expect(which("grok", env, "win32")).toBe(join(dir, "grok.cmd"));
    expect(which("grok", env, "linux")).toBeUndefined();
    expect(which("cline", env, "win32")).toBeUndefined();
  });

  it("runs an .exe as it is, and an npm shim through cmd.exe with each argument whole", () => {
    expect(windowsCommand("C:\\bin\\grok.exe", ["--header", "Authorization: Bearer k"])).toEqual([
      "C:\\bin\\grok.exe",
      ["--header", "Authorization: Bearer k"],
      false,
    ]);
    const [command, args, verbatim] = windowsCommand(
      "C:\\npm\\openclaw.cmd",
      [
        "mcp",
        "set",
        NAME,
        '{"url":"u","headers":{"Authorization":"Bearer k"}}',
        'a\\"b',
        "c\\",
        "50%",
      ],
      "C:\\Windows\\system32\\cmd.exe",
    );
    expect(command).toBe("C:\\Windows\\system32\\cmd.exe");
    expect(verbatim).toBe(true);
    expect(args).toEqual([
      "/d",
      "/e:on",
      "/v:off",
      "/s",
      "/c",
      `""C:\\npm\\openclaw.cmd" "mcp" "set" "${NAME}" "{""url"":""u"",""headers"":{""Authorization"":""Bearer k""}}" "a\\\\""b" "c\\\\" "50%%cd:~,%""`,
    ]);
    expect(() => windowsCommand("x.cmd", ["a\nb"])).toThrow();
  });
});

describe("connect, the agents added in 0.8", () => {
  const KEY = `ax_${"a".repeat(42)}Z`;
  const KEYED = `--header Authorization: Bearer ${KEY} --header X-Alexein-User: me`;
  const HEADERS = { Authorization: `Bearer ${KEY}`, "X-Alexein-User": "me" };

  it("adds Grok Build terminal, Cline, Factory Droid and Qwen Code with their own commands", async () => {
    const computer = new Computer(["grok", "cline", "droid", "qwen"]);
    const { code, said } = await run(computer, { plugins: false }, ["y", "n"]);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      `grok mcp add --transport http ${NAME} ${URL}`,
      `cline mcp add ${NAME} ${URL} --transport http --yes`,
      `droid mcp add ${NAME} ${URL} --type http`,
      `qwen mcp add --scope user --transport http ${NAME} ${URL}`,
    ]);
    expect(said).toMatch(/Grok Build terminal\s+start grok: the sign-in opens in your browser/);
    expect(said).toMatch(/Cline\s+run cline mcp, choose alexein and Authorize OAuth/);
    expect(said).toMatch(/Factory Droid\s+run droid mcp auth/);
    expect(said).toMatch(/Qwen Code\s+open \/mcp in Qwen Code and sign in to alexein/);

    const signing = new Computer(["droid"]);
    await run(signing, {}, ["y", "y"]);
    expect(signing.attached).toEqual(["droid mcp auth"]);
  });

  it("installs Alexein's plugin in Grok Build terminal, or its server alone where the plugin does not install", async () => {
    const computer = new Computer(["grok"]);
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein",
    ]);
    expect(said).toContain(
      "added    Grok Build terminal (the Alexein AI plugin, its hooks trusted with --trust)",
    );
    expect(said).toMatch(
      /Grok Build terminal\s+start grok: the sign-in opens in your browser \(or run \/alexein:sign-in\)/,
    );

    // The server an earlier connect added goes first: the plugin's has its name.
    const before = new Computer(["grok"], { "grok mcp": "alexein  http" });
    await run(before, { force: true });
    expect(before.ran).toEqual([
      `grok mcp remove ${NAME}`,
      "grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein",
    ]);

    const failing = new Computer(["grok"]);
    failing.failing.add("grok plugin");
    await run(failing);
    expect(failing.ran).toEqual([
      "grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein",
      `grok mcp add --transport http ${NAME} ${URL}`,
    ]);

    // An installed plugin is updated, since Grok refuses to install it twice, and taken out again.
    // An update that fails leaves it as it was, with no server beside it.
    const installed = new Computer(["grok"], { "grok plugin": "alexein-68617f37: alexein [git]" });
    await run(installed, { force: true });
    expect(installed.ran).toEqual([`grok plugin update ${NAME}`]);
    const offline = new Computer(["grok"], { "grok plugin": "alexein-68617f37: alexein [git]" });
    offline.failing.add("grok plugin");
    const updated = await run(offline, { force: true });
    expect(updated.code).toBe(1);
    expect(offline.ran).toEqual([`grok plugin update ${NAME}`]);
    expect(updated.said).toContain("failed   Grok Build terminal: Error: not signed in");
    const out = new Computer(["grok"], { "grok plugin": "alexein-68617f37: alexein [git]" });
    await run(out, { remove: true });
    expect(out.ran).toEqual([`grok plugin uninstall ${NAME}`]);
  });

  it("sends the key in headers to the agents whose commands take them", async () => {
    const computer = new Computer(["grok", "cline", "droid", "qwen"]);
    const { said } = await run(computer, { key: KEY });
    expect(computer.ran).toEqual([
      `grok mcp add --transport http ${NAME} ${URL} ${KEYED}`,
      `cline mcp add ${NAME} ${URL} --transport http ${KEYED} --yes`,
      `droid mcp add ${NAME} ${URL} --type http ${KEYED} --no-oauth`,
      `qwen mcp add --scope user --transport http ${NAME} ${URL} ${KEYED}`,
    ]);
    expect(said).not.toContain(KEY);
  });

  it("takes them out again with their own commands, and Qwen Code's from its user settings", async () => {
    const computer = new Computer(["grok", "cline", "droid", "qwen"], {
      "grok mcp": "alexein  http",
      "droid mcp": "alexein  connected",
    })
      .file(
        ".cline/data/settings/cline_mcp_settings.json",
        JSON.stringify({ mcpServers: { [NAME]: { type: "streamableHttp", url: URL } } }),
      )
      .file(
        ".qwen/settings.json",
        JSON.stringify({ mcpServers: { [NAME]: { httpUrl: URL }, other: { httpUrl: "x" } } }),
      );
    const { code, said } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      `grok mcp remove ${NAME}`,
      `cline mcp remove ${NAME}`,
      `droid mcp remove ${NAME}`,
    ]);
    expect(computer.json(".qwen/settings.json")).toEqual({
      mcpServers: { other: { httpUrl: "x" } },
    });
    expect(said).toContain("removed  Qwen Code (~/.qwen/settings.json)");
  });

  it("adds Kiro with kiro-cli, and with a key or the IDE alone in its mcp.json", async () => {
    const computer = new Computer(["kiro-cli"]);
    await run(computer);
    expect(computer.ran).toEqual([`kiro-cli mcp add --name ${NAME} --url ${URL} --scope global`]);

    const keyed = new Computer(["kiro-cli"]);
    await run(keyed, { key: KEY });
    expect(keyed.ran).toEqual([]);
    expect(keyed.json(".kiro/settings/mcp.json")).toEqual({
      mcpServers: { [NAME]: { url: URL, headers: HEADERS } },
    });

    const ide = new Computer([]).file(
      ".kiro/settings/mcp.json",
      JSON.stringify({ mcpServers: { other: { url: "x" } } }),
    );
    const { said } = await run(ide, {}, ["y"]);
    expect(ide.json(".kiro/settings/mcp.json").mcpServers).toEqual({
      other: { url: "x" },
      [NAME]: { url: URL },
    });
    expect(existsSync(join(ide.home, ".kiro/settings/mcp.json.bak"))).toBe(true);
    expect(said).toContain("added    Kiro (~/.kiro/settings/mcp.json)");
    expect(said).toMatch(/Kiro\s+start kiro-cli chat or open Kiro/);
  });

  it("takes Kiro's server out with kiro-cli where it lists it, else from its file", async () => {
    const cli = new Computer(["kiro-cli"], { "kiro-cli mcp": "alexein (global)" });
    await run(cli, { remove: true });
    expect(cli.ran).toEqual([`kiro-cli mcp remove --name ${NAME} --scope global`]);

    const ide = new Computer([]).file(
      ".kiro/settings/mcp.json",
      JSON.stringify({ mcpServers: { [NAME]: { url: URL } } }),
    );
    await run(ide, { remove: true });
    expect(ide.json(".kiro/settings/mcp.json")).toEqual({});
  });

  it("writes Zed's entry into its settings, keeping their comments, and takes it out again", async () => {
    const theirs =
      '// Zed settings\n//\n// For information on how to configure Zed, see the docs.\n{\n  "theme": "One Dark", // mine\n  "context_servers": {\n    "other": { "url": "https://x.test/mcp" },\n  },\n}\n';
    const computer = new Computer([]).file(".config/zed/settings.json", theirs);
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    const written = readFileSync(join(computer.home, ".config/zed/settings.json"), "utf8");
    expect(written).toContain("// For information on how to configure Zed, see the docs.");
    expect(written).toContain('"theme": "One Dark", // mine');
    expect(written).toContain(`"${NAME}": {\n      "url": "${URL}"\n    },`);
    expect(readFileSync(join(computer.home, ".config/zed/settings.json.bak"), "utf8")).toBe(theirs);
    expect(said).toContain("added    Zed (~/.config/zed/settings.json)");
    expect(said).toMatch(/Zed\s+open Zed's agent panel: Zed asks you to sign in to alexein/);

    const again = await run(computer);
    expect(again.said).toMatch(/has\s+Zed/);

    await run(computer, { remove: true });
    expect(readFileSync(join(computer.home, ".config/zed/settings.json"), "utf8")).toBe(theirs);
  });

  it("refuses a Zed settings file it cannot read, and leaves it", async () => {
    const computer = new Computer(["zed"]).file(".config/zed/settings.json", '{ "theme": ');
    const { code, said } = await run(computer);
    expect(code).toBe(1);
    expect(readFileSync(join(computer.home, ".config/zed/settings.json"), "utf8")).toBe(
      '{ "theme": ',
    );
    expect(said).toContain("change it by hand");
  });

  it("gives Muse Code its server, with the schema version its settings need, and the memory skill", async () => {
    const computer = new Computer(["muse"]);
    const { code, said } = await run(computer, {}, ["y", "y"]);
    expect(code).toBe(0);
    expect(computer.json(".config/muse/settings.json")).toEqual({
      schema_version: 1,
      mcp_servers: { [NAME]: { transport: "streamable_http", url: URL } },
    });
    expect(existsSync(codexSkill(computer))).toBe(true);
    expect(computer.attached).toEqual([`muse mcp login ${NAME}`]);
    expect(said).toContain("added    Muse Code (~/.config/muse/settings.json)");

    const theirs = new Computer([]).file(
      ".config/muse/settings.json",
      JSON.stringify({
        schema_version: 1,
        model: "x",
        mcp_servers: { other: { transport: "stdio" } },
      }),
    );
    await run(theirs, { key: KEY });
    expect(theirs.json(".config/muse/settings.json")).toEqual({
      schema_version: 1,
      model: "x",
      mcp_servers: {
        other: { transport: "stdio" },
        [NAME]: { transport: "streamable_http", url: URL, headers: HEADERS },
      },
    });
  });

  it("takes Muse Code's server and skill out, and keeps the skill while Codex has Alexein", async () => {
    const computer = new Computer(["muse"]);
    await run(computer);
    const { said } = await run(computer, { remove: true });
    expect(computer.json(".config/muse/settings.json")).toEqual({ schema_version: 1 });
    expect(existsSync(codexSkill(computer))).toBe(false);
    expect(said).toContain(
      "removed  Muse Code (~/.config/muse/settings.json, ~/.agents/skills/alexein-memory)",
    );

    const both = new Computer(["muse", "codex"]);
    await run(both);
    await run(both, { remove: true, only: ["muse"] });
    expect(existsSync(codexSkill(both))).toBe(true);
  });

  it("writes Amp's, Kilo Code's and Junie's settings, which they document", async () => {
    const computer = new Computer(["amp", "kilo", "junie"]).file(
      ".config/kilo/kilo.jsonc",
      '{\n  // mine\n  "model": "x",\n}\n',
    );
    const { code } = await run(computer);
    expect(code).toBe(0);
    expect(computer.json(".config/amp/settings.json")).toEqual({
      "amp.mcpServers": { [NAME]: { url: URL } },
    });
    const kilo = readFileSync(join(computer.home, ".config/kilo/kilo.jsonc"), "utf8");
    expect(kilo).toContain("// mine");
    expect(kilo).toContain('"type": "remote"');
    expect(computer.json(".junie/mcp/mcp.json")).toEqual({ mcpServers: { [NAME]: { url: URL } } });

    const keyed = new Computer(["amp", "kilo", "junie"]);
    await run(keyed, { key: KEY });
    expect(keyed.json(".config/amp/settings.json")["amp.mcpServers"][NAME].headers).toEqual(
      HEADERS,
    );
    expect(keyed.json(".config/kilo/kilo.jsonc").mcp[NAME]).toEqual({
      type: "remote",
      url: URL,
      enabled: true,
      oauth: false,
      headers: HEADERS,
    });
    expect(keyed.json(".junie/mcp/mcp.json").mcpServers[NAME].headers).toEqual(HEADERS);

    await run(keyed, { remove: true });
    expect(keyed.json(".config/amp/settings.json")).toEqual({});
    expect(keyed.json(".config/kilo/kilo.jsonc")).toEqual({});
    expect(keyed.json(".junie/mcp/mcp.json")).toEqual({});
  });

  it("finds the agents without a command by their settings folders", async () => {
    const computer = new Computer([])
      .file(".config/zed/settings.json", "{}")
      .file(".config/muse/x", "")
      .file(".config/amp/x", "")
      .file(".config/kilo/kilo.json", "{}")
      .file(".junie/x", "")
      .file(".kiro/x", "");
    const { said } = await run(computer, { list: true });
    for (const name of ["Zed", "Muse Code", "Amp", "Kilo Code", "Junie", "Kiro"])
      expect(said).toMatch(new RegExp(`found\\s+${name}`));
  });

  it("says what each would run or write with --dry-run, and changes nothing", async () => {
    const computer = new Computer([
      "grok",
      "kiro-cli",
      "zed",
      "muse",
      "amp",
      "droid",
      "kilo",
      "junie",
      "qwen",
      "cline",
    ]);
    const { said } = await run(computer, { dryRun: true });
    expect(computer.ran).toEqual([]);
    expect(existsSync(join(computer.home, ".config"))).toBe(false);
    expect(existsSync(codexSkill(computer))).toBe(false);
    expect(said).toContain(
      `would    add Grok Build terminal, with grok plugin install --trust Alexein-AI/claude-plugins#plugins/alexein; if that fails, grok mcp add --transport http ${NAME} ${URL}`,
    );
    expect(said).toContain(
      `would    add Kiro, with kiro-cli mcp add --name ${NAME} --url ${URL} --scope global`,
    );
    expect(said).toContain(
      "would    add Zed, with an alexein entry in ~/.config/zed/settings.json",
    );
    expect(said).toContain(
      "would    add Muse Code, with an alexein entry in ~/.config/muse/settings.json, then Alexein's memory skill in ~/.agents/skills",
    );
    expect(said).toContain(
      "would    add Amp, with an alexein entry in ~/.config/amp/settings.json",
    );
    expect(said).toContain(
      "would    add Kilo Code, with an alexein entry in ~/.config/kilo/kilo.jsonc",
    );
    expect(said).toContain("would    add Junie, with an alexein entry in ~/.junie/mcp/mcp.json");
  });

  it("keeps a comment on the line before Alexein's entry when it takes the entry out", async () => {
    const theirs = '{\n  "context_servers": {\n    "other": {} // keep me\n  },\n}\n';
    const computer = new Computer(["zed"]).file(
      ".config/zed/settings.json",
      '{\n  "context_servers": {\n    "other": {}, // keep me\n    "alexein": { "url": "u" }\n  },\n}\n',
    );
    const { code } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.text(".config/zed/settings.json")).toBe(theirs);
  });

  it("puts Muse Code's skill in place only once its settings are edited", async () => {
    const computer = new Computer(["muse"]).file(".config/muse/settings.json", '{ "x": ');
    const { code, said } = await run(computer);
    expect(code).toBe(1);
    expect(existsSync(codexSkill(computer))).toBe(false);
    expect(said).toContain("change it by hand");
  });

  it("masks the key in what a failing command printed", async () => {
    const computer = new Echoing(["grok", "cline", "openclaw"]);
    computer.failing = new Set(["grok", "cline", "openclaw"]);
    const { code, said } = await run(computer, { key: KEY });
    expect(code).toBe(1);
    expect(said).not.toContain(KEY);
    expect(said).toContain(
      `failed   Grok Build terminal: error: grok mcp add --transport http ${NAME} ${URL} --header Authorization: Bearer ax_*** --header X-Alexein-User: me`,
    );
    expect(said).toContain('"headers":{"Authorization":"Bearer ax_***"');

    const removing = new Echoing(["grok"], { "grok mcp": "alexein  http" });
    removing.failing.add("grok");
    expect((await run(removing, { remove: true })).said).toContain(
      `failed   Grok Build terminal: error: grok mcp remove ${NAME}`,
    );
  });

  it("makes a settings file that holds a key readable by its owner alone, even one that was not", async () => {
    const computer = new Computer(["zed", "cursor", "junie"]).file(
      ".junie/mcp/mcp.json",
      '{ "mcpServers": {} }',
    );
    chmodSync(join(computer.home, ".junie/mcp/mcp.json"), 0o644);
    await run(computer, { key: KEY });
    const mode = (path: string) => statSync(join(computer.home, path)).mode & 0o777;
    expect(mode(".config/zed/settings.json")).toBe(0o600);
    expect(mode(".cursor/mcp.json")).toBe(0o600);
    expect(mode(".junie/mcp/mcp.json")).toBe(0o600);

    const signedIn = new Computer(["zed"]);
    await run(signedIn);
    expect(statSync(join(signedIn.home, ".config/zed/settings.json")).mode & 0o777).toBe(0o644);
  });

  it("names Qwen Code's settings in a --remove --dry-run", async () => {
    const computer = new Computer(["qwen"], { "qwen mcp": "alexein" });
    const { said } = await run(computer, { remove: true, dryRun: true });
    expect(said).toContain(
      "would    remove Qwen Code, with its alexein entry taken out of ~/.qwen/settings.json",
    );
  });

  it("finds Zed's settings where each system keeps them", async () => {
    const windows = new Computer(["zed"]);
    windows.platform = "win32";
    windows.env = { APPDATA: join(windows.home, "AppData", "Roaming") };
    expect((await run(windows, { dryRun: true })).said).toContain(
      `would    add Zed, with an alexein entry in ${join("~", "AppData", "Roaming", "Zed", "settings.json")}`,
    );
    for (const platform of ["linux", "darwin"] as const) {
      const computer = new Computer(["zed"]);
      computer.platform = platform;
      computer.env = { XDG_CONFIG_HOME: join(computer.home, "xdg") };
      expect((await run(computer, { dryRun: true })).said).toContain(
        `would    add Zed, with an alexein entry in ~/${platform === "linux" ? "xdg" : ".config"}/zed/settings.json`,
      );
    }
  });

  it("refuses the new ids it does not know, and lists them all", async () => {
    const { code } = await run(new Computer([]), { only: ["auggie"] });
    expect(code).toBe(2);
  });
});

describe("connect, beside the plugins and other runs", () => {
  const PLUGIN = "alexein-ai  node  ~/.codex/plugins/cache/alexein/alexein/0.3.6/scripts/x.mjs";

  it("finds the Codex plugin and adds no second server or hooks beside it, even with --force", async () => {
    const computer = new Computer(["codex"], { "codex mcp": PLUGIN });
    const listed = await run(computer, { list: true });
    expect(listed.said).toMatch(/has\s+Codex/);
    const { code, said } = await run(computer, { force: true });
    expect(code).toBe(0);
    expect(computer.ran).toEqual([]);
    expect(existsSync(join(computer.home, ".codex/hooks.json"))).toBe(false);
    expect(said).toMatch(/skipped\s+Codex: has the Alexein AI plugin/);
  });

  it("takes out what connect added beside the Codex plugin, and says the plugin stays", async () => {
    const computer = new Computer(["codex"]);
    await run(computer);
    const both = new Computer(["codex"], { "codex mcp": `alexein  node ...\n${PLUGIN}` });
    Object.assign(both, { home: computer.home });
    const { code, said } = await run(both, { remove: true });
    expect(code).toBe(0);
    expect(both.ran).toEqual([`codex mcp remove ${NAME}`]);
    expect(both.json(".codex/hooks.json")).toEqual({ hooks: {} });
    expect(said).toMatch(/removed\s+Codex \(codex mcp remove, ~\/\.codex\/hooks\.json/);
    expect(said).toMatch(/skipped\s+Codex: its Alexein AI plugin stays/);
  });

  it("sees Alexein in a VS Code, Cursor or Devin file with comments, and takes it out keeping them", async () => {
    const vscode =
      '{\n  // my servers\n  "servers": {\n    "alexein": { "url": "x" },\n    "github": { "url": "y" }\n  }\n}\n';
    const computer = new Computer(["code"])
      .file(".config/Code/User/mcp.json", vscode)
      .file(
        ".cursor/mcp.json",
        '{\n\t// mine\n\t"mcpServers": {\n\t\t"other": { "url": "y" }\n\t}\n}\n',
      );
    expect((await run(computer, { list: true, only: ["vscode"] })).said).toMatch(/has\s+VS Code/);
    const added = await run(computer, { only: ["cursor"] });
    expect(added.code).toBe(0);
    expect(computer.text(".cursor/mcp.json")).toBe(
      `{\n\t// mine\n\t"mcpServers": {\n\t\t"alexein": {\n\t\t\t"url": "${URL}"\n\t\t},\n\t\t"other": { "url": "y" }\n\t}\n}\n`,
    );
    const { code, said } = await run(computer, { remove: true });
    expect(code).toBe(0);
    expect(computer.text(".config/Code/User/mcp.json")).toBe(
      '{\n  // my servers\n  "servers": {\n    "github": { "url": "y" }\n  }\n}\n',
    );
    expect(computer.text(".cursor/mcp.json")).toBe(
      '{\n\t// mine\n\t"mcpServers": {\n\t\t"other": { "url": "y" }\n\t}\n}\n',
    );
    expect(said).toMatch(/removed\s+VS Code/);
    expect(said).toMatch(/removed\s+Grok Build/);
  });

  it("adds Claude Code's server alone where its plugin does not install, and says why in one line", async () => {
    class Offline extends Computer {
      override run(command: string, args: string[]) {
        const done = super.run(command, args);
        if (command === "claude" && args[0] === "plugin" && args[1] === "marketplace")
          return {
            code: 1,
            out: [
              "Cloning into '/x/marketplaces/alexein'...",
              "fatal: unable to access 'https://github.com/Alexein-AI/claude-plugins.git/': Failed to connect to 127.0.0.1 port 9",
              "Please make sure you have the correct access rights",
              "and the repository exists.",
            ].join("\n"),
          };
        return done;
      }
    }
    const computer = new Offline(["claude"]);
    const { code, said } = await run(computer, {}, ["y", "y"]);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      "claude plugin marketplace add Alexein-AI/claude-plugins",
      `claude mcp add --transport http --scope user ${NAME} ${URL}`,
    ]);
    expect(said).toContain(
      "added    Claude Code (claude mcp add: the plugin did not install (fatal: unable to access 'https://github.com/Alexein-AI/claude-plugins.git/': Failed to connect to 127.0.0.1 port 9))",
    );
    expect(said).not.toContain("and the repository exists");
    // The server alone signs in as a server does.
    expect(computer.attached).toEqual([`claude mcp login ${NAME}`]);
  });

  it("takes a server connect added before out of Claude Code when the plugin goes in", async () => {
    const computer = new Computer(["claude"], { "claude mcp": "alexein:\n  Scope: User config" });
    await run(computer, { force: true });
    expect(computer.ran).toEqual([
      `claude mcp remove --scope user ${NAME}`,
      "claude plugin marketplace add Alexein-AI/claude-plugins",
      "claude plugin install alexein@alexein",
    ]);
  });

  it("says to add the server alone where Copilot's or Antigravity's plugin does not install", async () => {
    const computer = new Computer(["copilot", "agy"]);
    computer.failing = new Set(["copilot plugin install", "agy plugin"]);
    const { code, said } = await run(computer);
    expect(code).toBe(1);
    expect(said).toContain(
      "failed   GitHub Copilot CLI: Error: not signed in; run connect again with --no-plugin to add the server alone",
    );
    expect(said).toContain(
      "failed   Antigravity: Error: not signed in; run connect again with --no-plugin",
    );
  });

  it("does not say Codex's sign-in opened in the browser when it printed an address to open elsewhere", async () => {
    class Remote extends Computer {
      override run(command: string, args: string[]) {
        if (args.at(-1) === "sign-in") {
          super.run(command, args);
          return {
            code: 0,
            out: "No browser can open here. To sign in Codex to Alexein, open this address in a browser on any computer, sign in there and select Allow:\n\nhttps://memory.alexein.ai/desktop/sign-in?x=1\n\nThe page then shows a code.",
          };
        }
        return super.run(command, args);
      }
    }
    const remote = new Remote(["codex"]);
    const { said } = await run(remote, {}, ["y", "y"]);
    expect(said).toContain("https://memory.alexein.ai/desktop/sign-in?x=1");
    expect(said).not.toContain("opened");
    expect(said).not.toContain("opens in your browser");
    expect(said).toMatch(
      /Codex\s+run \/hooks in Codex and trust Alexein's hooks; sign in at the address above/,
    );

    class Local extends Computer {
      override run(command: string, args: string[]) {
        if (args.at(-1) === "sign-in")
          return { code: 0, out: "Your browser is opening Alexein's sign-in for Codex." };
        return super.run(command, args);
      }
    }
    const local = await run(new Local(["codex"]), {}, ["y", "y"]);
    expect(local.said).toMatch(/opened\s+Codex's sign-in, in your browser/);
  });

  it("points the servers at another address with ALEXEIN_MCP_URL, without plugins", async () => {
    const staging = "https://staging-api.alexein.ai/v1/mcp";
    const computer = new Computer(["claude", "codex"]);
    computer.env = { ALEXEIN_MCP_URL: staging };
    computer.file(".cursor/mcp.json", "{}");
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(computer.ran).toEqual([
      `claude mcp add --transport http --scope user ${NAME} ${staging}`,
    ]);
    expect(computer.json(".cursor/mcp.json").mcpServers[NAME]).toEqual({ url: staging });
    expect(said).toContain(`Servers go to ${staging} (ALEXEIN_MCP_URL), and no plugins.`);
    expect(said).toMatch(/skipped\s+Codex: its hooks need ALEXEIN_API_URL/);

    for (const bad of ["staging", "http://203.0.113.9:8080/v1/mcp", "https://a b", "ftp://x"]) {
      computer.env = { ALEXEIN_MCP_URL: bad };
      expect((await run(computer)).code).toBe(2);
    }
    computer.env = { ALEXEIN_MCP_URL: "http://localhost:8000/v1/mcp" };
    expect((await run(computer, { only: ["cursor"] })).code).toBe(0);
  });

  it("counts Alexein as there under ALEXEIN_MCP_URL only where it points at that address", async () => {
    const staging = "https://staging-api.alexein.ai/v1/mcp";
    const computer = new Computer(["claude", "gemini"], {
      "claude mcp": `alexein:\n  Scope: User config\n  Type: http\n  URL: ${URL}`,
      "gemini mcp": `alexein: ${URL} (http)`,
    }).file(".cursor/mcp.json", JSON.stringify({ mcpServers: { [NAME]: { url: URL } } }));
    computer.env = { ALEXEIN_MCP_URL: staging };
    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(said).toMatch(/found\s+Claude Code \(alexein at another address\)/);
    expect(said).not.toContain("Every tool found has Alexein already");
    expect(computer.ran).toEqual([
      `claude mcp remove --scope user ${NAME}`,
      `claude mcp add --transport http --scope user ${NAME} ${staging}`,
      `gemini mcp add --transport http --scope user ${NAME} ${staging}`,
    ]);
    expect(computer.json(".cursor/mcp.json").mcpServers[NAME]).toEqual({ url: staging });

    const moved = new Computer(["gemini"], { "gemini mcp": `alexein: ${staging} (http)` });
    moved.env = { ALEXEIN_MCP_URL: staging };
    expect((await run(moved, { list: true })).said).toMatch(/has\s+Gemini CLI/);
  });

  it("makes the file Gemini CLI, Qwen Code and Cline write a key into readable by its owner alone", async () => {
    const KEY = `ax_${"a".repeat(42)}Z`;
    const computer = new Computer(["gemini", "qwen", "cline"])
      .file(".gemini/settings.json", "{}")
      .file(".qwen/settings.json", "{}")
      .file(".cline/data/settings/cline_mcp_settings.json", "{}");
    for (const f of [
      ".gemini/settings.json",
      ".qwen/settings.json",
      ".cline/data/settings/cline_mcp_settings.json",
    ])
      chmodSync(join(computer.home, f), 0o644);
    expect((await run(computer, { key: KEY })).code).toBe(0);
    const mode = (path: string) => statSync(join(computer.home, path)).mode & 0o777;
    expect(mode(".gemini/settings.json")).toBe(0o600);
    expect(mode(".qwen/settings.json")).toBe(0o600);
    expect(mode(".cline/data/settings/cline_mcp_settings.json")).toBe(0o600);

    const signedIn = new Computer(["gemini"]).file(".gemini/settings.json", "{}");
    chmodSync(join(signedIn.home, ".gemini/settings.json"), 0o644);
    await run(signedIn);
    expect(statSync(join(signedIn.home, ".gemini/settings.json")).mode & 0o777).toBe(0o644);
  });

  it("writes through a symlink whose target is not there yet, and keeps a hard link", async () => {
    const computer = new Computer([]);
    mkdirSync(join(computer.home, ".cursor"));
    mkdirSync(join(computer.home, "dotfiles/cursor"), { recursive: true });
    symlinkSync("../dotfiles/cursor/mcp.json", join(computer.home, ".cursor/mcp.json"));
    expect((await run(computer)).code).toBe(0);
    expect(lstatSync(join(computer.home, ".cursor/mcp.json")).isSymbolicLink()).toBe(true);
    expect(computer.json("dotfiles/cursor/mcp.json").mcpServers[NAME]).toEqual({ url: URL });

    const linked = new Computer([]).file("dotfiles/mcp.json", '{ "mcpServers": {} }');
    mkdirSync(join(linked.home, ".cursor"));
    linkSync(join(linked.home, "dotfiles/mcp.json"), join(linked.home, ".cursor/mcp.json"));
    expect((await run(linked)).code).toBe(0);
    expect(statSync(join(linked.home, ".cursor/mcp.json")).nlink).toBe(2);
    expect(linked.json("dotfiles/mcp.json").mcpServers[NAME]).toEqual({ url: URL });
    await run(linked, { remove: true });
    expect(linked.json("dotfiles/mcp.json")).toEqual({});
    expect(statSync(join(linked.home, "dotfiles/mcp.json")).nlink).toBe(2);
  });

  it("does not take a server of the person's own named like the plugin for it", async () => {
    const computer = new Computer(["codex"], {
      "codex mcp": "alexein-ai-dev  http://localhost:8000/v1/mcp",
    });
    const { said } = await run(computer, { list: true });
    expect(said).toMatch(/found\s+Codex/);
  });

  it("keeps a symlinked settings file a symlink, a file's own mode, and a read-only file as it is", async () => {
    const computer = new Computer([]).file("dotfiles/mcp.json", '{ "mcpServers": {} }');
    mkdirSync(join(computer.home, ".cursor"));
    symlinkSync(join(computer.home, "dotfiles/mcp.json"), join(computer.home, ".cursor/mcp.json"));
    chmodSync(join(computer.home, "dotfiles/mcp.json"), 0o640);
    await run(computer);
    expect(lstatSync(join(computer.home, ".cursor/mcp.json")).isSymbolicLink()).toBe(true);
    expect(computer.json("dotfiles/mcp.json").mcpServers[NAME]).toEqual({ url: URL });
    expect(statSync(join(computer.home, "dotfiles/mcp.json")).mode & 0o777).toBe(0o640);
    expect(readdirSync(join(computer.home, "dotfiles"))).toEqual(["mcp.json"]);
    expect(existsSync(join(computer.home, ".cursor/mcp.json.bak"))).toBe(true);

    const fixed = new Computer([]).file(".cursor/mcp.json", "{}");
    chmodSync(join(fixed.home, ".cursor/mcp.json"), 0o444);
    const { code, said } = await run(fixed);
    expect(code).toBe(1);
    expect(fixed.text(".cursor/mcp.json")).toBe("{}");
    expect(said).toContain("mcp.json is read-only; change it by hand");
  });

  /** A computer whose tools all have Alexein's plugin installed by an earlier connect. */
  const plugged = () =>
    new Computer(["claude", "copilot", "agy", "opencode", "openclaw", "grok"], {
      "claude plugin": "  ❯ alexein@alexein\n    Version: 0.3.8",
      "copilot mcp": "alexein-ai (plugin)",
      "copilot plugin": "alexein-ai@alexein-ai",
      "agy plugin": "alexein-ai",
      "opencode plugin": "@alexein/opencode",
      "openclaw plugins": "alexein  loaded",
      "grok plugin": "alexein-68617f37: alexein [git]",
    });

  it("updates Alexein's plugin where it is there, with each tool's own commands", async () => {
    const computer = plugged();
    const { code, said } = await run(computer, {}, ["y"]);
    expect(code).toBe(0);
    expect(said).toContain(
      "Update Alexein AI in Claude Code, GitHub Copilot CLI, OpenCode, OpenClaw, Grok Build terminal? [y/N] y",
    );
    expect(computer.ran).toEqual([
      "claude plugin marketplace update alexein",
      "claude plugin update alexein@alexein",
      "copilot plugin marketplace update alexein-ai",
      "copilot plugin update alexein-ai@alexein-ai",
      "opencode plugin update @alexein/opencode",
      `grok plugin update ${NAME}`,
    ]);
    // OpenClaw's update runs in the terminal, as its install does: it may ask to confirm.
    expect(computer.attached).toEqual([`openclaw plugins update ${NAME}`]);
    expect(said).toContain("updated  Claude Code (the Alexein AI plugin)");
    expect(said).toContain("updated  Grok Build terminal (the Alexein AI plugin)");
    expect(said).toContain(
      "skipped  Antigravity: its CLI has no command that updates a plugin: run agy plugin uninstall alexein-ai, then connect again",
    );
    expect(said).toContain("Start a new session in each tool updated");
    // Signed in already: no sign-in lines.
    expect(said).not.toContain("Sign in to Alexein");
  });

  it("says what an update would run with --dry-run, and adds beside it where Alexein is not", async () => {
    const computer = plugged();
    computer.commands.push("gemini");
    const { said } = await run(computer, { dryRun: true });
    expect(computer.ran).toEqual([]);
    expect(said).toContain(
      "would    update Claude Code, with claude plugin marketplace update alexein && claude plugin update alexein@alexein, then auto-update on in ~/.claude/settings.json",
    );
    expect(said).toContain(
      `would    add Gemini CLI, with gemini mcp add --transport http --scope user ${NAME} ${URL}`,
    );

    const asked = plugged();
    asked.commands.push("gemini");
    const answered = await run(asked, {}, ["y"]);
    expect(answered.said).toContain(
      "Add Alexein AI to Gemini CLI, and update it in Claude Code, GitHub Copilot CLI, OpenCode, OpenClaw, Grok Build terminal? [y/N] y",
    );
  });

  it("updates no plugin with --no-plugin or a key, and leaves a server alone as before", async () => {
    for (const o of [{ plugins: false }, { key: "ax_test" }]) {
      const computer = plugged();
      const { said } = await run(computer, o);
      expect(computer.ran).toEqual([]);
      expect(said).toContain("Every tool found has Alexein already. --force adds it again.");
    }
    const server = new Computer(["claude"], { "claude mcp": "alexein:\n  Scope: User" });
    const { said } = await run(server);
    expect(server.ran).toEqual([]);
    expect(said).toContain("Every tool found has Alexein already.");
  });

  it("turns on auto-update for the marketplace Claude Code's plugin comes from, unless set", async () => {
    const declared = {
      extraKnownMarketplaces: {
        alexein: { source: { source: "github", repo: "Alexein-AI/claude-plugins" } },
      },
      theme: "dark",
    };
    const computer = new Computer(["claude"]).file(
      ".claude/settings.json",
      JSON.stringify(declared),
    );
    const { said } = await run(computer);
    expect(said).toContain("added    Claude Code (the Alexein AI plugin, auto-update on)");
    expect(computer.json(".claude/settings.json")).toEqual({
      ...declared,
      extraKnownMarketplaces: {
        alexein: { ...declared.extraKnownMarketplaces.alexein, autoUpdate: true },
      },
    });

    // On an update too, and in CLAUDE_CONFIG_DIR where it is set.
    const moved = plugged();
    moved.commands.splice(1);
    moved.env.CLAUDE_CONFIG_DIR = join(moved.home, "claude-config");
    moved.file("claude-config/settings.json", JSON.stringify(declared));
    const updated = await run(moved);
    expect(updated.said).toContain("updated  Claude Code (the Alexein AI plugin, auto-update on)");
    expect(
      moved.json("claude-config/settings.json").extraKnownMarketplaces.alexein.autoUpdate,
    ).toBe(true);

    // Turned off by the person: left off. Not declared there: nothing is written.
    const off = {
      extraKnownMarketplaces: {
        alexein: { ...declared.extraKnownMarketplaces.alexein, autoUpdate: false },
      },
    };
    const theirs = new Computer(["claude"]).file(".claude/settings.json", JSON.stringify(off));
    const kept = await run(theirs);
    expect(kept.said).toContain("added    Claude Code (the Alexein AI plugin)");
    expect(theirs.json(".claude/settings.json")).toEqual(off);
    const bare = new Computer(["claude"]);
    await run(bare);
    expect(existsSync(join(bare.home, ".claude/settings.json"))).toBe(false);
  });

  it("turns on auto-update for Copilot CLI's marketplace where its settings declare it", async () => {
    const declared =
      '{\n  // mine\n  "extraKnownMarketplaces": {\n    "alexein-ai": { "source": { "source": "github", "repo": "Alexein-AI/copilot-plugin" } }\n  }\n}\n';
    const computer = new Computer(["copilot"]).file(".copilot/settings.json", declared);
    const { said } = await run(computer);
    expect(said).toContain("added    GitHub Copilot CLI (the Alexein AI plugin, auto-update on)");
    const text = computer.text(".copilot/settings.json");
    expect(text).toContain("// mine");
    expect(text).toMatch(/"autoUpdate": true/);
  });

  it("puts this version's hooks script and memory skill in a Codex that has Alexein, without --force", async () => {
    const computer = new Computer(["codex"], { "codex mcp": "alexein  node ..." });
    await run(computer);
    const skill = readFileSync(codexSkill(computer), "utf8");
    writeFileSync(codexSkill(computer), skill.replace("Save as you go", "Save"));
    writeFileSync(hooksScript(computer), "// an older script\n");
    computer.ran.length = 0;

    const { code, said } = await run(computer);
    expect(code).toBe(0);
    expect(said).toMatch(/has\s+Codex/);
    expect(computer.ran).toEqual([]);
    expect(said).toContain("updated  Codex (Alexein's hooks script and memory skill)");
    expect(readFileSync(codexSkill(computer), "utf8")).toBe(skill);
    expect(readFileSync(hooksScript(computer), "utf8")).toBe(readFileSync(SHIPPED_SCRIPT, "utf8"));
  });
});
