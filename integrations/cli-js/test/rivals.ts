/**
 * Mem0's and Supermemory's APIs as their own references document them, answered through a
 * stubbed global `fetch` beside the memory API, with every request recorded. Nothing here reaches
 * either service.
 *
 * Mem0: `GET /v1/entities/` and `POST /v3/memories/?page=&page_size=` (docs.mem0.ai, API
 * reference: Get Users, Get Memories; the Platform OpenAPI's `entities_list` and
 * `memories_list_v3`): paginated envelopes `{count, next, previous, results}`, `Authorization:
 * Token <key>`, and a 429 with `Retry-After` in seconds. Supermemory v5: `GET /namespaces` and
 * `POST /ns/{namespace}/list/{type}` (supermemory.ai/docs, Content management and Namespaces; the
 * `supermemory` 5.1.2 SDK's `ListResponse` and `ListNamespacesResponse`): `{documents, chunks,
 * memories, pagination}` and `{namespaces, pagination}`, `Authorization: Bearer <key>`, and a 429
 * with `Retry-After`.
 */

import { readFileSync } from "node:fs";

import { vi } from "vitest";

export const ALEXEIN = "https://memory.test";
export const ALEXEIN_KEY = "tm_test_import";
export const MEM0_KEY = "m0-secret-0123456789";
export const SUPERMEMORY_KEY = "sm_secret_0123456789";

export const PROJECT = {
  kind: "key",
  writes: true,
  org: "org_1",
  org_name: "Acme",
  project: "production",
  project_name: "Production",
  space: "project",
};
export const PERSONAL = { kind: "key", writes: true, org: "org_1", space: "personal" };

const memory = (id: string, user: string, text: string, more: object = {}) => ({
  id,
  memory: text,
  user_id: user,
  agent_id: null,
  app_id: null,
  session_id: null,
  metadata: null,
  categories: [],
  created_at: "2026-07-01T12:00:00Z",
  updated_at: "2026-07-01T12:00:00Z",
  expiration_date: null,
  structured_attributes: null,
  ...more,
});

export const MEM0_ALICE = [
  memory(
    "f4cbdb08-7062-4f3e-8eb2-9f5c80dfe64c",
    "alice@example.com",
    "Moved to Lisbon for a job at Acme",
    {
      categories: ["work", "travel"],
      agent_id: "support-bot",
      session_id: "onboarding-7",
      metadata: { plan: "pro" },
      created_at: "2026-09-14T09:30:00.864647-07:00",
      updated_at: "2026-09-20T10:00:00Z",
    },
  ),
  memory(
    "a2b8c3d4-5e6f-4a8b-9c0d-1e2f3a4b5c6d",
    "alice@example.com",
    "Prefers vegetarian restaurants",
    {
      expiration_date: "2027-03-01",
    },
  ),
  memory("0f2c1b6e-9a3d-4b18-8f77-1c2d3e4f5a6b", "alice@example.com", "   "),
];
/** What the support bot said, kept under its agent_id with no user_id. */
export const MEM0_AGENT_ONLY = [
  memory("5b1d0c2e-1111-4a2b-8c3d-4e5f6a7b8c9d", "", "Offers a refund before escalating", {
    user_id: null,
    agent_id: "support-bot",
  }),
  memory("5b1d0c2e-2222-4a2b-8c3d-4e5f6a7b8c9d", "", "Answers in the customer's language", {
    user_id: null,
    agent_id: "support-bot",
  }),
];
/** A memory the web app holds for itself, with no user and no agent. */
export const MEM0_APP_ONLY = [
  memory("6c2e1d3f-3333-4a2b-8c3d-4e5f6a7b8c9d", "", "The app's support hours are 9 to 5", {
    user_id: null,
    app_id: "web",
  }),
];
export const MEM0_ZOE = [
  memory("14e1b28a-2014-40ad-ac42-69c9ef42193d", "zoë.müller", "Allergic to nuts"),
];

export const MEM0_ENTITIES = [
  {
    count: 3,
    // As DRF writes it behind a proxy: http, and the whole URL. Only its query is followed.
    next: "http://api.mem0.ai/v1/entities/?page=2",
    previous: null,
    results: [
      {
        id: "1",
        name: "alice@example.com",
        type: "user",
        owner: "o",
        created_at: "2026-07-01T12:00:00Z",
        updated_at: "2026-07-01T12:00:00Z",
        metadata: null,
      },
      {
        id: "2",
        name: "support-bot",
        type: "agent",
        owner: "o",
        created_at: "2026-07-01T12:00:00Z",
        updated_at: "2026-07-01T12:00:00Z",
        metadata: null,
      },
    ],
    total_users: 2,
    total_agents: 1,
  },
  {
    count: 3,
    next: null,
    previous: "http://api.mem0.ai/v1/entities/",
    results: [
      {
        id: "3",
        name: "zoë.müller",
        type: "user",
        owner: "o",
        created_at: "2026-07-01T12:00:00Z",
        updated_at: "2026-07-01T12:00:00Z",
        metadata: null,
      },
      {
        id: "4",
        name: "web",
        type: "app",
        owner: "o",
        created_at: "2026-07-01T12:00:00Z",
        updated_at: "2026-07-01T12:00:00Z",
        metadata: null,
      },
    ],
    total_users: 2,
    total_agents: 1,
    total_apps: 1,
  },
];

const document = (id: string, content: string | null, more: object = {}) => ({
  id,
  title: "Meeting notes",
  type: "text",
  content,
  summary: "Team sync covering the Q3 roadmap",
  metadata: { source: "slack" },
  url: null,
  system: {
    status: "done",
    dreamingStatus: "done",
    memoryCount: 0,
    createdAt: "2026-01-15T10:30:00Z",
    updatedAt: "2026-01-15T10:30:00Z",
  },
  ...more,
});

const smMemory = (id: string, text: string, more: object = {}) => ({
  id,
  memory: text,
  metadata: {},
  isStatic: false,
  isInference: false,
  isLatest: true,
  isForgotten: false,
  version: 1,
  system: { createdAt: "2026-02-01T08:00:00Z", updatedAt: "2026-02-01T08:00:00Z" },
  ...more,
});

export const SM_NAMESPACES = {
  namespaces: [
    {
      id: "ns_1",
      namespace: "user_4f8a",
      documentCount: 3,
      memoryCount: 2,
      description: null,
      system: { createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z" },
    },
    {
      id: "ns_2",
      namespace: "team/alpha",
      documentCount: 0,
      memoryCount: 1,
      description: "A team",
      system: { createdAt: "2026-01-01T00:00:00Z", updatedAt: "2026-01-01T00:00:00Z" },
    },
  ],
  pagination: {
    currentPage: 1,
    limit: 100,
    totalItems: 2,
    totalPages: 1,
    hasMore: false,
    nextCursor: null,
  },
};

export const SM_DOCUMENTS = [
  document(
    "doc_abc123",
    "user: Sarah presented the Q3 roadmap.\nassistant: Sounds like a big moment.",
    {
      system: {
        status: "done",
        dreamingStatus: "done",
        memoryCount: 1,
        createdAt: "2026-01-15T10:30:00Z",
        updatedAt: "2026-01-15T10:30:00Z",
      },
    },
  ),
  // Failed before its text was published, though its memories were formed: none of it is imported
  // as a document, so its memories are.
  document("conv_1", null, {
    system: {
      status: "failed",
      dreamingStatus: "done",
      memoryCount: 1,
      createdAt: "2026-01-16T10:30:00Z",
      updatedAt: "2026-01-16T10:30:00Z",
    },
  }),
  document("doc_def456", "Launch checklist", {
    title: null,
    type: "webpage",
    url: "https://example.com/launch",
    metadata: {},
  }),
];
export const SM_MEMORIES = [
  // Learned from doc_abc123.
  smMemory("mem_1", "The user works in design", { isStatic: true }),
  // Inferred from other memories, and never confirmed.
  smMemory("mem_2", "[2026-10-01] The user is preparing a launch", {
    isInference: true,
    metadata: { region: "eu" },
  }),
  // Added as a memory, from no document.
  smMemory("mem_3", "The user prefers email to calls"),
  // Learned from conv_1, which has no text to import.
  smMemory("mem_4", "The user's review moved to Friday"),
];
/** Which memories each document's `include=memories` answers with. */
export const SM_LEARNED: Record<string, string[]> = { doc_abc123: ["mem_1"], conv_1: ["mem_4"] };
export const SM_TEAM = [smMemory("mem_9", "The team ships on Fridays")];

export interface Request {
  method: string;
  url: URL;
  headers: Record<string, string>;
  body: any;
  /** Whether the request could not hang: a timeout signal, and no redirect followed. */
  bounded: boolean;
}

export type Answer = (request: Request) => Response | undefined;

const page = <T>(
  records: T[],
  kind: string,
  size: number,
  cursor: string | null,
): { body: object } => {
  const start = cursor ? Number(cursor.replace("c", "")) : 0;
  const slice = records.slice(start, start + size);
  const next = start + size < records.length ? `c${start + size}` : null;
  return {
    body: {
      documents: kind === "documents" ? slice : [],
      chunks: [],
      memories: kind === "memories" ? slice : [],
      pagination: {
        currentPage: Math.floor(start / size) + 1,
        limit: size,
        // Cursor pages skip the count, as Supermemory documents.
        totalItems: cursor ? 0 : records.length,
        totalPages: cursor ? 0 : Math.ceil(records.length / size),
        hasMore: next !== null,
        nextCursor: next,
      },
    },
  };
};

/** Mem0, as documented, holding `byUser`; 200 a page unless the request asks for fewer. */
export function mem0(
  byUser: Record<string, object[]> = { "alice@example.com": MEM0_ALICE, "zoë.müller": MEM0_ZOE },
  entities: object[] = MEM0_ENTITIES,
): Answer {
  return ({ method, url, body }) => {
    if (url.origin !== "https://api.mem0.ai") return undefined;
    if (method === "GET" && url.pathname === "/v1/entities/")
      return Response.json(entities[Number(url.searchParams.get("page") ?? 1) - 1]);
    if (method === "POST" && url.pathname === "/v3/memories/") {
      const [field, value] = Object.entries(body.filters as Record<string, string>)[0]!;
      const everyone = [
        ...Object.values(byUser).flat(),
        ...MEM0_AGENT_ONLY,
        ...MEM0_APP_ONLY,
      ] as any[];
      const all =
        field === "user_id" ? (byUser[value!] ?? []) : everyone.filter((m) => m[field!] === value);
      const n = Number(url.searchParams.get("page") ?? 1);
      const size = Number(url.searchParams.get("page_size") ?? 100);
      const more = n * size < all.length;
      const at = (p: number) => `https://api.mem0.ai/v3/memories/?page=${p}&page_size=${size}`;
      return Response.json({
        count: all.length,
        next: more ? at(n + 1) : null,
        previous: n > 1 ? at(n - 1) : null,
        results: all.slice((n - 1) * size, n * size),
      });
    }
    return undefined;
  };
}

/** Supermemory v5, as documented, holding `byNamespace`. */
export function supermemory(
  byNamespace: Record<string, { documents?: object[]; memories?: object[] }> = {
    user_4f8a: { documents: SM_DOCUMENTS, memories: SM_MEMORIES },
    "team/alpha": { memories: SM_TEAM },
  },
  namespaces: object = SM_NAMESPACES,
): Answer {
  return ({ method, url }) => {
    if (url.origin !== "https://api.supermemory.ai") return undefined;
    if (method === "GET" && url.pathname === "/namespaces") return Response.json(namespaces);
    const one = /^\/ns\/([^/]+)\/document\/([^/]+)$/.exec(url.pathname);
    if (method === "GET" && one) {
      const held = byNamespace[decodeURIComponent(one[1]!)] ?? {};
      const id = decodeURIComponent(one[2]!);
      const doc = held.documents?.find((d) => (d as { id: string }).id === id);
      if (!doc) return Response.json({ error: "Not found" }, { status: 404 });
      const memories = (held.memories ?? []).filter((m) =>
        (SM_LEARNED[id] ?? []).includes((m as { id: string }).id),
      );
      const wanted = url.searchParams.get("include")?.split(",") ?? [];
      return Response.json({ ...doc, ...(wanted.includes("memories") ? { memories } : {}) });
    }
    const listed = /^\/ns\/([^/]+)\/list\/(documents|memories|chunks)$/.exec(url.pathname);
    if (method === "POST" && listed) {
      const [, ns, kind] = listed;
      const held = byNamespace[decodeURIComponent(ns!)] ?? {};
      const records = (held as Record<string, object[]>)[kind!] ?? [];
      const size = Number(url.searchParams.get("limit") ?? 10);
      return Response.json(page(records, kind!, size, url.searchParams.get("cursor")).body);
    }
    return undefined;
  };
}

/** The memory API: `me` answers `who`, and `add` takes everything it is sent. */
export function alexein(who: object = PROJECT): Answer {
  return ({ url, body }) => {
    if (url.origin !== ALEXEIN) return undefined;
    const route = url.pathname.replace(/^\/v2\/(memory\/)?/, "");
    if (route === "me") return Response.json(who);
    if (route === "add")
      return Response.json(
        {
          items: body.items.map((i: any) => ({ id: i.id, status: "queued" })),
          waiting: body.items.length,
        },
        { status: 202 },
      );
    return Response.json({});
  };
}

/**
 * Stub `fetch`: each request goes to the first of `answers` that answers it, after any `before`
 * answer queued for it (a 429, say) is used up. Every request is recorded.
 */
export function serve(answers: Answer[], before: Answer[] = []): Request[] {
  const sent: Request[] = [];
  const queued = [...before];
  vi.stubGlobal("fetch", async (input: string | URL, init: RequestInit = {}) => {
    const url = new URL(String(input));
    const headers = Object.fromEntries(new Headers(init.headers).entries());
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    const bounded = init.signal instanceof AbortSignal && init.redirect === "error";
    const request = { method: init.method ?? "GET", url, headers, body, bounded };
    sent.push(request);
    for (let i = 0; i < queued.length; i++) {
      const early = queued[i]!(request);
      if (early) {
        queued.splice(i, 1);
        return early;
      }
    }
    for (const answer of answers) {
      const answered = answer(request);
      if (answered) return answered;
    }
    return Response.json({ detail: `no route ${url}` }, { status: 404 });
  });
  return sent;
}

export const at = (host: string) => (sent: Request[]) => sent.filter((r) => r.url.host === host);
export const adds = (sent: Request[]) =>
  sent.filter((r) => r.url.host === "memory.test" && r.url.pathname === "/v2/memory/add");

type Schema = Record<string, any>;
const CONTRACT = JSON.parse(
  readFileSync(new URL("../../../contract/openapi.json", import.meta.url), "utf8"),
);
const resolve = (s: Schema): Schema =>
  s.$ref ? resolve(CONTRACT.components.schemas[s.$ref.split("/").pop()]) : s;

/** Why `value` does not fit `schema` from the API's contract, or "" when it does. */
export function misfit(schema: Schema, value: unknown, where = "item"): string {
  const s = resolve(schema);
  if (s.anyOf)
    return s.anyOf.some((each: Schema) => !misfit(each, value, where))
      ? ""
      : `${where}: ${JSON.stringify(value)}`;
  const type = Array.isArray(value) ? "array" : value === null ? "null" : typeof value;
  if (s.type && s.type !== type && !(s.type === "integer" && type === "number"))
    return `${where}: not ${s.type}`;
  if (typeof value === "string") {
    if (s.maxLength !== undefined && value.length > s.maxLength)
      return `${where}: over ${s.maxLength}`;
    if (s.minLength !== undefined && value.length < s.minLength)
      return `${where}: under ${s.minLength}`;
    if (s.pattern && !new RegExp(s.pattern).test(value)) return `${where}: not ${s.pattern}`;
    if (s.enum && !s.enum.includes(value)) return `${where}: not one of ${s.enum}`;
  }
  if (Array.isArray(value)) {
    if (s.maxItems !== undefined && value.length > s.maxItems)
      return `${where}: over ${s.maxItems} items`;
    return value.map((v, i) => misfit(s.items ?? {}, v, `${where}[${i}]`)).find(Boolean) ?? "";
  }
  if (type === "object" && s.properties) {
    for (const name of s.required ?? [])
      if (!(name in (value as object))) return `${where}.${name}: missing`;
    for (const [name, v] of Object.entries(value as object)) {
      if (!s.properties[name]) return `${where}.${name}: not in the contract`;
      const why = misfit(s.properties[name], v, `${where}.${name}`);
      if (why) return why;
    }
  }
  return "";
}

export const ADD_SCHEMA = CONTRACT.components.schemas.Add;
