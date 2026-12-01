/**
 * `alexein import mem0` and `alexein import supermemory`: everything a Mem0 or Supermemory account
 * holds, read through its own API and added to Alexein, one app user for each of its users.
 *
 * Mem0: every user `GET /v1/entities/` lists, and each one's memories from `POST /v3/memories/`,
 * paged. Supermemory: every namespace `GET /namespaces` lists, and each one's documents (with their
 * text) and memories from `POST /ns/{namespace}/list/{type}`, paged by cursor; a memory Supermemory
 * learned from a document imported here, or inferred and never confirmed, is left out. Mem0 memories
 * with an agent and no user are counted, not imported. Both keys are read
 * from the environment, `MEM0_API_KEY` and `SUPERMEMORY_API_KEY`, as their own SDKs read them, and
 * neither is ever printed.
 *
 * Every item keeps its original id (`mem0-<id>`, `supermemory-doc-<id>`, `supermemory-mem-<id>`),
 * so a second run edits the items the first one added and never copies them, and its original time
 * as `at`. A rate limit (429, with or without `Retry-After`) and a passing failure are waited out.
 */

import { createHash } from "node:crypto";
import { parseArgs } from "node:util";

import { AuthenticationError, type Item, Memory } from "@alexein/sdk";

import * as credentials from "./credentials.js";
import { described } from "./env.js";
import { baseUrlFor, failed, findKey, type Io, Usage } from "./memory.js";
import { Console } from "./ui.js";

type Json = Record<string, unknown>;

/** One page read from a source: its records, and how many there are in all when it says. */
interface Page {
  total?: number;
  records: unknown[];
}

interface Source {
  name: string;
  /** The environment variable its key is read from. */
  keyVar: string;
  base: string;
  auth: (key: string) => string;
  /** What it holds for one user, in the order they are read. */
  kinds: readonly string[];
  users(read: Reader): AsyncIterable<string>;
  pages(read: Reader, user: string, kind: string): AsyncIterable<Page>;
  /**
   * The item a record becomes, or why it is left out. `learned` holds the ids of what the source
   * learned from the documents imported before it; undefined when every memory is wanted.
   */
  item(record: Json, kind: string, learned?: ReadonlySet<string>): Item | string;
  /** The ids of the memories the source learned from a document that was just imported. */
  learnedFrom?(read: Reader, user: string, document: Json): Promise<string[]>;
  /** What the account holds that no user's import reads, counted by why it is left out. */
  leftOut?(read: Reader): Promise<[string, number][]>;
}

/** The most one add takes: 500 items in a body of at most 1,000,000 bytes, with room to spare. */
const BATCH = 500;
const BATCH_BYTES = 950_000;
/** Waits a source asks for, and how many times a request is tried again. */
const RETRIES = 6;
const LONGEST_WAIT = 120;
/** Seconds a request to the source may take before it is tried again. */
const TIMEOUT = 60;
/** An app user id as the API takes it: printable ASCII, 1 to 128, no space at either end. */
const FITS = /^[!-~](?:[ -~]{0,126}[!-~])?$/;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}/;

const str = (value: unknown) => (typeof value === "string" ? value : undefined);
const nonEmpty = (value: unknown) => {
  const s = typeof value === "number" ? String(value) : str(value)?.trim();
  return s ? s : undefined;
};
/** An id as the source wrote it, spaces and all; undefined when it is blank or not text. */
const given = (value: unknown) => (typeof value === "string" && value.trim() ? value : undefined);
const record = (value: unknown): Json =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Json) : {};
const time = (value: unknown) => {
  const s = nonEmpty(value);
  return s && ISO_DAY.test(s) && s.length <= 40 ? s : undefined;
};
const sha = (text: string) => createHash("sha256").update(text).digest("hex").slice(0, 32);

/** The source's user id as an app user id: as it is, or a stable digest of one that cannot be. */
export function appUserFor(id: string): string {
  return FITS.test(id) ? id : `u_${sha(id)}`;
}

/** An item id from the source's own: the same on every run, and within the API's 512. */
function itemId(prefix: string, id: string): string {
  const whole = `${prefix}-${id}`;
  return whole.length <= 512 ? whole : `${prefix}-${sha(id)}`;
}

function cut(value: string | undefined, max: number) {
  return value && value.length > max ? value.slice(0, max) : value;
}

/** Each record of a list answered bare or in its `results` envelope. */
function results(body: unknown): unknown[] {
  if (Array.isArray(body)) return body;
  const listed = record(body).results;
  return Array.isArray(listed) ? listed : [];
}

/**
 * The source's API, read with its key. A 429, a 408 and a 5xx are tried again after the
 * `Retry-After` the answer gives, else after 1, 2, 4 ... seconds; an answer that asks for more
 * than two minutes ends the import, which a second run picks up.
 */
export class Reader {
  constructor(
    readonly source: Source,
    readonly key: string,
    readonly sleep: (seconds: number) => Promise<void>,
  ) {}

  url(path: string, query: Record<string, string | number | undefined> = {}): URL {
    const url = new URL(path, this.source.base);
    for (const [name, value] of Object.entries(query))
      if (value !== undefined) url.searchParams.set(name, String(value));
    return url;
  }

  /**
   * The JSON at `url`, always one `url()` made: only the source's own address is sent the key.
   * With `missing`, a 404 answers undefined instead of ending the import.
   */
  async json(url: URL, body?: Json, missing = false): Promise<unknown> {
    const { name, keyVar } = this.source;
    for (let attempt = 0; ; attempt++) {
      let answer: Response;
      try {
        answer = await fetch(url, {
          method: body === undefined ? "GET" : "POST",
          headers: {
            Authorization: this.source.auth(this.key),
            Accept: "application/json",
            ...(body === undefined ? {} : { "Content-Type": "application/json" }),
          },
          ...(body === undefined ? {} : { body: JSON.stringify(body) }),
          redirect: "error",
          signal: AbortSignal.timeout(TIMEOUT * 1000),
        });
      } catch (error) {
        if (attempt >= RETRIES)
          throw new Error(`${name} could not be reached: ${scrub(error, this.key)}`);
        await this.sleep(2 ** attempt);
        continue;
      }
      if (answer.ok) return answer.json();
      const { status } = answer;
      if (status === 404 && missing) return undefined;
      if (status === 401 || status === 403)
        throw new Error(`${name} refused the key in ${keyVar} (${status}): check it`);
      if ((status === 429 || status === 408 || status >= 500) && attempt < RETRIES) {
        const wait = retryAfter(answer.headers.get("Retry-After")) ?? 2 ** attempt;
        if (wait > LONGEST_WAIT) throw new Error(`${name} asks to wait ${Math.round(wait)} s`);
        await this.sleep(wait);
        continue;
      }
      const said = scrub((await answer.text()).slice(0, 300), this.key);
      throw new Error(`${name} answered ${status} to ${url.pathname}: ${said}`);
    }
  }
}

const SECONDS = /^\d+(?:\.\d+)?$/;
const HTTP_DATE = /^[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT$/;

/**
 * Seconds to wait: `Retry-After` as seconds or as an HTTP date; undefined for anything else, so the
 * backoff applies. alexein-cli (Python) reads it the same way.
 */
export function retryAfter(header: string | null, now = Date.now()): number | undefined {
  const said = header?.trim() ?? "";
  if (SECONDS.test(said)) return Number(said);
  if (!HTTP_DATE.test(said)) return undefined;
  const date = Date.parse(said);
  return Number.isNaN(date) ? undefined : Math.max(0, (date - now) / 1000);
}

/** Text that may be shown, with the key taken out wherever it appears. */
function scrub(said: unknown, key: string): string {
  const text = said instanceof Error ? said.message : String(said);
  return key ? text.split(key).join("***") : text;
}

/** Every Mem0 entity of one type: `user`, `agent`, `app` or `run`. */
async function* mem0Entities(read: Reader, type: string): AsyncIterable<string> {
  let url: URL | undefined = read.url("/v1/entities/");
  while (url) {
    const body = await read.json(url);
    for (const entity of results(body)) {
      const e = record(entity);
      const id = given(e.name) ?? given(e.id);
      if (id && String(e.type ?? "user").toLowerCase() === type) yield id;
    }
    // `next` is a whole URL; only its query is taken, so the key goes nowhere but Mem0's address.
    const next = nonEmpty(record(body).next);
    url = next
      ? read.url("/v1/entities/", Object.fromEntries(new URL(next, url).searchParams))
      : undefined;
  }
}

/** The memories `filters` scopes, a page at a time. */
async function* mem0Memories(read: Reader, filters: Json): AsyncIterable<Page> {
  for (let page = 1; ; page++) {
    const url = read.url("/v3/memories/", { page, page_size: 200 });
    const body = record(await read.json(url, { filters }));
    const records = results(body);
    yield { total: typeof body.count === "number" ? body.count : undefined, records };
    if (!body.next || !records.length) return;
  }
}

/** The entities whose memories can have no user, and how each is named when left out. */
const MEM0_UNOWNED = [
  ["agent", "agent_id", "with an agent and no user"],
  ["app", "app_id", "with an app or a run and no user"],
  ["run", "run_id", "with an app or a run and no user"],
] as const;

export const MEM0: Source = {
  name: "Mem0",
  keyVar: "MEM0_API_KEY",
  base: "https://api.mem0.ai",
  auth: (key) => `Token ${key}`,
  kinds: ["memories"],
  users: (read) => mem0Entities(read, "user"),
  pages: (read, user) => mem0Memories(read, { user_id: user }),
  // What an assistant said is kept under its agent_id with no user_id, and an app or a run can
  // hold memories of its own: no user's import reads them, so they are counted here, once each.
  async leftOut(read) {
    const why = new Map<string, string>();
    for (const [type, field, reason] of MEM0_UNOWNED)
      for await (const entity of mem0Entities(read, type))
        for await (const page of mem0Memories(read, { [field]: entity }))
          for (const m of page.records.map(record))
            if (!given(m.user_id) && !why.has(JSON.stringify(m.id)))
              why.set(JSON.stringify(m.id), reason);
    const counts = new Map<string, number>();
    for (const reason of why.values()) counts.set(reason, (counts.get(reason) ?? 0) + 1);
    return [...counts];
  },
  item(m) {
    const text = str(m.memory)?.trim();
    const id = nonEmpty(m.id);
    if (!text) return "no text";
    if (!id) return "no id";
    const about = Array.isArray(m.categories)
      ? m.categories.map((c) => nonEmpty(c)).filter((c) => c !== undefined)
      : [];
    const agent = nonEmpty(m.agent_id);
    const tags = [
      ...about.map((c) => `category:${c}`),
      ...(agent ? [`agent:${agent}`] : []),
    ].filter((tag) => tag.length <= 512);
    const at = time(m.created_at);
    const expires = time(m.expiration_date);
    const session = nonEmpty(m.session_id) ?? nonEmpty(m.run_id);
    const updated = nonEmpty(m.updated_at);
    return {
      id: itemId("mem0", id),
      kind: "note",
      text,
      ...(at ? { at } : {}),
      ...(expires ? { expires } : {}),
      ...(session ? { session: cut(session, 512) } : {}),
      ...(tags.length ? { about: tags.slice(0, 20) } : {}),
      metadata: {
        ...record(m.metadata),
        source: "mem0",
        mem0_id: id,
        ...(updated ? { mem0_updated_at: updated } : {}),
      },
    } as Item;
  },
};

export const SUPERMEMORY: Source = {
  name: "Supermemory",
  keyVar: "SUPERMEMORY_API_KEY",
  base: "https://api.supermemory.ai",
  auth: (key) => `Bearer ${key}`,
  kinds: ["documents", "memories"],
  async *users(read) {
    for (let page = 1; ; page++) {
      const body = record(await read.json(read.url("/namespaces", { page, limit: 100 })));
      const listed = Array.isArray(body.namespaces) ? body.namespaces : [];
      for (const entry of listed) {
        const name = given(record(entry).namespace);
        if (name) yield name;
      }
      const p = record(body.pagination);
      const more =
        typeof p.hasMore === "boolean"
          ? p.hasMore
          : Number(p.currentPage ?? page) < Number(p.totalPages ?? 0);
      if (!more || !listed.length) return;
    }
  },
  async *pages(read, namespace, kind) {
    const path = `/ns/${encodeURIComponent(namespace)}/list/${kind}`;
    const body = kind === "documents" ? { include: { content: true } } : ({} as Json);
    let cursor: string | undefined;
    let total: number | undefined;
    do {
      const query = { limit: 100, sort: "createdAt", order: "asc", cursor };
      const answer = record(await read.json(read.url(path, query), body));
      const records = Array.isArray(answer[kind]) ? (answer[kind] as unknown[]) : [];
      const p = record(answer.pagination);
      if (total === undefined && typeof p.totalItems === "number") total = p.totalItems;
      yield { total, records };
      cursor = records.length ? nonEmpty(p.nextCursor) : undefined;
    } while (cursor);
  },
  // A document's memories, when it has any: what Supermemory learned from it.
  async learnedFrom(read, namespace, document) {
    if (record(document.system).memoryCount === 0) return [];
    const path = `/ns/${encodeURIComponent(namespace)}/document/${encodeURIComponent(String(document.id))}`;
    // A 404 is a document gone since it was listed: it taught nothing still held.
    const answer = record(
      await read.json(read.url(path, { include: "memories" }), undefined, true),
    );
    const memories = Array.isArray(answer.memories) ? answer.memories : [];
    return memories.map((m) => nonEmpty(record(m).id)).filter((id) => id !== undefined);
  },
  item(r, kind, learned) {
    const id = nonEmpty(r.id);
    const system = record(r.system);
    const at = time(system.createdAt);
    if (!id) return "no id";
    if (kind === "documents") {
      const text = str(r.content)?.trim();
      if (!text) return "no text";
      const title = cut(nonEmpty(r.title), 512);
      const url = nonEmpty(r.url);
      const type = nonEmpty(r.type);
      return {
        id: itemId("supermemory-doc", id),
        kind: "document",
        text,
        ...(title ? { title } : {}),
        ...(at ? { at } : {}),
        metadata: {
          ...record(r.metadata),
          imported_from: "supermemory",
          supermemory_id: id,
          ...(type ? { supermemory_type: type } : {}),
          ...(url ? { supermemory_url: url } : {}),
        },
      } as Item;
    }
    const text = str(r.memory)?.trim();
    if (r.isForgotten === true) return "forgotten";
    if (!text) return "no text";
    if (learned?.has(id)) return "learned from an imported document";
    if (learned && r.isInference === true) return "inferred and never confirmed";
    return {
      id: itemId("supermemory-mem", id),
      kind: "note",
      text,
      ...(at ? { at } : {}),
      metadata: {
        ...record(r.metadata),
        imported_from: "supermemory",
        supermemory_id: id,
        ...(r.isStatic === true ? { supermemory_static: true } : {}),
        ...(r.isInference === true ? { supermemory_inferred: true } : {}),
      },
    } as Item;
  },
};

export const SOURCES: Record<string, Source> = { mem0: MEM0, supermemory: SUPERMEMORY };

const FLAGS = {
  from: { type: "string", multiple: true },
  user: { type: "string" },
  only: { type: "string" },
  "dry-run": { type: "boolean" },
  key: { type: "string" },
  "base-url": { type: "string" },
  help: { type: "boolean", short: "h" },
} as const;

export const ABOUT =
  "A Mem0 or Supermemory account moved into memory: <source> is mem0 or supermemory.";

const HELP = `Usage: alexein import <mem0 | supermemory> [options]

Everything a Mem0 or Supermemory account holds, added to memory: an app user for each of its users,
each item with its original id and time. The source's key comes from MEM0_API_KEY or
SUPERMEMORY_API_KEY. A second run edits what the first one added and never copies it.

Options:
  --from <id>              only this Mem0 user_id or Supermemory namespace (again for more)
  --user <id>              the app user to import one source user into; me for a personal key
  --only <type>            supermemory: documents, or every memory (both unless set)
  --dry-run                read it all and say what would be added; add nothing
  --key <key>              the key, instead of ALEXEIN_API_KEY or your login; - reads it from stdin
  --base-url <url>         memory's address, instead of ALEXEIN_API_URL or your login's
  -h, --help               this`;

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export interface ImportIo extends Io {
  /** How a wait the source asks for is waited: a test passes one that only records it. */
  sleep?: (seconds: number) => Promise<void>;
}

/** `alexein import <source> ...`. 0 when everything that could be imported was. */
export async function importMain(argv: string[], io: ImportIo): Promise<number> {
  const shell = io.shell ?? credentials.localShell();
  const console = io.console ?? new Console();
  try {
    let parsed;
    try {
      parsed = parseArgs({ args: argv, options: FLAGS, allowPositionals: true, strict: true });
    } catch (error) {
      throw new Usage((error as Error).message);
    }
    const { values: v, positionals } = parsed;
    if (v.help) {
      console.line(HELP);
      return 0;
    }
    const [from, ...extra] = positionals;
    const source = from === undefined ? undefined : SOURCES[from];
    if (!source || extra.length) throw new Usage("import mem0, or import supermemory");
    let kinds = source.kinds;
    if (v.only !== undefined) {
      if (kinds.length === 1)
        throw new Usage(`--only is for supermemory: ${source.name} holds memories`);
      if (!kinds.includes(v.only)) throw new Usage(`--only takes ${kinds.join(" or ")}`);
      kinds = [v.only];
    }
    const theirs = shell.env[source.keyVar]?.trim();
    if (!theirs) throw new Usage(`set ${source.keyVar} to your ${source.name} API key`);
    // Checked before it is sent: a header refuses other characters, and its error would show the key.
    if (!/^[!-~]+$/.test(theirs))
      throw new Usage(`${source.keyVar} holds a character no key has: set it again`);
    const dryRun = Boolean(v["dry-run"]);

    const found = findKey(v, shell, io.stdin);
    const memory = new Memory({
      apiKey: found.key,
      baseUrl: baseUrlFor(v, shell, found),
      integration: "cli",
      maxRetries: 5,
    });
    const me = await memory.me();
    if (!me.writes && !dryRun) throw new Error("this key only reads: import needs one that writes");

    const read = new Reader(source, theirs, io.sleep ?? wait);
    const users = v.from?.length ? [...new Set(v.from)] : await all(source.users(read));
    const into = v.user ?? (me.space === "personal" ? "me" : undefined);
    // With documents and memories both, a memory learned from a document imported here is left out.
    const linking = kinds.length > 1;
    if (into && users.length !== 1)
      throw new Usage(
        `${plural(users.length, "user")} in ${source.name} and one app user to put them in: ` +
          "name one source user with --from",
      );
    if (!users.length) {
      console.line(`${source.name} holds no users with this key: nothing to import.`);
      return 0;
    }

    console.line(
      `${dryRun ? "Dry run: reading" : "Importing"} ${source.name} into ${described(me)}.`,
    );
    const skipped = new Map<string, number>();
    let added = 0;
    let shown = false;
    for (const [at, user] of users.entries()) {
      const target = into ?? appUserFor(user);
      const them = memory.user(target);
      const learned = linking ? new Set<string>() : undefined;
      try {
        for (const kind of kinds) {
          let buffer: Item[] = [];
          let bytes = 0;
          let done = 0;
          let seen = 0;
          let total: number | undefined;
          const progress = () =>
            console.line(
              `  ${user} -> ${target}  ${kind} ${seen}${total === undefined ? "" : `/${total}`} read, ${done} ${dryRun ? "to add" : "added"}`,
            );
          const flush = async () => {
            if (!buffer.length) return;
            if (!dryRun) await them.add(buffer);
            done += buffer.length;
            buffer = [];
            bytes = 0;
            progress();
          };
          for await (const page of source.pages(read, user, kind)) {
            total ??= page.total;
            for (const r of page.records) {
              seen++;
              const item = source.item(record(r), kind, learned);
              const size =
                typeof item === "string" ? 0 : Buffer.byteLength(JSON.stringify(item)) + 1;
              const why = typeof item === "string" ? item : size > BATCH_BYTES ? "over 950 KB" : "";
              if (why) {
                skipped.set(why, (skipped.get(why) ?? 0) + 1);
                continue;
              }
              if (dryRun && !shown) {
                console.line(
                  `  The first item, as it would be added:\n${indent(JSON.stringify(item, null, 2))}`,
                );
                shown = true;
              }
              if (bytes + size > BATCH_BYTES) await flush();
              buffer.push(item as Item);
              if (learned && source.learnedFrom && kind === "documents")
                for (const id of await source.learnedFrom(read, user, record(r))) learned.add(id);
              bytes += size;
              if (buffer.length >= BATCH) await flush();
            }
          }
          await flush();
          if (!done) progress();
          added += done;
        }
      } catch (error) {
        throw stoppedAt(error, user, at, users.length);
      }
    }

    if (source.leftOut && !v.from?.length) {
      try {
        for (const [why, n] of await source.leftOut(read)) skipped.set(why, n);
      } catch (error) {
        console.line(`Could not count what no user holds: ${(error as Error).message}`);
      }
    }
    const left = [...skipped].map(([why, n]) => `${n} ${why}`);
    console.line(
      `${dryRun ? "Would add" : "Added"} ${plural(added, "item")} for ${plural(users.length, "app user")}` +
        `${left.length ? `; left out ${left.join(", ")}` : ""}.${dryRun ? " Nothing was added." : ""}`,
    );
    if (!into)
      console.line("Each user's app user id is after its ->: your app sends it as X-Alexein-User.");
    return 0;
  } catch (error) {
    return failed(console, error);
  }
}

/**
 * The error that stopped the import at one user, saying which and how to carry on: everything added
 * before it stays, and a run again with the same ids changes nothing of it.
 */
function stoppedAt(error: unknown, user: string, at: number, of: number): unknown {
  if (error instanceof Usage || error instanceof AuthenticationError || !(error instanceof Error))
    return error;
  const named = /^[\w.@:+/-]+$/.test(user) ? user : JSON.stringify(user);
  const after = at + 1 < of ? `, and --from for each user after it` : "";
  return new Error(
    `${error.message}. Stopped at ${named} (user ${at + 1} of ${of}); what was added stays. ` +
      `To carry on, run it again with --from ${named}${after}.`,
  );
}

const wait = (seconds: number) => new Promise<void>((done) => setTimeout(done, seconds * 1000));
const indent = (text: string) => text.replace(/^/gm, "    ");

async function all<T>(values: AsyncIterable<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const value of values) out.push(value);
  return out;
}
