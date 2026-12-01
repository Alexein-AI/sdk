/**
 * `alexein import mem0` and `alexein import supermemory` against Mem0 and Supermemory as their
 * references document them (`rivals.ts`), and the memory API recorded: what is read, the items
 * each record becomes, the app user each user becomes, paging, rate limits, a second run, a dry
 * run, and that neither key is ever shown.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import type { Shell } from "../src/credentials.js";
import { appUserFor, importMain, retryAfter } from "../src/import.js";
import { main } from "../src/cli.js";
import { Console } from "../src/ui.js";
import {
  ADD_SCHEMA,
  adds,
  ALEXEIN,
  ALEXEIN_KEY,
  alexein,
  type Answer,
  at,
  MEM0_ALICE,
  MEM0_KEY,
  mem0,
  misfit,
  PERSONAL,
  PROJECT,
  type Request,
  serve,
  SUPERMEMORY_KEY,
  supermemory,
} from "./rivals.js";

afterEach(() => vi.unstubAllGlobals());

const shell = (env: NodeJS.ProcessEnv = {}): Shell => ({
  home: "/nowhere",
  platform: "linux",
  env: {
    ALEXEIN_API_KEY: ALEXEIN_KEY,
    ALEXEIN_API_URL: ALEXEIN,
    MEM0_API_KEY: MEM0_KEY,
    SUPERMEMORY_API_KEY: SUPERMEMORY_KEY,
    ALEXEIN_CONFIG_DIR: "/nowhere/config",
    ...env,
  },
  has: () => false,
  run: () => ({ code: 1, out: "" }),
});

async function run(argv: string[], env?: NodeJS.ProcessEnv) {
  const console = new Console({ out: () => {} });
  const waited: number[] = [];
  const sleep = async (seconds: number) => void waited.push(seconds);
  const code = await importMain(argv, {
    console,
    stdin: () => undefined,
    shell: shell(env),
    sleep,
  });
  return { code, said: console.said.join("\n"), waited };
}

const items = (sent: Request[]) => adds(sent).flatMap((r) => r.body.items);
const usersOf = (sent: Request[]) => adds(sent).map((r) => r.headers["x-alexein-user"]);
const once =
  (host: string, status: number, headers: Record<string, string> = {}): Answer =>
  ({ url }) =>
    url.host === host ? Response.json({ detail: "slow down" }, { status, headers }) : undefined;

describe("import mem0", () => {
  it("adds every user's memories as notes, with their ids, times and tags, to an app user each", async () => {
    const sent = serve([alexein(), mem0()]);
    const { code, said } = await run(["mem0"]);
    expect(code).toBe(0);

    // Every user Mem0 lists, page by page, and each one's memories.
    const read = at("api.mem0.ai")(sent);
    expect(read.slice(0, 4).map((r) => `${r.method} ${r.url.pathname}${r.url.search}`)).toEqual([
      "GET /v1/entities/",
      "GET /v1/entities/?page=2",
      "POST /v3/memories/?page=1&page_size=200",
      "POST /v3/memories/?page=1&page_size=200",
    ]);
    // Then each agent's, app's and run's memories, only to count those with no user.
    expect(read.map((r) => r.body?.filters).filter(Boolean)).toEqual([
      { user_id: "alice@example.com" },
      { user_id: "zoë.müller" },
      { agent_id: "support-bot" },
      { app_id: "web" },
    ]);
    expect(read.every((r) => r.headers.authorization === `Token ${MEM0_KEY}`)).toBe(true);
    expect(read.every((r) => r.bounded)).toBe(true);

    const zoe = appUserFor("zoë.müller");
    expect(zoe).toMatch(/^u_[0-9a-f]{32}$/);
    expect(usersOf(sent)).toEqual(["alice@example.com", zoe]);
    expect(items(sent)).toEqual([
      {
        id: "mem0-f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
        kind: "note",
        text: "Moved to Lisbon for a job at Acme",
        at: "2026-09-14T09:30:00.864647-07:00",
        session: "onboarding-7",
        about: ["category:work", "category:travel", "agent:support-bot"],
        metadata: {
          plan: "pro",
          source: "mem0",
          mem0_id: "f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
          mem0_updated_at: "2026-09-20T10:00:00Z",
        },
      },
      {
        id: "mem0-a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
        kind: "note",
        text: "Prefers vegetarian restaurants",
        at: "2026-07-01T12:00:00Z",
        expires: "2027-03-01",
        metadata: {
          source: "mem0",
          mem0_id: "a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
          mem0_updated_at: "2026-07-01T12:00:00Z",
        },
      },
      expect.objectContaining({ id: "mem0-14e1b28a-2014-40ad-ac42-69c9ef42193d" }),
    ]);
    expect(said).toContain("Importing Mem0 into Acme/Production, reads and writes.");
    expect(said).toContain("  alice@example.com -> alice@example.com  memories 3/3 read, 2 added");
    expect(said).toContain(`  zoë.müller -> ${zoe}  memories 1/1 read, 1 added`);
    expect(said).toContain(
      "Added 3 items for 2 app users; left out 1 no text, 2 with an agent and no user, " +
        "1 with an app or a run and no user.",
    );
  });

  it("sends memory only what its contract takes, with the memory key alone", async () => {
    const sent = serve([alexein(), mem0()]);
    await run(["mem0"]);
    for (const add of adds(sent)) {
      expect(misfit(ADD_SCHEMA, add.body, "add")).toBe("");
      expect(add.headers.authorization).toBe(`Bearer ${ALEXEIN_KEY}`);
    }
    const toMemory = sent.filter((r) => r.url.host === "memory.test");
    expect(JSON.stringify(toMemory)).not.toContain(MEM0_KEY);
  });

  it("adds the same items again on a second run, so nothing is copied", async () => {
    const first = serve([alexein(), mem0()]);
    await run(["mem0"]);
    const second = serve([alexein(), mem0()]);
    await run(["mem0"]);
    expect(items(second)).toEqual(items(first));
    expect(new Set(items(second).map((i) => i.id)).size).toBe(items(second).length);
  });

  it("follows every page, and waits as long as a 429's Retry-After asks", async () => {
    const many = Array.from({ length: 450 }, (_, n) => ({
      ...MEM0_ALICE[1],
      id: `id-${n}`,
      memory: `Fact ${n}`,
    }));
    const sent = serve(
      [alexein(), mem0({ dana: many })],
      [once("api.mem0.ai", 429, { "Retry-After": "7" }), once("api.mem0.ai", 503)],
    );
    const { code, waited, said } = await run(["mem0", "--from", "dana"]);
    expect(code).toBe(0);
    expect(waited).toEqual([7, 2]);
    const pages = at("api.mem0.ai")(sent).filter((r) => r.url.pathname === "/v3/memories/");
    expect(pages.map((r) => r.url.searchParams.get("page"))).toEqual(["1", "1", "1", "2", "3"]);
    expect(items(sent)).toHaveLength(450);
    expect(said).toContain("  dana -> dana  memories 450/450");
  });

  it("puts one user into the app user --user names, and refuses two", async () => {
    let sent = serve([alexein(), mem0()]);
    expect((await run(["mem0", "--from", "alice@example.com", "--user", "customer-42"])).code).toBe(
      0,
    );
    expect(new Set(usersOf(sent))).toEqual(new Set(["customer-42"]));

    sent = serve([alexein(), mem0()]);
    const { code, said } = await run(["mem0", "--user", "customer-42"]);
    expect(code).toBe(2);
    expect(said).toContain("2 users in Mem0 and one app user to put them in");
    expect(adds(sent)).toEqual([]);
  });

  it("goes into your own memory with a personal key", async () => {
    const sent = serve([alexein(PERSONAL), mem0()]);
    expect((await run(["mem0", "--from", "alice@example.com"])).code).toBe(0);
    expect(new Set(usersOf(sent))).toEqual(new Set(["me"]));
  });

  it("reads everything and adds nothing on a dry run", async () => {
    const sent = serve([alexein({ ...PROJECT, writes: false }), mem0()]);
    const { code, said } = await run(["mem0", "--dry-run"]);
    expect(code).toBe(0);
    expect(adds(sent)).toEqual([]);
    expect(said).toContain("Dry run: reading Mem0 into Acme/Production, reads only.");
    expect(said).toContain('"id": "mem0-f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c"');
    expect(said).toContain(
      "Would add 3 items for 2 app users; left out 1 no text, 2 with an agent and no user, " +
        "1 with an app or a run and no user. Nothing was added.",
    );
  });

  it("stops before reading Mem0 when the key only reads", async () => {
    const sent = serve([alexein({ ...PROJECT, writes: false }), mem0()]);
    const { code, said } = await run(["mem0"]);
    expect(code).toBe(1);
    expect(said).toContain("this key only reads");
    expect(at("api.mem0.ai")(sent)).toEqual([]);
  });

  it("never shows a key: not when Mem0 refuses it, nor when it echoes it back", async () => {
    serve([alexein(), () => Response.json({ detail: "Invalid token" }, { status: 401 })]);
    let { code, said } = await run(["mem0"]);
    expect(code).toBe(1);
    expect(said).toContain("Mem0 refused the key in MEM0_API_KEY (401)");

    serve([alexein(), () => new Response(`bad request for Token ${MEM0_KEY}`, { status: 400 })]);
    ({ code, said } = await run(["mem0"]));
    expect(code).toBe(1);
    expect(said).toContain("Mem0 answered 400 to /v1/entities/: bad request for Token ***");
    expect(said).not.toContain(MEM0_KEY);
    expect(said).not.toContain(ALEXEIN_KEY);
  });

  it("stops, to be run again, when a 429 asks for a long wait", async () => {
    serve([alexein(), mem0()], [once("api.mem0.ai", 429, { "Retry-After": "3600" })]);
    const { code, said, waited } = await run(["mem0"]);
    expect(code).toBe(1);
    expect(waited).toEqual([]);
    expect(said).toContain("Mem0 asks to wait 3600 s");
  });

  it("says which user it stopped at, and how to carry on from there", async () => {
    const slowForZoe: Answer = ({ url, body }) =>
      url.pathname === "/v3/memories/" && body.filters.user_id === "zoë.müller"
        ? Response.json({ detail: "slow down" }, { status: 429, headers: { "Retry-After": "900" } })
        : undefined;
    const sent = serve([alexein(), mem0()], [slowForZoe]);
    const { code, said } = await run(["mem0"]);
    expect(code).toBe(1);
    expect(usersOf(sent)).toEqual(["alice@example.com"]);
    expect(said).toContain(
      'Mem0 asks to wait 900 s. Stopped at "zoë.müller" (user 2 of 2); what was added stays. ' +
        'To carry on, run it again with --from "zoë.müller".',
    );
  });

  it("reads a user id as Mem0 wrote it, spaces and all", async () => {
    const entities = [
      { count: 1, next: null, previous: null, results: [{ name: " bob ", type: "user" }] },
    ];
    const sent = serve([alexein(), mem0({ " bob ": MEM0_ALICE.slice(0, 1) }, entities)]);
    expect((await run(["mem0"])).code).toBe(0);
    expect(at("api.mem0.ai")(sent)[1]!.body.filters).toEqual({ user_id: " bob " });
    expect(usersOf(sent)).toEqual([appUserFor(" bob ")]);
  });

  it("refuses a key no header can carry, without showing it", async () => {
    const { code, said } = await run(["mem0"], { MEM0_API_KEY: "m0-abc\u0007def" });
    expect(code).toBe(2);
    expect(said).toContain("MEM0_API_KEY holds a character no key has");
    expect(said).not.toContain("m0-abc");
  });

  it("asks for the Mem0 key when it is not set", async () => {
    const { code, said } = await run(["mem0"], { MEM0_API_KEY: "" });
    expect(code).toBe(2);
    expect(said).toContain("set MEM0_API_KEY to your Mem0 API key");
  });
});

describe("import supermemory", () => {
  it("adds each namespace's documents, with their text, and its memories", async () => {
    const sent = serve(
      [alexein(), supermemory()],
      [
        once("api.supermemory.ai", 429, {
          "Retry-After": new Date(Date.now() + 5000).toUTCString(),
        }),
      ],
    );
    const { code, said, waited } = await run(["supermemory"]);
    expect(code).toBe(0);
    expect(waited).toHaveLength(1);
    expect(waited[0]).toBeGreaterThan(3);
    expect(waited[0]).toBeLessThanOrEqual(5);

    const read = at("api.supermemory.ai")(sent);
    expect(read.map((r) => `${r.method} ${r.url.pathname}${r.url.search}`)).toEqual([
      "GET /namespaces?page=1&limit=100",
      "GET /namespaces?page=1&limit=100",
      "POST /ns/user_4f8a/list/documents?limit=100&sort=createdAt&order=asc",
      // Only the imported document with memories is asked which memories it gave.
      "GET /ns/user_4f8a/document/doc_abc123?include=memories",
      "POST /ns/user_4f8a/list/memories?limit=100&sort=createdAt&order=asc",
      "POST /ns/team%2Falpha/list/documents?limit=100&sort=createdAt&order=asc",
      "POST /ns/team%2Falpha/list/memories?limit=100&sort=createdAt&order=asc",
    ]);
    expect(read[2]!.body).toEqual({ include: { content: true } });
    expect(read[4]!.body).toEqual({});
    expect(read.every((r) => r.headers.authorization === `Bearer ${SUPERMEMORY_KEY}`)).toBe(true);

    expect(usersOf(sent)).toEqual(["user_4f8a", "user_4f8a", "team/alpha"]);
    expect(items(sent)).toEqual([
      {
        id: "supermemory-doc-doc_abc123",
        kind: "document",
        text: "user: Sarah presented the Q3 roadmap.\nassistant: Sounds like a big moment.",
        title: "Meeting notes",
        at: "2026-01-15T10:30:00Z",
        // Its own `source` is kept; where it came from is `imported_from`.
        metadata: {
          source: "slack",
          imported_from: "supermemory",
          supermemory_id: "doc_abc123",
          supermemory_type: "text",
        },
      },
      {
        id: "supermemory-doc-doc_def456",
        kind: "document",
        text: "Launch checklist",
        at: "2026-01-15T10:30:00Z",
        metadata: {
          imported_from: "supermemory",
          supermemory_id: "doc_def456",
          supermemory_type: "webpage",
          supermemory_url: "https://example.com/launch",
        },
      },
      // mem_1 was learned from doc_abc123, and mem_2 inferred and never confirmed: both left out.
      {
        id: "supermemory-mem-mem_3",
        kind: "note",
        text: "The user prefers email to calls",
        at: "2026-02-01T08:00:00Z",
        metadata: { imported_from: "supermemory", supermemory_id: "mem_3" },
      },
      // Learned from conv_1, which had no text to import.
      expect.objectContaining({ id: "supermemory-mem-mem_4" }),
      expect.objectContaining({ id: "supermemory-mem-mem_9", text: "The team ships on Fridays" }),
    ]);
    for (const add of adds(sent)) expect(misfit(ADD_SCHEMA, add.body, "add")).toBe("");
    expect(said).toContain("  user_4f8a -> user_4f8a  documents 3/3 read, 2 added");
    expect(said).toContain("  user_4f8a -> user_4f8a  memories 4/4 read, 2 added");
    expect(said).toContain("  team/alpha -> team/alpha  documents 0/0 read, 0 added");
    expect(said).toContain(
      "Added 5 items for 2 app users; left out 1 no text, 1 learned from an imported document, " +
        "1 inferred and never confirmed.",
    );
    expect(said).not.toContain(SUPERMEMORY_KEY);
  });

  it("takes a document gone since it was listed as one that taught nothing", async () => {
    const gone: Answer = ({ url }) =>
      url.pathname.includes("/document/")
        ? Response.json({ error: "Not found" }, { status: 404 })
        : undefined;
    const sent = serve([alexein(), supermemory()], [gone]);
    const { code, said } = await run(["supermemory", "--from", "user_4f8a"]);
    expect(code).toBe(0);
    expect(items(sent).map((i) => i.id)).toEqual([
      "supermemory-doc-doc_abc123",
      "supermemory-doc-doc_def456",
      "supermemory-mem-mem_1",
      "supermemory-mem-mem_3",
      "supermemory-mem-mem_4",
    ]);
    expect(said).toContain("Added 5 items for 1 app user");
  });

  it("brings every memory, with its flags, with --only memories", async () => {
    const sent = serve([alexein(), supermemory()]);
    const { code } = await run(["supermemory", "--from", "user_4f8a", "--only", "memories"]);
    expect(code).toBe(0);
    expect(at("api.supermemory.ai")(sent).map((r) => r.url.pathname)).toEqual([
      "/ns/user_4f8a/list/memories",
    ]);
    expect(items(sent)).toEqual([
      {
        id: "supermemory-mem-mem_1",
        kind: "note",
        text: "The user works in design",
        at: "2026-02-01T08:00:00Z",
        metadata: {
          imported_from: "supermemory",
          supermemory_id: "mem_1",
          supermemory_static: true,
        },
      },
      {
        id: "supermemory-mem-mem_2",
        kind: "note",
        text: "[2026-10-01] The user is preparing a launch",
        at: "2026-02-01T08:00:00Z",
        metadata: {
          region: "eu",
          imported_from: "supermemory",
          supermemory_id: "mem_2",
          supermemory_inferred: true,
        },
      },
      expect.objectContaining({ id: "supermemory-mem-mem_3" }),
      expect.objectContaining({ id: "supermemory-mem-mem_4" }),
    ]);
  });

  it("follows the cursor through a long list, and adds 500 items a request", async () => {
    const memories = Array.from({ length: 1234 }, (_, n) => ({
      id: `mem_${n}`,
      memory: `Memory ${n}`,
      metadata: {},
      isStatic: false,
      isInference: false,
      isLatest: true,
      isForgotten: false,
      version: 1,
      system: { createdAt: "2026-02-01T08:00:00Z", updatedAt: "2026-02-01T08:00:00Z" },
    }));
    const sent = serve([alexein(), supermemory({ big: { memories } })]);
    const { code, said } = await run(["supermemory", "--from", "big", "--only", "memories"]);
    expect(code).toBe(0);
    const lists = at("api.supermemory.ai")(sent);
    expect(lists).toHaveLength(13);
    expect(lists.map((r) => r.url.searchParams.get("cursor"))).toEqual([
      null,
      ...Array.from({ length: 12 }, (_, n) => `c${(n + 1) * 100}`),
    ]);
    expect(adds(sent).map((r) => r.body.items.length)).toEqual([500, 500, 234]);
    expect(said).toContain("  big -> big  memories 500/1234");
    expect(said).toContain("  big -> big  memories 1234/1234");
  });

  it("keeps a request within a megabyte, and leaves out a document too large for one", async () => {
    const doc = (id: string, size: number) => ({
      id,
      title: id,
      type: "text",
      content: "x".repeat(size),
      summary: null,
      metadata: {},
      url: null,
      system: {
        status: "done",
        dreamingStatus: "done",
        createdAt: "2026-01-15T10:30:00Z",
        updatedAt: "2026-01-15T10:30:00Z",
      },
    });
    const documents = [
      doc("a", 400_000),
      doc("b", 400_000),
      doc("c", 400_000),
      doc("huge", 2_000_000),
    ];
    const sent = serve([alexein(), supermemory({ ns: { documents } })]);
    const { code, said } = await run(["supermemory", "--from", "ns", "--only", "documents"]);
    expect(code).toBe(0);
    expect(adds(sent).map((r) => r.body.items.map((i: any) => i.title))).toEqual([
      ["a", "b"],
      ["c"],
    ]);
    for (const add of adds(sent)) expect(JSON.stringify(add.body).length).toBeLessThan(1_000_000);
    expect(said).toContain("left out 1 over 950 KB");
  });

  it("takes --only documents or memories, and nothing else", async () => {
    serve([alexein(), supermemory()]);
    expect((await run(["supermemory", "--only", "chunks"])).said).toContain(
      "--only takes documents or memories",
    );
    expect((await run(["mem0", "--only", "memories"])).code).toBe(2);
  });
});

describe("the command", () => {
  it("is alexein import, and names what it imports from", async () => {
    const console = new Console({ out: () => {} });
    expect(await main(["import", "zep"], console)).toBe(2);
    expect(console.said.join("\n")).toContain("import mem0, or import supermemory");
    expect(await main(["--help"], console)).toBe(0);
    expect(console.said.join("\n")).toContain("alexein import <source>");
  });

  it("waits what Retry-After says, in seconds or as a date", () => {
    const now = Date.parse("2026-12-01T10:00:00Z");
    expect(retryAfter("12", now)).toBe(12);
    expect(retryAfter("Tue, 01 Dec 2026 10:00:30 GMT", now)).toBe(30);
    expect(retryAfter("Tue, 01 Dec 2026 09:00:00 GMT", now)).toBe(0);
    expect(retryAfter("1.5", now)).toBe(1.5);
    for (const garbage of ["soon", " ", "-5", "0x10", "inf", "Infinity", "1e3", "2026-12-01"])
      expect(retryAfter(garbage, now)).toBeUndefined();
    expect(retryAfter(null, now)).toBeUndefined();
  });

  it("keeps an id that fits a header, and digests one that does not", () => {
    expect(appUserFor("alice@example.com")).toBe("alice@example.com");
    expect(appUserFor("auth0|5f7c")).toBe("auth0|5f7c");
    expect(appUserFor("zoë")).toMatch(/^u_[0-9a-f]{32}$/);
    expect(appUserFor("zoë")).toBe(appUserFor("zoë"));
    expect(appUserFor(" padded")).toMatch(/^u_/);
    expect(appUserFor("x".repeat(129))).toMatch(/^u_/);
  });
});
