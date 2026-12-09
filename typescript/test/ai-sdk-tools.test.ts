/**
 * `alexeinTools` from `@alexein/sdk/ai-sdk` inside the real AI SDK, its mock model calling them,
 * against a recorded memory API.
 */

import { generateText, isStepCount } from "ai";
import { MockLanguageModelV4 } from "ai/test";
import { describe, expect, it, vi } from "vitest";

import { UNAVAILABLE, alexeinTools } from "../src/ai-sdk/index.js";
import type { Memory } from "../src/index.js";
import {
  REF,
  SEARCHED,
  answer,
  bodies,
  down,
  recorded,
  users,
  wrongKey,
} from "./integrations/recorded.js";

const USAGE = {
  inputTokens: { total: 10, noCache: 10, cacheRead: undefined, cacheWrite: undefined },
  outputTokens: { total: 5, text: 5, reasoning: undefined },
};

/** A model that calls every tool once, then answers. */
function everyTool() {
  return new MockLanguageModelV4({
    doGenerate: [
      {
        content: [
          ["memory_search", { query: "home" }, "c1"],
          ["memory_open", { ref: REF }, "c2"],
          ["memory_add", { text: "Prefers trains." }, "c3"],
        ].map(([toolName, input, toolCallId]) => ({
          type: "tool-call",
          toolCallId,
          toolName,
          input: JSON.stringify(input),
        })),
        finishReason: { unified: "tool-calls", raw: "tool_use" },
        usage: USAGE,
        warnings: [],
      },
      {
        content: [{ type: "text", text: "Done." }],
        finishReason: { unified: "stop", raw: "stop" },
        usage: USAGE,
        warnings: [],
      },
    ] as any,
  });
}

/** One call in which the model uses every tool: what each answered, as the model was given it. */
async function outputs(
  memory: Memory | undefined,
  options: { write?: boolean; strict?: boolean } = {},
) {
  const model = everyTool();
  const tools = memory
    ? alexeinTools(memory, { userId: "dana", session: "conv-7", write: true, ...options })
    : alexeinTools({ userId: "dana", session: "conv-7", write: true, ...options });
  const { text } = await generateText({ model, tools, prompt: "x", stopWhen: isStepCount(3) });
  expect(text).toBe("Done."); // the call goes on, whatever the tools answered
  const results = model.doGenerateCalls[1]!.prompt.flatMap((m) =>
    m.role === "tool" ? m.content : [],
  ) as any[];
  return Object.fromEntries(results.map((r) => [r.toolCallId, r.output]));
}

describe("alexeinTools", () => {
  it("search, open and add for the user your code names, never the model", async () => {
    const { memory, sent } = recorded(answer, "ai-sdk");
    const said = await outputs(memory);
    expect(said.c1.value).toContain("- Dana lives in Lisbon.");
    expect(said.c1.value).toContain(`memory_open:\n- mem_5pQ1zX8gHd2\n- ${REF}`);
    expect(said.c2.value).toBe("2026-10-01: Dana: I moved to Lisbon.");
    expect(said.c3.value).toBe("Saved.");
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(sent[0]!.headers["User-Agent"]).toMatch(/ ai-sdk$/);
    expect(bodies(sent, "add")[0]!.items).toEqual([
      { text: "Prefers trains.", kind: "note", session: "conv-7" },
    ]);
    const tools = alexeinTools(memory, { userId: "dana", write: true });
    expect(tools.memory_add.description).toMatch(/^Remember something/);
    for (const t of Object.values(tools)) {
      expect(JSON.stringify(t.inputSchema)).not.toMatch(/user/i);
    }
    expect(Object.keys(alexeinTools(memory, { userId: "dana" }))).toEqual([
      "memory_search",
      "memory_open",
    ]);
  });

  it("are read-only unless asked to write", async () => {
    const { memory } = recorded(answer, "ai-sdk");
    const said = await outputs(memory, { write: false });
    expect(said.c3).toMatchObject({ type: "error-text" }); // no such tool
  });

  it("refuse an app user id the API would not take, before anything is sent", () => {
    const { memory, sent } = recorded(answer, "ai-sdk");
    expect(() => alexeinTools(memory, { userId: " dana" })).toThrow(RangeError);
    expect(sent).toEqual([]);
  });

  it("tell the model when memory is down, and the call goes on", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { memory } = recorded(down, "ai-sdk");
    const said = await outputs(memory);
    expect(new Set(Object.values(said).map((o: any) => o.value))).toEqual(new Set([UNAVAILABLE]));
    expect(warn).toHaveBeenCalled();
  });

  it("throw when strict, which the AI SDK hands the model as the tool's error", async () => {
    const { memory } = recorded(down, "ai-sdk", false);
    const said = await outputs(memory, { strict: true });
    for (const output of Object.values(said)) {
      expect(output).toMatchObject({ type: "error-text", value: expect.stringMatching(/503/) });
    }
  });

  it("throw on a wrong key even so", async () => {
    const { memory } = recorded(wrongKey, "ai-sdk");
    const said = await outputs(memory);
    expect(said.c1).toMatchObject({ type: "error-text", value: expect.stringMatching(/bad key/) });
  });

  it("need no key to import, and make one client for the process from the environment", async () => {
    vi.stubEnv("ALEXEIN_API_KEY", "");
    vi.resetModules();
    const aiSdk = await import("../src/ai-sdk/index.js");

    vi.stubEnv("ALEXEIN_API_KEY", "ak_env");
    const fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      expect(new Headers(init?.headers).get("User-Agent")).toMatch(/ ai-sdk$/);
      return String(input).endsWith("/search") ? Response.json(SEARCHED) : Response.json({});
    });
    vi.stubGlobal("fetch", fetch);
    const said = await outputs(undefined);
    expect(said.c1.value).toContain("Dana lives in Lisbon.");
    const tools = aiSdk.alexeinTools({ userId: "dana" });
    await tools.memory_search.execute!({ query: "home" }, { toolCallId: "x", messages: [] } as any);
    expect(fetch).toHaveBeenCalledTimes(4);
  });
});
