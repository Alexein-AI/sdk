/**
 * Long-term memory for Mastra agents, from Alexein: a processor and three tools.
 *
 * ```ts
 * import { Agent } from "@mastra/core/agent";
 * import { AlexeinMemory } from "@alexein/sdk/mastra";
 *
 * const memory = new AlexeinMemory(); // or new AlexeinMemory(client, { check, maxChars, strict })
 * const agent = new Agent({
 *   id: "assistant",
 *   name: "Assistant",
 *   instructions: "Be brief.",
 *   model,
 *   inputProcessors: [memory], // recall, before the model
 *   outputProcessors: [memory], // remember, after the turn
 *   tools: memory.tools(), // memory_search, memory_open; { write: true } adds memory_add
 * });
 * await agent.generate("Where do I live?", { memory: { resource: "dana", thread: "conv-7" } });
 * ```
 *
 * As an input processor, it searches once a turn with the user's latest message and adds what
 * it finds as a system message, which every model call of the turn sees and which is never
 * saved to the thread. As an output processor, it saves the user's message and the final answer,
 * under the agent's name, once the turn is done (a stream's once it has finished). Whose memory
 * is read is decided by your code, never by a model: the run's resource - `MASTRA_RESOURCE_ID_KEY`
 * in the request context when your middleware sets it, else the call's `memory.resource` - with
 * its thread as the session. It works with or without a Mastra `Memory` on the agent.
 *
 * Needs `@mastra/core` 1.11 or later; the answer is saved under the agent's name from 1.50.
 */

import type { MastraDBMessage } from "@mastra/core/agent";
import type { MessageList } from "@mastra/core/agent/message-list";
import type { ProcessInputArgs, ProcessOutputResultArgs, Processor } from "@mastra/core/processors";
import type { RequestContext } from "@mastra/core/request-context";
import { type ToolExecutionContext, createTool } from "@mastra/core/tools";
import { z } from "zod";

import type { Memory } from "../client.js";
import { NotFoundError } from "../errors.js";
import type { Item } from "../items.js";
import {
  type IntegrationOptions,
  LazyClient,
  SAVED,
  UNAVAILABLE,
  checkOf,
  isClient,
  notFoundAnswer,
  openAnswer,
  outageAnswer,
  promptBlock,
  searchAnswer,
  searchFor,
  stableId,
} from "../integrations/shared.js";
import type { User } from "../user.js";

export { NOTHING_FOUND, NOTHING_YET, UNAVAILABLE } from "../integrations/shared.js";
export type { IntegrationOptions as AlexeinMemoryOptions } from "../integrations/shared.js";

/**
 * `MASTRA_RESOURCE_ID_KEY` and `MASTRA_THREAD_ID_KEY`, which your auth middleware sets in the request
 * context: they win over the call's options, as they do for Mastra.
 */
const RESOURCE_KEY = "mastra__resourceId";
const THREAD_KEY = "mastra__threadId";
/** How a turn ends when it has no answer to save: failed, or paused for a tool's approval. */
const UNANSWERED = new Set(["error", "tool-calls", "suspended"]);

/** Whose memory a run reads, and the conversation it saves to. */
export interface MemoryOwner {
  userId: string;
  session?: string;
}

/** The three tools, by the names the model sees. */
export type MemoryTools = Record<string, ReturnType<typeof createTool>>;

function given(value: unknown): string | undefined {
  return value === undefined || value === null || value === "" ? undefined : String(value);
}

/**
 * The app user and thread a run is for: the request context's `MASTRA_RESOURCE_ID_KEY` and
 * `MASTRA_THREAD_ID_KEY`, else the call's `memory: { resource, thread }`. Never the model.
 */
export function ownerOf(
  requestContext: RequestContext | undefined,
  resource: unknown,
  thread: unknown,
): MemoryOwner {
  const userId = given(requestContext?.get(RESOURCE_KEY)) ?? given(resource);
  if (!userId) {
    throw new Error(
      "Alexein needs to know whose memory this is: call the agent with " +
        '{ memory: { resource: "...", thread: "..." } }, or set MASTRA_RESOURCE_ID_KEY in the ' +
        "request context",
    );
  }
  const session = given(requestContext?.get(THREAD_KEY)) ?? given(thread);
  return session ? { userId, session } : { userId };
}

/** The resource and thread a processor's run carries. */
function runOwner(requestContext: RequestContext | undefined, list: MessageList): MemoryOwner {
  const info = list.serialize().memoryInfo;
  return ownerOf(requestContext, info?.resourceId, info?.threadId);
}

/** What a message says: its text parts, else its flattened content. */
function textOf(message: MastraDBMessage | undefined): string {
  if (!message) return "";
  const parts = message.content?.parts ?? [];
  const said = parts.flatMap((p) => (p.type === "text" ? [p.text] : [])).join("\n");
  return (said || message.content?.content || "").trim();
}

/** The user's latest message this turn: in its input, else anywhere (a resumed run). */
function asked(list: MessageList, messages: MastraDBMessage[]): MastraDBMessage | undefined {
  const isUser = (m: MastraDBMessage) => m.role === "user";
  return list.get.input.db().findLast(isUser) ?? messages.findLast(isUser);
}

/** Memory for Mastra agents: an input and output processor, and tools, over one client. */
export class AlexeinMemory implements Processor<"alexein"> {
  readonly id = "alexein";
  readonly name = "Alexein memory";
  readonly check: boolean;
  readonly maxChars: number;
  readonly strict: boolean;
  readonly #client: LazyClient;

  /** `client` defaults to one made on first use: fail-open unless strict, a 10 s timeout. */
  constructor(client?: Memory | IntegrationOptions, options: IntegrationOptions = {}) {
    const given = isClient(client) ? client : undefined;
    const settings = isClient(client) ? options : { ...client, ...options };
    this.check = checkOf(settings);
    this.maxChars = settings.maxChars ?? 4000;
    this.strict = settings.strict ?? false;
    this.#client = new LazyClient(given, "mastra", this.strict, settings.timeout);
  }

  get client(): Memory {
    return this.#client.client;
  }

  /** The memory of the app user `owner` names. */
  userOf(owner: MemoryOwner): User {
    return this.client.user(owner.userId);
  }

  /**
   * Recall, as an input processor: what memory holds for the user's latest message, as a system
   * message of its own for every model call of the turn. Nothing is added when it finds nothing.
   */
  async processInput({ messages, messageList, requestContext }: ProcessInputArgs) {
    const user = this.userOf(runOwner(requestContext, messageList)); // first: no user says so
    const question = textOf(asked(messageList, messages));
    if (!question) return messageList;
    const found = await searchFor(user, question, this.check);
    const block = promptBlock(found?.context(this.maxChars) ?? "");
    if (block) messageList.addSystem(block, "alexein");
    return messageList;
  }

  /**
   * Remember, as an output processor: the user's message and the final answer, under the agent's
   * name, in the thread's session. Each keeps its Mastra message id as its item id, so the same
   * turn saved again edits rather than copies. Tool calls and their results are not saved, and a
   * turn that failed or paused for an approval saves nothing. Needs a key that writes.
   */
  async processOutputResult({
    messages,
    messageList,
    requestContext,
    result,
    agent,
  }: ProcessOutputResultArgs) {
    if (UNANSWERED.has(result.finishReason)) return messageList;
    const owner = runOwner(requestContext, messageList);
    const question = asked(messageList, messages);
    const reply = messageList.get.response.db().findLast((m) => m.role === "assistant");
    const answer = (result.steps.at(-1)?.text ?? result.text ?? "").trim();
    const items = [
      await item(textOf(question), "user", question?.id, owner.session),
      await item(answer, "assistant", reply?.id, owner.session, agent?.name),
    ].filter((i): i is Item => i !== undefined);
    if (items.length) await this.userOf(owner).add(items, { session: owner.session });
    return messageList;
  }

  /**
   * Tools the model calls when it decides to: `memory_search` and `memory_open`, and with
   * `write`, `memory_add`. The user comes from the run, which a model never sees.
   */
  tools({ write = false }: { write?: boolean } = {}): MemoryTools {
    const owner = (context: ToolExecutionContext) =>
      ownerOf(context.requestContext, context.agent?.resourceId, context.agent?.threadId);
    const answer = async (work: () => Promise<string>): Promise<string> => {
      try {
        return await work();
      } catch (error) {
        return outageAnswer(error, this.strict);
      }
    };

    const memory_search = createTool({
      id: "memory_search",
      description:
        "Search what you remember about this user: what they said, did and decided in earlier " +
        "conversations. Ask in plain language. Ends with the refs of what it found, to read " +
        "whole with memory_open.",
      inputSchema: z.object({ query: z.string().describe("What to look for") }),
      execute: async ({ query }, context) => {
        const user = this.userOf(owner(context));
        return answer(async () =>
          searchAnswer(await searchFor(user, query, this.check), this.maxChars),
        );
      },
    });

    const memory_open = createTool({
      id: "memory_open",
      description: "Read one remembered memory whole, by a ref memory_search gave.",
      inputSchema: z.object({ ref: z.string().describe("A ref memory_search gave") }),
      execute: async ({ ref }, context) => {
        const user = this.userOf(owner(context));
        return answer(async () => {
          try {
            return openAnswer(await user.open(ref));
          } catch (error) {
            if (error instanceof NotFoundError) return notFoundAnswer(error);
            throw error;
          }
        });
      },
    });

    const memory_add = createTool({
      id: "memory_add",
      description:
        "Remember something about this user for later conversations: a preference, a fact " +
        "about them, a decision. Write it as one plain sentence. Never save passwords, keys " +
        "or secrets.",
      inputSchema: z.object({ text: z.string().describe("One plain sentence") }),
      execute: async ({ text }, context) => {
        const who = owner(context);
        const user = this.userOf(who);
        return answer(async () => {
          const saved = await user.add(text, { kind: "note", session: who.session });
          return saved.failed ? UNAVAILABLE : SAVED;
        });
      },
    });

    return write ? { memory_search, memory_open, memory_add } : { memory_search, memory_open };
  }
}

async function item(
  text: string,
  role: string,
  id: string | undefined,
  session: string | undefined,
  author?: string,
): Promise<Item | undefined> {
  if (!text) return undefined;
  return {
    id: id ?? (await stableId(session, role, text)),
    role,
    text,
    ...(author ? { author } : {}),
  };
}

// ------------------------------------------------------------ module-level defaults --

let fallback: AlexeinMemory | undefined;

/** The `AlexeinMemory` the module-level functions use: made on first use, from the environment. */
export function defaultMemory(): AlexeinMemory {
  fallback ??= new AlexeinMemory();
  return fallback;
}

/** `tools` of the default `AlexeinMemory`. */
export const memoryTools = (options: { write?: boolean } = {}): MemoryTools =>
  defaultMemory().tools(options);
