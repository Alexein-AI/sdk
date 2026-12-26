/**
 * The `memory.ts` that `npx @alexein/cli init langchain | mastra | ai-sdk` writes, imported as
 * written - its client made from its own settings - and run inside the framework: LangChain's
 * `createAgent` with its fake chat model, a Mastra `Agent` and the AI SDK's `generateText` with the
 * AI SDK's mock model, through the real `@alexein/sdk`, against a recorded memory API. And checked
 * as a developer's project would check it: strict TypeScript, and prettier at its defaults.
 *
 * Mastra and the AI SDK 7 need Node 22: on Node 20 their runs are skipped, and their files are
 * still type-checked.
 */

import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

import { AuthenticationError, ServiceUnavailableError } from "@alexein/sdk";
import { AIMessage, type BaseMessage, HumanMessage, SystemMessage } from "@langchain/core/messages";
import { fakeModel } from "@langchain/core/testing";
import { createAgent } from "langchain";
import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";

import { GENERATED as GENERATED_BY } from "../src/project.js";
import { GENERATED as ALL_GENERATED } from "./helpers.js";
import {
  answer,
  bodies,
  down,
  loadMemoryFile,
  type Respond,
  routes,
  users,
  wrongKey,
  type Written,
  writeMemoryFile,
} from "./recorded.js";

/** This file's own corner, so files running in parallel never remove each other's. */
const GENERATED = ALL_GENERATED + "frameworks-template/";
const NODE_22 = Number(process.versions.node.split(".")[0]) >= 22;

beforeAll(() => mkdirSync(GENERATED, { recursive: true }));
afterAll(() => rmSync(GENERATED, { recursive: true, force: true }));

const TEMPLATES = {
  langchain: "langchain/memory.ts.tmpl",
  mastra: "mastra/memory.ts.tmpl",
  "ai-sdk": "ai_sdk/memory.ts.tmpl",
} as const;
type Framework = keyof typeof TEMPLATES;

const load = (framework: Framework, respond: Respond = answer, written: Written = {}) =>
  loadMemoryFile(GENERATED, TEMPLATES[framework], respond, written);
type Module = Record<string, any>;

const STRICT: Written = { edits: [["STRICT = false", "STRICT = true"]] };

/** The file as written, imported fresh with no key set. */
async function withoutKey(framework: Framework, written: Written = {}): Promise<Module> {
  vi.stubEnv("ALEXEIN_API_KEY", "");
  const path = writeMemoryFile(GENERATED, TEMPLATES[framework], written);
  return import(pathToFileURL(path).href);
}

describe.each(Object.keys(TEMPLATES) as Framework[])("the file for %s", (framework) => {
  it("is short, says what wrote it, and imports everything from @alexein/sdk", async () => {
    const path = writeMemoryFile(GENERATED, TEMPLATES[framework]);
    const text = readFileSync(path, "utf8");
    expect(text.split("\n").length).toBeLessThanOrEqual(60);
    expect(GENERATED_BY.exec(text)?.slice(1)).toEqual([framework, "0.3.0"]);
    const imports = [...text.matchAll(/^(?:import|export) .*? from "([^"]+)";$/gms)].map(
      (i) => i[1]!,
    );
    expect(imports.every((i) => i.startsWith("@alexein/sdk"))).toBe(true);
    expect(text).toContain("export const FAST = true;");
    for (const setting of ["STRICT = false", "MAX_CHARS = 4000", "TIMEOUT = 10_000"])
      expect(text).toContain(setting);
  });
});

// ------------------------------------------------------------------------------- LangChain --

const RUN = { context: { user_id: "dana" }, configurable: { thread_id: "t-1" } };

async function agentTurn(m: Module) {
  const model = fakeModel().respond(new AIMessage({ content: "You live in Lisbon.", id: "ai-1" }));
  const agent = createAgent({
    model,
    systemPrompt: "Be brief.",
    middleware: [m.memory],
    contextSchema: m.MemoryContext,
  });
  const out = await agent.invoke(
    { messages: [new HumanMessage({ content: "Where do I live?", id: "h-1" })] },
    RUN,
  );
  const first: BaseMessage | undefined = model.calls[0]?.messages[0];
  return { out, system: first && SystemMessage.isInstance(first) ? first.text : "" };
}

describe("langchain: the middleware in createAgent", () => {
  it("recalls before the model and saves the turn after, for the run's user", async () => {
    const { module: m, sent } = await load("langchain", answer, { fast: false });

    const { out, system } = await agentTurn(m);

    expect(out.messages.at(-1)!.text).toBe("You live in Lisbon.");
    expect(routes(sent)).toEqual(["search", "add"]);
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(sent[0]!.headers["User-Agent"]).toMatch(/^alexein-js\/\S+ langchain$/);
    expect(bodies(sent, "search")[0]).toEqual({ query: "Where do I live?", fast: false });
    expect(system).toMatch(/^Be brief\.\n\n/);
    expect(system).toContain("- Dana lives in Lisbon.");
    expect(bodies(sent, "add")[0]!.items).toEqual([
      { session: "t-1", id: "h-1", role: "user", text: "Where do I live?" },
      { session: "t-1", id: "ai-1", role: "assistant", text: "You live in Lisbon." },
    ]);
  });

  it("gives the model the reading tools, and none with --nodes-only", async () => {
    const { module: m } = await load("langchain");
    expect(m.memory.tools.map((t: any) => t.name)).toEqual(["memory_search", "memory_open"]);
    const { module: nodes } = await load("langchain", answer, { parts: ["nodes"] });
    expect(nodes.memory.tools).toEqual([]);
  });

  it("imports with no key, and asks for one on first use", async () => {
    const m = await withoutKey("langchain");
    await expect(agentTurn(m)).rejects.toThrow(/ALEXEIN_API_KEY/);
  });

  it("goes on while memory is down, and throws with STRICT = true or a wrong key", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { module: m } = await load("langchain", down);
    expect((await agentTurn(m)).out.messages.at(-1)!.text).toBe("You live in Lisbon.");
    const { module: strict } = await load("langchain", down, STRICT);
    await expect(agentTurn(strict)).rejects.toBeInstanceOf(ServiceUnavailableError);
    const { module: wrong } = await load("langchain", wrongKey);
    await expect(agentTurn(wrong)).rejects.toBeInstanceOf(AuthenticationError);
  });
});

// ------------------------------------------------------------------- Mastra and the AI SDK --

const USAGE = {
  inputTokens: { total: 10, noCache: 10, cacheRead: undefined, cacheWrite: undefined },
  outputTokens: { total: 5, text: 5, reasoning: undefined },
};

/** The AI SDK's mock model, answering every call with "You live in Lisbon.". */
async function mockModel() {
  const { MockLanguageModelV4 } = await import("ai/test");
  return new MockLanguageModelV4({
    doGenerate: async () => ({
      content: [{ type: "text", text: "You live in Lisbon." }],
      finishReason: { unified: "stop", raw: "stop" },
      usage: USAGE,
      warnings: [],
    }),
  });
}

type Mock = Awaited<ReturnType<typeof mockModel>>;
const systemOf = (model: Mock): string =>
  model.doGenerateCalls[0]!.prompt.flatMap((p) => (p.role === "system" ? [p.content] : [])).join(
    "\n",
  );

async function mastraTurn(m: Module) {
  const { Agent } = await import("@mastra/core/agent");
  const model = await mockModel();
  const agent = new Agent({
    id: "assistant",
    name: "Assistant",
    instructions: "Be brief.",
    model,
    inputProcessors: [m.memory],
    outputProcessors: [m.memory],
    tools: m.memory.tools(),
  });
  const result = await agent.generate("Where do I live?", {
    memory: { resource: "dana", thread: "conv-7" },
  });
  return { result, model };
}

/** What a Mastra run threw from memory, at the end of the `cause` chain Mastra wraps it in. */
async function rejection(run: Promise<unknown>): Promise<any> {
  const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
  try {
    await run;
  } catch (error) {
    let cause: any = error;
    while (cause?.cause) cause = cause.cause;
    return cause;
  } finally {
    quiet.mockRestore();
  }
  throw new Error("the run did not throw");
}

describe.skipIf(!NODE_22)("mastra: the processor and tools in an Agent", () => {
  it("recalls before the model and saves the turn after, for the call's resource", async () => {
    const { module: m, sent } = await load("mastra");

    const { result, model } = await mastraTurn(m);

    expect(result.text).toBe("You live in Lisbon.");
    expect(routes(sent)).toEqual(["search", "add"]);
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(sent[0]!.headers["User-Agent"]).toMatch(/ mastra$/);
    expect(bodies(sent, "search")[0]).toEqual({ query: "Where do I live?", fast: true });
    expect(systemOf(model)).toContain("- Dana lives in Lisbon.");
    const items = bodies(sent, "add")[0]!.items;
    expect(items.map((i: any) => [i.role, i.text, i.author, i.session])).toEqual([
      ["user", "Where do I live?", undefined, "conv-7"],
      ["assistant", "You live in Lisbon.", "Assistant", "conv-7"],
    ]);
    expect(Object.keys(m.memory.tools())).toEqual(["memory_search", "memory_open"]);
  });

  it("imports with no key, and asks for one on first use", async () => {
    const m = await withoutKey("mastra");
    expect((await rejection(mastraTurn(m))).message).toMatch(/ALEXEIN_API_KEY/);
  });

  it("goes on while memory is down, and throws with STRICT = true", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { module: m } = await load("mastra", down);
    expect((await mastraTurn(m)).result.text).toBe("You live in Lisbon.");
    const { module: strict } = await load("mastra", down, STRICT);
    expect((await rejection(mastraTurn(strict))).name).toBe("ServiceUnavailableError");
  });
});

async function aiSdkTurn(m: Module) {
  const { generateText, wrapLanguageModel } = await import("ai");
  const mock = await mockModel();
  const middleware = m.memoryMiddleware("dana", "conv-7");
  const model = wrapLanguageModel({ model: mock, middleware });
  const tools = m.memoryTools("dana", "conv-7");
  const { text } = await generateText({
    model,
    tools,
    system: "Be brief.",
    prompt: "Where do I live?",
  });
  await middleware.alexein.flush();
  return { text, mock };
}

describe.skipIf(!NODE_22)("ai-sdk: the middleware and tools in generateText", () => {
  it("recalls before the call and saves the exchange after, for the user your code names", async () => {
    const { module: m, sent } = await load("ai-sdk");

    const { text, mock } = await aiSdkTurn(m);

    expect(text).toBe("You live in Lisbon.");
    expect(routes(sent)).toEqual(["search", "add"]);
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(sent[0]!.headers["User-Agent"]).toMatch(/ ai-sdk$/);
    expect(systemOf(mock)).toMatch(/^Be brief\.\n\n/);
    expect(systemOf(mock)).toContain("</memory>");
    const items = bodies(sent, "add")[0]!.items;
    expect(items.map((i: any) => [i.role, i.text, i.session])).toEqual([
      ["user", "Where do I live?", "conv-7"],
      ["assistant", "You live in Lisbon.", "conv-7"],
    ]);
  });

  it("gives the tools its settings, and memory_add only with --tools-only", async () => {
    const { module: m, sent } = await load("ai-sdk", answer, {
      fast: false,
      edits: [["MAX_CHARS = 4000", "MAX_CHARS = 30"]],
    });
    const tools = m.memoryTools("dana");
    expect(Object.keys(tools)).toEqual(["memory_search", "memory_open"]);
    const found = await tools.memory_search.execute({ query: "home" }, { toolCallId: "c1" });
    expect(found).toMatch(/^- Dana lives in Lisbon\./);
    expect(found).not.toContain("I moved"); // 30 characters hold the first memory alone
    expect(bodies(sent, "search")[0]).toEqual({ query: "home", fast: false });
    const { module: only } = await load("ai-sdk", answer, { parts: ["tools"] });
    expect(only.memoryMiddleware).toBeUndefined();
    const every = Object.keys(only.memoryTools("dana"));
    expect(every).toEqual(["memory_search", "memory_open", "memory_add"]);
  });

  it("imports with no key, and asks for one on first use", async () => {
    const m = await withoutKey("ai-sdk");
    expect(() => m.memoryTools("dana")).toThrow(/ALEXEIN_API_KEY/);
  });

  it("goes on while memory is down; with STRICT = true a tool throws", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { module: m } = await load("ai-sdk", down);
    expect((await aiSdkTurn(m)).text).toBe("You live in Lisbon.");
    const { module: strict } = await load("ai-sdk", down, STRICT);
    expect((await aiSdkTurn(strict)).text).toBe("You live in Lisbon."); // the middleware never throws
    const search = strict.memoryTools("dana").memory_search;
    await expect(search.execute({ query: "home" }, { toolCallId: "c1" })).rejects.toBeInstanceOf(
      ServiceUnavailableError,
    );
  });
});

// ----------------------------------------------------------------------- clean as written --

/** Every framework's presets, in a project of their own, through `tsc --strict` and prettier. */
describe("clean as written", () => {
  const PRESETS: [Framework, string[]][] = [
    ["langchain", ["nodes", "tools"]],
    ["langchain", ["nodes"]],
    ["mastra", ["nodes", "tools"]],
    ["mastra", ["nodes"]],
    ["mastra", ["tools"]],
    ["ai-sdk", ["nodes", "tools"]],
    ["ai-sdk", ["nodes"]],
    ["ai-sdk", ["tools"]],
  ];

  it.each(PRESETS)("%s passes strict TypeScript and prettier: %j", (framework, parts) => {
    const path = writeMemoryFile(GENERATED, TEMPLATES[framework], { parts });
    const dir = join(path, "..");
    writeFileSync(
      join(dir, "tsconfig.json"),
      JSON.stringify({
        compilerOptions: {
          target: "ES2023",
          module: "NodeNext",
          moduleResolution: "NodeNext",
          strict: true,
          noUncheckedIndexedAccess: true,
          noEmit: true,
          skipLibCheck: true,
          types: ["node"],
        },
        include: ["memory.ts"],
      }),
    );
    execFileSync("npx", ["tsc", "-p", join(dir, "tsconfig.json")], { stdio: "pipe" });
    execFileSync(
      "npx",
      ["prettier", "--no-config", "--ignore-path", "/dev/null", "--check", path],
      { stdio: "pipe" },
    );
  });
});
