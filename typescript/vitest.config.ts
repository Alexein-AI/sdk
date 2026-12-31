import { configDefaults, defineConfig } from "vitest/config";

const [major = 0, minor = 0] = process.versions.node.split(".").map(Number);
const mastra = major > 22 || (major === 22 && minor >= 13);

export default defineConfig({
  test: {
    include: ["test/**/*.test.ts"],
    exclude: [...configDefaults.exclude, ...(mastra ? [] : ["test/integrations/mastra.test.ts"])],
    restoreMocks: true,
    unstubEnvs: true,
    unstubGlobals: true,
  },
});
