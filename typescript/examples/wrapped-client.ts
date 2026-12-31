import { randomUUID } from "node:crypto";
import { createInterface } from "node:readline/promises";

import OpenAI from "openai";

import { Memory } from "../src/index.js";
import { memoryOf, wrapOpenAI } from "../src/wrap/index.js";

const MODEL = "gpt-4.1-mini";

const memory = new Memory({ failOpen: true, timeout: 10_000 });
const gpt = wrapOpenAI(new OpenAI(), memory, {
  userId: "example-user",
  session: `chat-${randomUUID().slice(0, 8)}`,
});

const terminal = createInterface({ input: process.stdin, output: process.stdout });
const messages: OpenAI.ChatCompletionMessageParam[] = [
  { role: "system", content: "You are a helpful assistant." },
];
for (;;) {
  const said = (await terminal.question("you> ")).trim();
  if (!said) break;
  messages.push({ role: "user", content: said });
  const answer = await gpt.chat.completions.create({ model: MODEL, messages });
  const text = answer.choices[0]?.message.content ?? "";
  messages.push({ role: "assistant", content: text });
  console.log(`gpt> ${text}`);
}
terminal.close();
await memoryOf(gpt).flush();
