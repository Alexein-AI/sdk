import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const TEMPLATES = fileURLToPath(new URL("../templates/", import.meta.url));

const MARK = /^\s*(?:#|\/\/) (>>>|<<<) ([a-z_]+)\s*$/;

export function render(
  template: string,
  parts: Iterable<string>,
  values: Record<string, string>,
): string {
  const kept = new Set(parts);
  const out: string[] = [];
  const skipping: string[] = [];
  for (const line of readFileSync(TEMPLATES + template, "utf8").split("\n")) {
    const mark = MARK.exec(line);
    if (mark) {
      const [, side, part] = mark as unknown as [string, string, string];
      if (side === ">>>" && !kept.has(part)) skipping.push(part);
      else if (side === "<<<" && skipping.at(-1) === part) skipping.pop();
      continue;
    }
    if (!skipping.length) out.push(line);
  }
  let text = out.join("\n").replace(/\n*$/, "\n");
  for (const [name, value] of Object.entries(values)) text = text.replaceAll(`{${name}}`, value);
  return text;
}
