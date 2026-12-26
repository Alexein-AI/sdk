/**
 * The quickstart against a running service, end to end. Skipped unless ALEXEIN_API_KEY is set;
 * ALEXEIN_API_URL defaults to a local stack, http://localhost:8210.
 *
 * Free: searches are not checked, so no model is asked, and the app user made here is erased at the
 * end. The questions share words with what they look for, so a service with no embedding model
 * finds it too.
 */

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { Memory } from "../src/index.js";

const key = process.env.ALEXEIN_API_KEY;

/**
 * Wait until every id is searchable. `wait: true` waits only briefly (the API's word), and a busy
 * service answers before its items land; a minute is what this test allows them.
 */
async function stored(user: ReturnType<Memory["user"]>, ids: string[]): Promise<void> {
  const deadline = Date.now() + 60_000;
  for (;;) {
    const statuses = await user.status(ids);
    if (!statuses.items.some((s) => s.status === "queued")) return;
    expect(
      Date.now() < deadline,
      `still queued after a minute: ${JSON.stringify(statuses.raw)}`,
    ).toBe(true);
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

describe.skipIf(!key)("a running service", () => {
  it("runs the README's example: the answer on its first run, and once on the next", async () => {
    // It printed an empty line (2026-11-23): its add not yet searchable, its words not naming
    // Dana; run again, the sentence twice, its add having no id. Run twice as written for a
    // fresh app user, with an unchecked search so it stays free.
    process.env.ALEXEIN_API_URL ||= "http://localhost:8210";
    const readme = readFileSync(new URL("../../README.md", import.meta.url), "utf8");
    const example = /```ts\n([\s\S]*?)```/.exec(readme)?.[1] ?? "";
    const id = `sdk-readme-${crypto.randomUUID().slice(0, 8)}`;
    const code = example
      .replace(/^import .*$/m, "")
      .replace('user("dana")', `user("${id}")`)
      .replace(
        'search("Where does Dana live?")',
        'search("Where does Dana live?", { check: false })',
      );
    expect(code, "the README's example changed: update this test").toContain(id);
    expect(code).toContain("check: false");
    const run = Object.getPrototypeOf(async () => {}).constructor;
    try {
      for (let time = 0; time < 2; time++) {
        const printed: string[] = [];
        await run(
          "Memory",
          "console",
          code,
        )(Memory, { log: (...said: unknown[]) => printed.push(said.join(" ")) });
        expect(printed.join("\n").split("I moved to Lisbon").length - 1).toBe(1);
      }
    } finally {
      await new Memory().user(id).delete();
    }
  });

  it("adds, searches, opens, versions and forgets", { timeout: 120_000 }, async () => {
    const memory = new Memory({ baseUrl: process.env.ALEXEIN_API_URL || "http://localhost:8210" });
    const me = await memory.me();
    expect(me.writes, "the live test needs a key that writes").toBe(true);
    const user = memory.user(`sdk-js-${crypto.randomUUID().slice(0, 8)}`);
    try {
      const empty = await user.search("anything", { check: false });
      expect(empty.memories).toEqual([]);

      const added = await user.add(
        [
          { id: "diet", kind: "note", text: "Dana is vegetarian, allergic to peanuts." },
          { text: "I moved to Lisbon for the job at Acme.", role: "user" },
        ],
        { session: "onboarding", wait: true },
      );
      expect(added.items).toHaveLength(2);
      await stored(user, added.ids);

      const found = await user.search("Which city did I take the job at Acme in?", {
        check: false,
      });
      expect(found.context(), JSON.stringify(found.raw)).toContain("Lisbon");
      const ref = found.excerpts[0]?.ref;
      if (ref) expect((await user.open(ref)).memory.text).toContain("Lisbon");

      expect((await user.grep("peanuts")).memories.length).toBeGreaterThan(0);
      expect(["stored", "processed"]).toContain((await user.status(["diet"])).byId.diet);
      expect((await user.item("diet"))?.text).toContain("vegetarian");
      expect((await user.versions("diet")).state).toBe("live");

      const forgotten = await user.forget({ items: ["diet"] });
      expect(forgotten.erased.items).toBeGreaterThanOrEqual(1);
      expect((await user.versions("diet")).state).toBe("forgotten");
    } finally {
      await user.delete();
    }
  });
});
