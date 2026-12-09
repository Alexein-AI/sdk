/**
 * `@alexein/sdk/mastra` inside Mastra's own agent loop - the AI SDK's mock model standing in for a
 * real one - against a recorded memory API: the processor, the tools, memory being down, and the
 * module-level defaults.
 */

import { Agent } from "@mastra/core/agent";
import { MockMemory } from "@mastra/core/memory";
import {
  MASTRA_RESOURCE_ID_KEY,
  MASTRA_THREAD_ID_KEY,
  RequestContext,
} from "@mastra/core/request-context";
import { createTool } from "@mastra/core/tools";
import { describe, expect, it, vi } from "vitest";
import { z } from "zod";

import { AuthenticationError, ServiceUnavailableError } from "../../src/index.js";
import { AlexeinMemory, UNAVAILABLE } from "../../src/mastra/index.js";
import {
  MEMORY,
  agent,
  calls,
  everyTool,
  load,
  says,
  scripted,
  streaming,
  systemOf,
  rejection,
  toolOutputs,
} from "./mastra.js";
import { REF, SEARCHED, answer, bodies, down, routes, users, wrongKey } from "./recorded.js";

describe("in a run", () => {
  it("recalls before the model and saves the turn after", async () => {
    const { m, sent } = load();
    const model = scripted(says("You live in Lisbon."));
    const result = await agent(m, model).generate("Where do I live?", { memory: MEMORY });

    expect(result.text).toBe("You live in Lisbon.");
    expect(routes(sent)).toEqual(["search", "add"]);
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(sent[0]!.headers["User-Agent"]).toMatch(/ mastra$/);
    expect(bodies(sent, "search")[0]!.query).toBe("Where do I live?");
    const [instructions, recalled] = systemOf(model);
    expect(instructions).toBe("Be brief.");
    expect(recalled).toMatch(/^What you remember about this user/);
    expect(recalled).toContain("- Dana lives in Lisbon.");
    const items = bodies(sent, "add")[0]!.items;
    expect(items.map((i: any) => [i.role, i.text, i.author, i.session])).toEqual([
      ["user", "Where do I live?", undefined, "conv-7"],
      ["assistant", "You live in Lisbon.", "Assistant", "conv-7"],
    ]);
    expect(items[0].id).toMatch(/^[0-9a-f-]{36}$/); // Mastra's message ids
    expect(items[1].id).toMatch(/^[0-9a-f-]{36}$/);
    expect(items[1].id).not.toBe(items[0].id);
  });

  it("works beside a Mastra Memory, and never lands in its thread", async () => {
    const { m, sent } = load();
    const thread = new MockMemory();
    const model = scripted(says("Hello."), says("Lisbon."));
    const assistant = agent(m, model, { memory: thread });
    for (const input of ["Hi", "Where do I live?"]) {
      await assistant.generate(input, { memory: MEMORY });
    }
    const kept = await thread.recall({ threadId: "conv-7", resourceId: "dana" });
    expect(kept.messages.map((message) => message.role)).toEqual([
      "user",
      "assistant",
      "user",
      "assistant",
    ]);
    expect(JSON.stringify(kept.messages)).not.toContain("Dana lives in Lisbon.");
    expect(bodies(sent, "search").map((b) => b.query)).toEqual(["Hi", "Where do I live?"]);
    expect(bodies(sent, "add")[1]!.items[0].text).toBe("Where do I live?");
    const second = model.doGenerateCalls[1]!.prompt.filter((message) => message.role === "system");
    expect(second).toHaveLength(2); // the instructions and this turn's memory, once
  });

  it("searches once in a tool loop, and every call has the memory", async () => {
    const { m, sent } = load();
    const model = scripted(calls(["memory_open", { ref: REF }, "c1"]), says("Lisbon."));
    await agent(m, model, { tools: m.tools() }).generate("Where do I live?", { memory: MEMORY });

    expect(routes(sent)).toEqual(["search", "open", "add"]);
    for (const call of [0, 1]) expect(systemOf(model, call)[1]).toContain("Lisbon");
    expect(bodies(sent, "add")[0]!.items[1].text).toBe("Lisbon.");
  });

  it("remembers a stream once it has finished", async () => {
    const { m, sent } = load();
    const model = streaming("You live in Lisbon.");
    const stream = await agent(m, model).stream("Where do I live?", { memory: MEMORY });

    expect(await stream.text).toBe("You live in Lisbon.");
    expect(routes(sent)).toEqual(["search", "add"]); // saved before the text resolves
    expect(String(model.doStreamCalls[0]!.prompt[1]!.content)).toContain("Dana lives in Lisbon.");
    expect(bodies(sent, "add")[0]!.items[1].text).toBe("You live in Lisbon.");
  });

  it("takes the user from the request context before the call's options", async () => {
    const { m, sent } = load();
    const requestContext = new RequestContext([[MASTRA_RESOURCE_ID_KEY, "signed-in"]]);
    await agent(m, scripted(says("Hi."))).generate("Hi", { requestContext });
    expect(users(sent)).toEqual(new Set(["signed-in"]));
    expect(bodies(sent, "add")[0]!.items[0].session).toBeUndefined();
  });

  it("takes the conversation from the request context too, as server code sets both", async () => {
    const { m, sent } = load();
    const requestContext = new RequestContext([
      [MASTRA_RESOURCE_ID_KEY, "signed-in"],
      [MASTRA_THREAD_ID_KEY, "conv-9"],
    ]);
    await agent(m, scripted(says("Hi."))).generate("Hi", { requestContext });
    expect(users(sent)).toEqual(new Set(["signed-in"]));
    expect(bodies(sent, "add")[0]!.items.map((i: { session?: string }) => i.session)).toEqual([
      "conv-9",
      "conv-9",
    ]);
  });

  it("must know whose memory it is, and asks nothing until it does", async () => {
    const { m, sent } = load();
    const run = agent(m, scripted(says("Hi."))).generate("Hi");
    expect((await rejection(run)).message).toMatch(/whose memory/);
    expect(sent).toEqual([]);
  });

  it("saves nothing from a turn that ends on a tool call", async () => {
    const { m, sent } = load();
    const model = scripted(calls(["memory_search", { query: "home" }, "c1"]));
    await agent(m, model, { tools: m.tools() }).generate("Where do I live?", {
      memory: MEMORY,
      maxSteps: 1,
    });
    expect(routes(sent)).toEqual(["search", "search"]);
  });

  it("saves nothing from a turn paused for an approval", async () => {
    const { m, sent } = load();
    const pay = createTool({
      id: "pay",
      description: "Pay a bill.",
      inputSchema: z.object({}),
      requireApproval: true,
      execute: async () => "Paid.",
    });
    const model = scripted(calls(["pay", {}, "c1"]), says("Paid."));
    const result = await agent(m, model, { tools: { pay } }).generate("Pay my bill", {
      memory: MEMORY,
    });
    expect(result.finishReason).toBe("suspended");
    expect(routes(sent)).toEqual(["search"]);
  });

  it("searches a long message by its end", async () => {
    const { m, sent } = load();
    const long = "x".repeat(2500) + " Where do I live?";
    await agent(m, scripted(says("Lisbon."))).generate(long, { memory: MEMORY });
    const query: string = bodies(sent, "search")[0]!.query;
    expect(query.length).toBe(2000);
    expect(query.endsWith("Where do I live?")).toBe(true);
  });

  it("adds nothing to the prompt when memory holds nothing", async () => {
    const empty = (route: string) =>
      route === "search" ? Response.json({ ...SEARCHED, memories: [] }) : answer(route);
    const { m } = load(empty);
    const model = scripted(says("Hi."));
    await agent(m, model).generate("Hi", { memory: MEMORY });
    expect(systemOf(model)).toEqual(["Be brief."]);
  });
});

/** An agent with only the tools, run once with a model that calls each of them. */
async function withTools(m: AlexeinMemory, options: object = { memory: MEMORY }) {
  const model = everyTool();
  const tools = new Agent({
    id: "a",
    name: "A",
    instructions: "Be brief.",
    model,
    tools: m.tools({ write: true }),
  });
  await tools.generate("x", options);
  return toolOutputs(model);
}

describe("the tools", () => {
  it("take the user from the run, never from the model", async () => {
    const { m, sent } = load();
    const outputs = await withTools(m);
    expect(outputs.c1).toContain("- Dana lives in Lisbon.");
    expect(outputs.c1).toContain(`memory_open:\n- mem_5pQ1zX8gHd2\n- ${REF}`);
    expect(outputs.c2).toBe("2026-10-01: Dana: I moved to Lisbon.");
    expect(outputs.c3).toBe("Saved.");
    expect(users(sent)).toEqual(new Set(["dana"]));
    expect(bodies(sent, "add")[0]!.items).toEqual([
      { text: "Prefers trains.", kind: "note", session: "conv-7" },
    ]);
    for (const t of Object.values(m.tools({ write: true }))) {
      expect(JSON.stringify(t.inputSchema)).not.toMatch(/user|resource/i);
    }
    expect(Object.keys(m.tools())).toEqual(["memory_search", "memory_open"]);
  });

  it("tell the model when the run has no user, and ask memory nothing", async () => {
    const { m, sent } = load();
    const outputs = await withTools(m, {});
    for (const said of Object.values(outputs)) expect(said).toMatch(/whose memory/);
    expect(sent).toEqual([]);
  });
});

describe("memory being down", () => {
  it("lets a turn go ahead without it", async () => {
    const { m, sent } = load(down);
    const model = scripted(says("Still here."));
    const result = await agent(m, model).generate("Where do I live?", { memory: MEMORY });
    expect(result.text).toBe("Still here.");
    expect(systemOf(model)).toEqual(["Be brief."]);
    expect(routes(sent).at(-1)).toBe("add"); // tried, failed open
  });

  it("tells the model through the tools", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { m } = load(down);
    expect(new Set(Object.values(await withTools(m)))).toEqual(new Set([UNAVAILABLE]));
    expect(warn).toHaveBeenCalled();
  });

  it("throws when strict", async () => {
    const { m } = load(down, { failOpen: false, strict: true });
    const run = agent(m, scripted(says("Hi."))).generate("Hi", { memory: MEMORY });
    expect(await rejection(run)).toMatchObject({ name: ServiceUnavailableError.name, status: 503 });
  });

  it("throws on a wrong key even so", async () => {
    const { m } = load(wrongKey);
    const run = agent(m, scripted(says("Hi."))).generate("Hi", { memory: MEMORY });
    expect(await rejection(run)).toMatchObject({ name: AuthenticationError.name, status: 401 });
  });
});

describe("module-level defaults", () => {
  it("need no key to import, and make one AlexeinMemory from the environment", async () => {
    vi.stubEnv("ALEXEIN_API_KEY", "");
    vi.resetModules();
    const mastra = await import("../../src/mastra/index.js");
    expect(() => mastra.memoryTools()).not.toThrow();

    vi.stubEnv("ALEXEIN_API_KEY", "ak_env");
    const fetch = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) =>
      String(input).endsWith("/search") ? Response.json(SEARCHED) : Response.json({}),
    );
    vi.stubGlobal("fetch", fetch);
    const model = scripted(says("Lisbon."));
    await agent(mastra.defaultMemory(), model).generate("Where?", { memory: MEMORY });
    expect(systemOf(model)[1]).toContain("Dana lives in Lisbon.");
    expect(Object.keys(mastra.memoryTools({ write: true }))).toHaveLength(3);
    expect(mastra.defaultMemory().client.integration).toBe("mastra");
    const sentTo = fetch.mock.calls.map(([input]) => new URL(String(input)).pathname);
    expect(sentTo).toEqual(["/v2/memory/search", "/v2/memory/add"]);
  });
});
