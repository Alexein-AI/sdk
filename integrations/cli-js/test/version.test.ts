/** The version `--version` and `connect` print is the package's own. */

import { readFileSync } from "node:fs";

import { expect, it } from "vitest";

import { VERSION } from "../src/version.js";

it("keeps src/version.ts in step with package.json", () => {
  const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  expect(VERSION).toBe(pkg.version);
});
