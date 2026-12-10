/** The version `--version` and `connect` print is the package's own. */

import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { main } from "../src/cli.js";
import { Console } from "../src/ui.js";
import { VERSION } from "../src/version.js";

const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));

it("keeps src/version.ts in step with package.json", () => {
  expect(VERSION).toBe(pkg.version);
});

it("says the package's own version with --version", async () => {
  const console = new Console({ out: () => {} });
  expect(await main(["--version"], console)).toBe(0);
  expect(console.said).toEqual([`@alexein/cli ${pkg.version}`]);
});
