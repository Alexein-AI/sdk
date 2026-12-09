/**
 * An `AlexeinMemory` over a recorded client, and Mastra agents run with it on the AI SDK's mock
 * model, for the tests.
 */

import { Agent } from "@mastra/core/agent";
import { simulateReadableStream } from "ai";
import { MockLanguageModelV4 } from "ai/test";
import { vi } from "vitest";

import { AlexeinMemory } from "../../src/mastra/index.js";
import { type Respond, answer, recorded } from "./recorded.js";

export function load(respond: Respond = answer, { failOpen = true, strict = false } = {}) {
  const { memory, sent } = recorded(respond, "mastra", failOpen);
  return { m: new AlexeinMemory(memory, { strict }), sent };
}

export const MEMORY = { resource: "dana", thread: "conv-7" };

const USAGE = {
  inputTokens: { total: 10, noCache: 10, cacheRead: undefined, cacheWrite: undefined },
  outputTokens: { total: 5, text: 5, reasoning: undefined },
};

type Step = ReturnType<typeof says>;

/** A step that answers in words. */
export const says = (text: string) => ({
  content: [{ type: "text", text }] as any[],
  finishReason: { unified: "stop", raw: "stop" } as any,
  usage: USAGE,
  warnings: [],
});

/** A step that calls tools, each `[name, input, id]`. */
export const calls = (...wanted: [string, object, string][]): Step => ({
  content: wanted.map(([toolName, input, toolCallId]) => ({
    type: "tool-call",
    toolCallId,
    toolName,
    input: JSON.stringify(input),
  })),
  finishReason: { unified: "tool-calls", raw: "tool_use" },
  usage: USAGE,
  warnings: [],
});

/** A model that answers each call with the next step, and keeps what it was asked. */
export const scripted = (...steps: Step[]) => new MockLanguageModelV4({ doGenerate: steps as any });

/** A model that streams `text` in two pieces. */
export function streaming(text: string) {
  const half = Math.floor(text.length / 2);
  return new MockLanguageModelV4({
    doStream: async () => ({
      stream: simulateReadableStream({
        chunks: [
          { type: "text-start", id: "t" },
          { type: "text-delta", id: "t", delta: text.slice(0, half) },
          { type: "text-delta", id: "t", delta: text.slice(half) },
          { type: "text-end", id: "t" },
          { type: "finish", finishReason: { unified: "stop", raw: "stop" }, usage: USAGE },
        ],
      }),
    }),
  });
}

/** An agent with memory as its processors, and `extra` (tools, say). */
export function agent(m: AlexeinMemory, model: MockLanguageModelV4, extra = {}) {
  return new Agent({
    id: "assistant",
    name: "Assistant",
    instructions: "Be brief.",
    model,
    inputProcessors: [m],
    outputProcessors: [m],
    ...extra,
  });
}

/** The system messages of a model call, in order. */
export const systemOf = (model: MockLanguageModelV4, call = 0): string[] =>
  model.doGenerateCalls[call]!.prompt.flatMap((m) => (m.role === "system" ? [m.content] : []));

/** What each tool call answered, by its call id, as the model was given it. */
export function toolOutputs(model: MockLanguageModelV4, call = 1): Record<string, string> {
  const results = model.doGenerateCalls[call]!.prompt.flatMap((m) =>
    m.role === "tool" ? m.content : [],
  ) as any[];
  return Object.fromEntries(results.map((r) => [r.toolCallId, r.output.value]));
}

/** A model that calls every tool once, then stops. */
export const everyTool = () =>
  scripted(
    calls(
      ["memory_search", { query: "home" }, "c1"],
      ["memory_open", { ref: "mem_9fK2xQ7aLp3" }, "c2"],
      ["memory_add", { text: "Prefers trains." }, "c3"],
    ),
    says("Done."),
  );

/**
 * What a run threw from memory: Mastra wraps a processor's error in errors of its own and copies
 * it, as a plain object with its `name` and fields, to the end of their `cause` chain. Mastra logs
 * it too, which is kept out of the test output.
 */
export async function rejection(run: Promise<unknown>): Promise<any> {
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
  throw new Error("expected the run to throw");
}
