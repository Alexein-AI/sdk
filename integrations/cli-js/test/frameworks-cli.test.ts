/**
 * `@alexein/cli init` and `doctor` for LangChain, Mastra and the AI SDK: how each is found in a
 * project, where its file goes, what is checked and installed, and what `doctor` makes of it. What
 * each written file does inside its framework is `frameworks-template.test.ts`'s.
 */

import { existsSync, readFileSync, rmSync } from "node:fs";
import { join } from "node:path";

import { afterAll, afterEach, describe, expect, it, vi } from "vitest";

import { main } from "../src/cli.js";
import { doctor } from "../src/doctor.js";
import * as env from "../src/env.js";
import { MINIMUMS, NAMES } from "../src/scaffold.js";
import { GENERATED as ALL_GENERATED, Project, quiet, said } from "./helpers.js";
import { writeMemoryFile } from "./recorded.js";
import { VERSION } from "../src/version.js";

/** This file's own corner, so files running in parallel never remove each other's. */
const GENERATED = ALL_GENERATED + "frameworks-cli/";

interface Framework {
  name: string;
  template: string;
  /** What the project declares, and a file that builds its agent. */
  declared: Record<string, string>;
  agent: string;
  /** Every package `init` adds, as it adds them to a project that declares only the framework. */
  added: string[];
  /** An installed version too old, and the minimum it is under. */
  old: [string, string, string];
}

const FRAMEWORKS: Framework[] = [
  {
    name: "langchain",
    template: "langchain/memory.ts.tmpl",
    declared: { langchain: "^1.6.0" },
    agent: 'import { createAgent } from "langchain";\n\nconst agent = createAgent({ model });\n',
    added: [
      "@alexein/sdk@>=0.3.12",
      "@langchain/core@>=1.0",
      "@langchain/langgraph@>=1.0",
      "zod@>=3.25",
    ],
    old: ["langchain", "1.1.0", "1.2.28"],
  },
  {
    name: "mastra",
    template: "mastra/memory.ts.tmpl",
    declared: { "@mastra/core": "^1.11.0" },
    agent:
      'import { Agent } from "@mastra/core/agent";\n\nexport const a = new Agent({ id: "a" });\n',
    added: ["@alexein/sdk@>=0.3.12", "zod@>=3.25"],
    old: ["@mastra/core", "1.5.0", "1.11"],
  },
  {
    name: "ai-sdk",
    template: "ai_sdk/memory.ts.tmpl",
    declared: { ai: "^7.0.0" },
    agent: 'import { generateText } from "ai";\n\nawait generateText({ model, prompt: "hi" });\n',
    added: ["@alexein/sdk@>=0.3.12", "zod@>=3.25"],
    old: ["ai", "6.0.12", "7.0"],
  },
];

const projects: Project[] = [];
afterEach(() => {
  projects.splice(0).forEach((p) => p.remove());
});
afterAll(() => rmSync(GENERATED, { recursive: true, force: true }));

function project(deps: Record<string, string>): Project {
  const p = Project.scratch();
  projects.push(p);
  return p.npm(deps);
}

const text = (p: Project, path: string) => readFileSync(join(p.root, path), "utf8");

describe.each(FRAMEWORKS)("init $name", (f) => {
  const init = (p: Project, given: Parameters<Project["init"]>[0] = {}) =>
    p.init({ framework: f.name, ...given });

  it("writes beside the file that builds the agent, and adds what it imports", async () => {
    const p = project(f.declared).file("src/support/bot.ts", f.agent);

    const [code, console] = await init(p);

    expect(code).toBe(0);
    const written = text(p, "src/support/memory.ts");
    expect(written).toContain(`\`npx @alexein/cli init ${f.name}\` (@alexein/cli ${VERSION})`);
    expect(written).toContain(`from "@alexein/sdk/${f.name}";`);
    expect(written).not.toMatch(/>>>|<<<|\{(version|check)\}/);
    expect(p.ran).toEqual([["npm", "install", ...f.added]]);
    const next = said(console);
    expect(next).toContain('from "./memory.js";');
    expect(next).toContain("dana");
    expect(next).toContain("`npx @alexein/cli doctor` checks it all.");
  });

  it("goes in src/ when it finds nothing that builds an agent, and says so", async () => {
    const p = project(f.declared).file("src/index.ts", "export {};\n");
    const [, console] = await init(p);
    expect(existsSync(join(p.root, "src/memory.ts"))).toBe(true);
    expect(said(console)).toContain("found no file that builds");
  });

  it("stops naming them when several build one and nobody can be asked", async () => {
    const p = project(f.declared).file("a/bot.ts", f.agent).file("b/bot.ts", f.agent);
    const [code, console] = await init(p);
    expect(code).toBe(1);
    expect(said(console)).toMatch(/2 directories build .* \(\.\/a, \.\/b\); name one with --dir/);
  });

  it("does not take a memory file it wrote for an agent", async () => {
    const p = project(f.declared).file("app/bot.ts", f.agent);
    await init(p);
    expect((await init(p, { force: true }))[0]).toBe(0);
    expect(existsSync(join(p.root, "app/memory.ts"))).toBe(true);
  });

  it("stops in a project without it, unless told, and suggests no create", async () => {
    const p = project({});
    const [code, console] = await init(p);
    expect(code).toBe(1);
    expect(said(console)).toContain(`does not use ${NAMES[f.name]};`);
    expect(said(console)).not.toContain("create");
    const [yes] = await init(p, { console: quiet({ yes: true }) });
    expect(yes).toBe(0);
    const everything = Object.entries(MINIMUMS[f.name]!).map(([n, m]) => `${n}@>=${m}`);
    expect(p.ran).toEqual([["npm", "install", ...everything]]);
  });

  it("takes an import of it as enough", async () => {
    const p = project({}).file("bot.ts", f.agent);
    expect((await init(p))[0]).toBe(0);
  });

  it("stops at an old version, with the upgrade", async () => {
    const [name, version, minimum] = f.old;
    const p = project(f.declared).installed({ [name]: version });
    const [code, console] = await init(p);
    expect(code).toBe(1);
    expect(said(console)).toContain(`${name} ${version} (needs >=${minimum})`);
    expect(said(console)).toContain(`npm install '${name}@>=${minimum}'`);
    expect(existsSync(join(p.root, "memory.ts"))).toBe(false);
  });

  it("warns about a key that only reads", async () => {
    const p = project(f.declared);
    p.check = { ok: true, writes: false, detail: "scratch/demo, reads only" };
    const [, console] = await init(p, { key: "tm_read" });
    expect(said(console)).toMatch(/this key only reads: .* need one that writes/);
  });

  it("refuses --graph, which is LangGraph's", async () => {
    const [code, console] = await init(project(f.declared), { graph: "agent" });
    expect(code).toBe(2);
    expect(said(console)).toContain("--graph is for langgraph");
  });

  it("is what the command line runs, and create says to init instead", async () => {
    const p = project(f.declared);
    const cwd = process.cwd();
    process.chdir(p.root);
    try {
      expect(await main(["init", f.name, "--no-install", "--check", "--yes"], quiet())).toBe(0);
      const console = quiet();
      expect(await main(["create", f.name, "my-agent", "--yes"], console)).toBe(2);
      expect(said(console)).toContain(`no project template for "${f.name}"`);
      expect(said(console)).toContain(`For a project you have: npx @alexein/cli init ${f.name}`);
    } finally {
      process.chdir(cwd);
    }
    expect(text(p, "memory.ts")).toContain("export const CHECK = true;");
    expect(existsSync(join(p.root, "my-agent"))).toBe(false);
  });

  it("is checked by doctor: the packages, their versions, and a key that saves", async () => {
    // Each at its minimum, as npm would name it: 0.3.12, 1.11.0, 1.2.28.
    const version = (m: string) => [...m.split("."), "0", "0"].slice(0, 3).join(".");
    const installed = Object.fromEntries(
      Object.entries(MINIMUMS[f.name]!).map(([n, m]) => [n, version(m)]),
    );
    const p = project({ ...f.declared, ...installed })
      .installed(installed)
      .file(".env", `${env.KEY}=tm_x\n`)
      .file(".gitignore", ".env\n")
      .file("memory.ts", readFileSync(writeMemoryFile(GENERATED, f.template), "utf8"))
      .file("bot.ts", f.agent);
    vi.stubEnv(env.KEY, "");
    vi.stubEnv(env.BASE_URL, "");
    const good = async () => ({ ok: true, writes: true, detail: "o/p, reads and writes" });

    const console = quiet();
    expect(await doctor(p.root, console, good)).toBe(0);

    const checked = said(console);
    expect(checked).toContain("✓ memory file memory.ts (written by 0.3.0)");
    expect(checked).toContain(`✓ dependencies: ${Object.keys(MINIMUMS[f.name]!).join(", ")}`);
    expect(checked).toContain("✓ @alexein/sdk 0.3.12");
    expect(checked).toContain(`✓ ${f.old[0]} ${version(f.old[2])}`);
  });
});

describe("doctor, for code that saves", () => {
  const readOnly = async () => ({ ok: true, writes: false, detail: "o/p, reads only" });

  it.each([
    ["langchain's middleware", "langchain", ""],
    ["the AI SDK's middleware", "ai-sdk", ""],
    [
      "Mastra's output processors",
      "mastra",
      "agent = new Agent({ outputProcessors: [memory] });\n",
    ],
  ])("calls out a key that only reads under %s", async (_, name, code) => {
    const f = FRAMEWORKS.find((each) => each.name === name)!;
    const p = project(f.declared)
      .file(".env", `${env.KEY}=tm_x\n`)
      .file(".gitignore", ".env\n")
      .file("memory.ts", readFileSync(writeMemoryFile(GENERATED, f.template), "utf8"))
      .file("bot.ts", code);
    vi.stubEnv(env.KEY, "");
    const console = quiet();
    expect(await doctor(p.root, console, readOnly)).toBe(1);
    expect(said(console)).toContain("only reads, and the project saves");
  });

  it("names init for the framework a project uses, and every one for a project of none", async () => {
    vi.stubEnv(env.KEY, "");
    const console = quiet();
    expect(await doctor(project({ ai: "^7.0.0" }).root, console)).toBe(1);
    expect(said(console)).toContain("run `npx @alexein/cli init ai-sdk`");
    const none = quiet();
    expect(await doctor(project({}).root, none)).toBe(1);
    expect(said(none)).toContain(
      "run `npx @alexein/cli init <framework>`: langgraph, openai-agents, langchain, mastra, ai-sdk",
    );
  });
});

describe("init langchain --tools-only", () => {
  it("is refused: the middleware recalls and remembers", async () => {
    const p = project({ langchain: "^1.6.0" });
    const [code, console] = await p.init({ framework: "langchain", parts: ["tools"] });
    expect(code).toBe(2);
    expect(said(console)).toContain("npx @alexein/cli init langgraph --tools-only");
    expect(existsSync(join(p.root, "memory.ts"))).toBe(false);
  });
});
