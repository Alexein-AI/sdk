import { AlexeinError, errorFor, unreached } from "./errors.js";
import { type Json, object } from "./json.js";
import type { Settings } from "./settings.js";

export interface Call<T> {
  method: "GET" | "POST";
  path: string;
  body?: Json;
  headers?: Record<string, string>;
  parse: (body: unknown) => T;
}

const RETRIED = new Set([429, 503]);
const LONGEST_WAIT_MS = 60_000;

const SETS_USER_AGENT = typeof (globalThis as { document?: unknown }).document === "undefined";

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function requestId(): string {
  return `req_${globalThis.crypto.randomUUID().replaceAll("-", "")}`;
}

function pauseFor(attempt: number, response: Response | undefined): number | undefined {
  if (response !== undefined) {
    if (!RETRIED.has(response.status)) return undefined;
    const after = (response.headers.get("Retry-After") ?? "").trim();
    if (/^\d+(\.\d+)?$/.test(after)) {
      const ms = Number(after) * 1000;
      return ms <= LONGEST_WAIT_MS ? ms : undefined;
    }
  }
  return 500 * 2 ** attempt * (0.75 + Math.random() * 0.5);
}

async function bodyOf(response: Response): Promise<{ body: unknown; said: string }> {
  const said = await response.text();
  if (!said) return { body: {}, said };
  try {
    return { body: JSON.parse(said), said };
  } catch {
    return { body: undefined, said };
  }
}

export class Transport {
  constructor(private readonly settings: Settings) {}

  async send<T>(call: Call<T>, user?: string): Promise<T> {
    const rid = requestId();
    for (let attempt = 0; ; attempt++) {
      let response: Response | undefined;
      let failure: AlexeinError | undefined;
      try {
        response = await this.attempt(call, user, rid);
      } catch (error) {
        failure = unreached(error, rid);
      }
      if (response?.ok) return this.answer(response, call, rid);
      const pause = attempt < this.settings.maxRetries ? pauseFor(attempt, response) : undefined;
      if (pause === undefined) throw failure ?? (await this.refusal(response!, rid));
      await response?.body?.cancel().catch(() => {});
      await sleep(pause);
    }
  }

  private attempt<T>(call: Call<T>, user: string | undefined, rid: string): Promise<Response> {
    const headers: Record<string, string> = {
      Authorization: `Bearer ${this.settings.key}`,
      "X-Request-Id": rid,
      ...call.headers,
    };
    if (SETS_USER_AGENT) headers["User-Agent"] = this.settings.userAgent;
    if (user !== undefined) headers["X-Alexein-User"] = user;
    if (call.method === "POST") headers["Content-Type"] = "application/json";
    return this.settings.fetch(`${this.settings.baseUrl}/v2${call.path}`, {
      method: call.method,
      headers,
      body: call.method === "POST" ? JSON.stringify(call.body ?? {}) : undefined,
      signal: AbortSignal.timeout(this.settings.timeout),
    });
  }

  private async answer<T>(response: Response, call: Call<T>, rid: string): Promise<T> {
    const { body, said } = await bodyOf(response);
    if (body === undefined) {
      throw new AlexeinError(`${response.status}: the answer is not JSON: ${said.slice(0, 200)}`, {
        status: response.status,
        requestId: response.headers.get("X-Request-Id") ?? rid,
      });
    }
    return call.parse(body);
  }

  private async refusal(response: Response, rid: string): Promise<AlexeinError> {
    const { body, said } = await bodyOf(response);
    const json = body === undefined ? { detail: said.trim() } : object(body);
    return errorFor(response.status, json, response.headers.get("X-Request-Id") ?? rid);
  }
}
