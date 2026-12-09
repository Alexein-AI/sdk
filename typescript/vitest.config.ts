import { configDefaults, defineConfig } from "vitest/config";

// Mastra runs on Node 22.13 or later: on older Node its tests are left out.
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
