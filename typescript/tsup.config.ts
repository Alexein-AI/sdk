import { defineConfig } from "tsup";

export default defineConfig({
  entry: {
    index: "src/index.ts",
    langgraph: "src/langgraph/index.ts",
    langchain: "src/langchain/index.ts",
    "openai-agents": "src/openai-agents/index.ts",
    wrap: "src/wrap/index.ts",
    "ai-sdk": "src/ai-sdk/index.ts",
    mastra: "src/mastra/index.ts",
  },
  format: ["esm", "cjs"],
  dts: true,
  splitting: true,
  clean: true,
  sourcemap: false,
  target: "node20",
  external: [/^@langchain\//, "langchain", /^@openai\//, /^@ai-sdk\//, /^@mastra\//, "ai", "zod"],
});
