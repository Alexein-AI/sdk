import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { AlexeinError, AuthenticationError, type Me, Memory } from "@alexein/sdk";

export const KEY = "ALEXEIN_API_KEY";
export const BASE_URL = "ALEXEIN_API_URL";

function nameOf(line: string): string {
  return line
    .split("=")[0]!
    .trim()
    .replace(/^export\s+/, "")
    .trim();
}

export function read(env: string): Record<string, string> {
  if (!existsSync(env)) return {};
  const values: Record<string, string> = {};
  for (const line of readFileSync(env, "utf8").split("\n")) {
    const at = line.indexOf("=");
    const name = nameOf(line);
    if (at >= 0 && name && !name.startsWith("#")) {
      values[name] = line
        .slice(at + 1)
        .trim()
        .replace(/^['"]|['"]$/g, "");
    }
  }
  return values;
}

export function put(env: string, name: string, value: string, replace: boolean): string {
  const text = existsSync(env) ? readFileSync(env, "utf8") : "";
  const lines = text.split("\n");
  if (lines.at(-1) === "") lines.pop();
  const at = lines.findIndex((line) => line.includes("=") && nameOf(line) === name);
  if (at >= 0) {
    if (!replace && read(env)[name]) return "kept";
    lines[at] = `${name}=${value}`;
    writeFileSync(env, lines.join("\n") + "\n");
    return "replaced";
  }
  const separator = !text || text.endsWith("\n") ? "" : "\n";
  writeFileSync(env, `${text}${separator}${name}=${value}\n`);
  return "added";
}

export function ignored(root: string): boolean {
  const path = join(root, ".gitignore");
  if (!existsSync(path)) return false;
  return readFileSync(path, "utf8")
    .split("\n")
    .some((line) => [".env", "/.env", ".env*", "*.env", ".env.*"].includes(line.trim()));
}

export interface Check {
  ok: boolean;
  writes: boolean | undefined;
  detail: string;
}

export type Checker = (key: string, baseUrl: string | undefined) => Promise<Check>;

export const PERSONAL =
  "a personal key (one person's memory: each user id names a collection in it, not an app user)";

export function described(me: Me): string {
  const org = me.orgName ?? me.org;
  const access = me.writes ? "reads and writes" : "reads only";
  if (me.space === "personal") return `${org ?? "this key"}, ${PERSONAL}, ${access}`;
  const project = me.projectName ?? me.project;
  const where = org && project ? `${org}/${project}` : (org ?? "this key");
  return `${where}, ${access}`;
}

export const check: Checker = async (key, baseUrl) => {
  try {
    const memory = new Memory({
      apiKey: key,
      baseUrl,
      timeout: 10_000,
      maxRetries: 0,
      integration: "cli",
    });
    const me = await memory.me();
    return { ok: true, writes: me.writes, detail: described(me) };
  } catch (error) {
    if (error instanceof AuthenticationError) {
      return { ok: false, writes: undefined, detail: "the service does not know this key" };
    }
    const said = error instanceof AlexeinError ? error.message : String(error);
    return { ok: false, writes: undefined, detail: `could not check it: ${said}` };
  }
};

export type Source = ".env" | "the environment" | undefined;

export function resolveKey(root: string): {
  key: string;
  baseUrl: string | undefined;
  keyFrom: Source;
  baseUrlFrom: Source;
} {
  const values = read(join(root, ".env"));
  const from = (name: string): [string | undefined, Source] =>
    values[name]
      ? [values[name], ".env"]
      : process.env[name]
        ? [process.env[name], "the environment"]
        : [undefined, undefined];
  const [key, keyFrom] = from(KEY);
  const [baseUrl, baseUrlFrom] = from(BASE_URL);
  return { key: key ?? "", baseUrl, keyFrom, baseUrlFrom };
}
