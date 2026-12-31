/** A JSON object, as the API sends it. */
export type Json = Record<string, unknown>;

export const object = (value: unknown): Json =>
  typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Json) : {};

export const list = <T = unknown>(value: unknown): T[] =>
  Array.isArray(value) ? (value as T[]) : [];

export const objects = (value: unknown): Json[] => list(value).map(object);

export const text = (value: unknown): string =>
  typeof value === "string" ? value : value === undefined || value === null ? "" : String(value);

export const maybe = (value: unknown): string | null =>
  typeof value === "string" ? value : value === undefined || value === null ? null : String(value);

export const strings = (value: unknown): string[] => list(value).map(text);

export const maybeStrings = (value: unknown): string[] | null =>
  Array.isArray(value) ? strings(value) : null;

export const count = (value: unknown): number =>
  typeof value === "number" ? value : Number(value) || 0;

export const maybeCount = (value: unknown): number | null =>
  value === undefined || value === null ? null : count(value);

export const bool = (value: unknown): boolean => value === true;

export function compact(body: Json): Json {
  return Object.fromEntries(
    Object.entries(body).filter(([, value]) => value !== undefined && value !== null),
  );
}
