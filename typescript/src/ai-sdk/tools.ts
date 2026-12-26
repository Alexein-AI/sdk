/**
 * Memory as tools for the Vercel AI SDK: `memory_search`, `memory_open` and `memory_add`, for
 * `generateText`, `streamText` or a `ToolLoopAgent` - the model calls them when it decides to.
 * Whose memory they read is the `userId` your code passes; no tool takes a user, so a model
 * cannot ask for anybody else's.
 */

import { type Tool, tool } from "ai";
import { z } from "zod";

import type { Memory } from "../client.js";
import { NotFoundError } from "../errors.js";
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
  searchAnswer,
  searchFor,
} from "../integrations/shared.js";
import { checkedUserId } from "../settings.js";
import type { User } from "../user.js";

/** What `alexeinTools` takes: whose memory, the conversation, and the integration's settings. */
export interface AlexeinToolsOptions<Write extends boolean = boolean> extends IntegrationOptions {
  /** Your id for the app user whose memory this is. Never taken from a model or a request body. */
  userId: string;
  /** The conversation `memory_add` saves under. */
  session?: string;
  /** Add `memory_add`, so the model can save what it learns. Default false: read only. */
  write?: Write;
}

/** The tools that read, by the names the model sees. */
export type AlexeinReadTools = {
  memory_search: Tool<{ query: string }, string>;
  memory_open: Tool<{ ref: string }, string>;
};

/** The tools `alexeinTools` answers: with `write: true`, `memory_add` too. */
export type AlexeinTools<Write extends boolean = boolean> = Write extends true
  ? AlexeinReadTools & { memory_add: Tool<{ text: string }, string> }
  : AlexeinReadTools;

/** The clients made for the process when none is given, one per strictness and timeout. */
const made = new Map<string, LazyClient>();

function clientFor(given: Memory | undefined, strict: boolean, timeout?: number): LazyClient {
  if (given) return new LazyClient(given, "ai-sdk", strict);
  const key = `${strict}:${timeout ?? ""}`;
  let lazy = made.get(key);
  if (!lazy) made.set(key, (lazy = new LazyClient(undefined, "ai-sdk", strict, timeout)));
  return lazy;
}

/**
 * The memory tools for one app user, to pass as `tools` (or spread beside yours). Make them per
 * request, as you would the middleware. `memory` is your `Memory`; without one, a client for the
 * process is made on first use from ALEXEIN_API_KEY - fail-open unless `strict`, a 10 s timeout.
 *
 * ```ts
 * const { text } = await generateText({
 *   model,
 *   tools: alexeinTools(memory, { userId, session: conversationId, write: true }),
 *   stopWhen: isStepCount(5),
 *   messages,
 * });
 * ```
 *
 * When memory is down, a tool tells the model so and the call goes on; with `strict`, it throws,
 * which the AI SDK hands the model as the tool's error.
 */
export function alexeinTools<Write extends boolean = false>(
  memory: Memory | undefined,
  options: AlexeinToolsOptions<Write>,
): AlexeinTools<Write>;
export function alexeinTools<Write extends boolean = false>(
  options: AlexeinToolsOptions<Write>,
): AlexeinTools<Write>;
export function alexeinTools(
  memory: Memory | AlexeinToolsOptions | undefined,
  options?: AlexeinToolsOptions,
): AlexeinTools {
  const settings = (isClient(memory) || options ? options : memory) as AlexeinToolsOptions;
  const userId = checkedUserId(settings.userId);
  const { session, maxChars = 4000, strict = false, write = false } = settings;
  const check = checkOf(settings);
  const lazy = clientFor(isClient(memory) ? memory : undefined, strict, settings.timeout);
  const user = (): User => lazy.client.user(userId);

  /** What a tool answers: its work's answer, or for an outage, that memory is down. */
  const answer = async (work: () => Promise<string>): Promise<string> => {
    try {
      return await work();
    } catch (error) {
      return outageAnswer(error, strict);
    }
  };

  const memory_search = tool({
    description:
      "Search what you remember about this user: what they said, did and decided in earlier " +
      "conversations. Ask in plain language. Ends with the refs of what it found, to read whole " +
      "with memory_open.",
    inputSchema: z.object({ query: z.string().describe("What to look for") }),
    execute: ({ query }) =>
      answer(async () => searchAnswer(await searchFor(user(), query, check), maxChars)),
  });

  const memory_open = tool({
    description: "Read one remembered memory whole, by a ref memory_search gave.",
    inputSchema: z.object({ ref: z.string().describe("A ref memory_search gave") }),
    execute: ({ ref }) =>
      answer(async () => {
        try {
          return openAnswer(await user().open(ref));
        } catch (error) {
          if (error instanceof NotFoundError) return notFoundAnswer(error);
          throw error;
        }
      }),
  });

  if (!write) return { memory_search, memory_open };

  const memory_add = tool({
    description:
      "Remember something about this user for later conversations: a preference, a fact about " +
      "them, a decision. Write it as one plain sentence. Never save passwords, keys or secrets.",
    inputSchema: z.object({ text: z.string().describe("One plain sentence") }),
    execute: ({ text }) =>
      answer(async () => {
        const saved = await user().add(text, { kind: "note", session });
        return saved.failed ? UNAVAILABLE : SAVED;
      }),
  });

  return { memory_search, memory_open, memory_add };
}
