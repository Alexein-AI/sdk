/**
 * Long-term memory for a LangChain.js agent, from Alexein: an agent middleware for `createAgent`.
 *
 * ```ts
 * import { createAgent } from "langchain";
 * import { alexeinMiddleware } from "@alexein/sdk/langchain";
 *
 * const agent = createAgent({ model, tools, middleware: [alexeinMiddleware()] });
 * await agent.invoke(
 *   { messages: [{ role: "user", content: "Where do I live?" }] },
 *   { context: { user_id: "dana" }, configurable: { thread_id: "conv-7" } },
 * );
 * ```
 *
 * Once a run, before the agent starts, memory is searched with the user's latest message; what it
 * finds is added to the system prompt of every model call in that run, quoted, and never to the
 * messages, so it is not saved in your history or checkpoints. After the run, the user's message
 * and the agent's final answer are saved. The model also gets `memory_search` and `memory_open`
 * (and `memory_add` with `write: true`) to call when it decides to.
 *
 * Whose memory is read is decided by your code, never by a model: the run's `context.user_id`
 * (a tool also reads `configurable.user_id`). The thread id is the session what is saved belongs
 * to. Middleware that sets the system prompt itself (`dynamicSystemPromptMiddleware`) goes before
 * this one in the list, so memory is added to its prompt rather than replaced by it. Needs
 * `langchain` 1.2.28 or later.
 */

import { SystemMessage } from "@langchain/core/messages";
import { createMiddleware } from "langchain";
import { z } from "zod";

import type { Memory } from "../client.js";
import {
  type IntegrationOptions,
  isClient,
  outageAnswer,
  quotedBlock,
} from "../integrations/shared.js";
import { AlexeinMemory, MemoryContext, type RunConfig, userIdOf } from "../langgraph/index.js";

export { NOTHING_FOUND, NOTHING_YET, UNAVAILABLE } from "../integrations/shared.js";
export { MemoryContext } from "../langgraph/index.js";

/** What `alexeinMiddleware` takes besides its client. */
export interface AlexeinMiddlewareOptions extends IntegrationOptions {
  /** Give the model `memory_search` and `memory_open`. Default true. */
  tools?: boolean;
  /** Give the model `memory_add` as well. Default false. */
  write?: boolean;
}

/** `@alexein/sdk/langgraph`'s memory, as an agent's middleware runs it. */
class AgentMemory extends AlexeinMemory {
  protected static override readonly integration: string = "langchain";
}

/** A system message with `block` after what it says (one more part, if it is in parts). */
function withBlock(given: SystemMessage, block: string): SystemMessage {
  if (!given.text) return new SystemMessage(block);
  const text = `\n\n${block}`;
  return typeof given.content === "string"
    ? given.concat(text)
    : given.concat(new SystemMessage({ content: [{ type: "text", text }] }));
}

/**
 * Memory for `createAgent`: recall before the model, the turn saved after the run, and the memory
 * tools. `client` defaults to one made on first use: fail-open unless `strict`, a 10 s timeout,
 * from ALEXEIN_API_KEY. An outage lets the run go on without memory unless `strict`; a wrong key
 * throws either way.
 */
export function alexeinMiddleware(
  client?: Memory | AlexeinMiddlewareOptions,
  options: AlexeinMiddlewareOptions = {},
) {
  const settings = isClient(client) ? options : { ...client, ...options };
  const memory = new AgentMemory(isClient(client) ? client : undefined, settings);
  const tools = settings.tools === false ? [] : memory.tools({ write: settings.write ?? false });

  // An outage, or a client that does not fail open, is ridden out unless strict.
  const riding = async <T>(work: () => Promise<T>, otherwise: T): Promise<T> => {
    try {
      return await work();
    } catch (error) {
      outageAnswer(error, memory.strict);
      return otherwise;
    }
  };

  return createMiddleware({
    name: "AlexeinMiddleware",
    // Underscored: private to the middleware, never in the agent's input or output.
    stateSchema: z.object({ _alexeinMemory: z.string().optional() }),
    contextSchema: MemoryContext,
    tools,
    beforeAgent: async (state, runtime) => {
      const run = runtime as RunConfig;
      userIdOf(run); // first: a run with no user says so, whatever else is missing
      const found = await riding(async () => (await memory.recall(state, run)).memory, "");
      return { _alexeinMemory: found };
    },
    wrapModelCall: (request, handler) => {
      const block = quotedBlock(request.state._alexeinMemory ?? "");
      if (!block) return handler(request);
      return handler({ ...request, systemMessage: withBlock(request.systemMessage, block) });
    },
    afterAgent: async (state, runtime) => {
      await riding(() => memory.remember(state, runtime as RunConfig), {});
    },
  });
}
