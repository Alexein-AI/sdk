/**
 * `connect` run several times at once on one home, each in a process of its own, as a dotfiles
 * script or a person starting it twice would: none of them may drop the person's other servers.
 */

import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { buildSync } from "esbuild";
import { afterAll, beforeAll, expect, it } from "vitest";

const SRC = fileURLToPath(new URL("../src/", import.meta.url));
let scratch: string;
let runner: string;

/** `connect` bundled, and a runner that adds Alexein to Cursor and takes it out again, `times`
 *  times over, on the home it is given. */
beforeAll(() => {
  scratch = mkdtempSync(join(tmpdir(), "race-"));
  const bundle = join(scratch, "connect.mjs");
  buildSync({
    stdin: {
      contents: `export { connect, localHost } from "./connect.ts"; export { Console } from "./ui.ts";`,
      resolveDir: SRC,
      loader: "ts",
    },
    bundle: true,
    platform: "node",
    format: "esm",
    outfile: bundle,
    logLevel: "silent",
  });
  runner = join(scratch, "runner.mjs");
  writeFileSync(
    runner,
    `import { connect, localHost, Console } from ${JSON.stringify(bundle)};
const [home, times] = process.argv.slice(2);
const host = { ...localHost(), home };
const quiet = new Console({ yes: true, out: () => {} });
const base = { only: ["cursor"], plugins: true, force: true, list: false, dryRun: false };
let failed = 0;
for (let i = 0; i < Number(times); i++)
  failed += await connect({ ...base, remove: i % 2 === 1 }, quiet, host);
process.exit(failed ? 1 : 0);
`,
  );
});
afterAll(() => rmSync(scratch, { recursive: true, force: true }));

const started = (home: string, times: number) =>
  new Promise<number>((done) =>
    spawn(process.execPath, [runner, home, String(times)], { stdio: "ignore" }).on("exit", (code) =>
      done(code ?? 1),
    ),
  );

it("keeps the person's other servers when several runs edit one file at once", async () => {
  const home = join(scratch, "home");
  mkdirSync(join(home, ".cursor"), { recursive: true });
  const path = join(home, ".cursor", "mcp.json");
  writeFileSync(path, JSON.stringify({ mcpServers: { other: { url: "https://x.test/mcp" } } }));
  for (let round = 0; round < 3; round++) {
    const codes = await Promise.all([started(home, 20), started(home, 20), started(home, 20)]);
    expect(codes).toEqual([0, 0, 0]);
    const kept = JSON.parse(readFileSync(path, "utf8"));
    expect(kept.mcpServers.other).toEqual({ url: "https://x.test/mcp" });
  }
  // Nothing left behind: no lock, no half-written copy.
  expect(readdirSync(join(home, ".cursor")).sort()).toEqual(["mcp.json", "mcp.json.bak"]);
}, 60_000);
