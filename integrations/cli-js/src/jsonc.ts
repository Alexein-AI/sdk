/**
 * Settings files in JSON with comments and trailing commas (Zed's, Kilo's, Amp's ...): read, and
 * one member set or taken out by editing the text where it stands, so the rest of the file - its
 * comments, order and spacing - stays as the person wrote it. Every edit is read back before it is
 * kept: one that would change anything else is refused.
 */

interface Member {
  key: string;
  /** Where its key starts, and where its value ends. */
  start: number;
  end: number;
  node: Node;
}

interface Node {
  start: number;
  end: number;
  value: unknown;
  /** An object's members, in the order written; undefined for anything else. */
  members?: Member[];
}

class Parser {
  i = 0;
  constructor(readonly text: string) {}

  fail(): never {
    throw new SyntaxError(`not JSON at character ${this.i}`);
  }

  /** Past whitespace and comments. */
  space(): void {
    const t = this.text;
    for (;;) {
      while (this.i < t.length && /\s/.test(t[this.i]!)) this.i++;
      if (t.startsWith("//", this.i)) {
        const end = t.indexOf("\n", this.i);
        this.i = end < 0 ? t.length : end;
      } else if (t.startsWith("/*", this.i)) {
        const end = t.indexOf("*/", this.i + 2);
        if (end < 0) this.fail();
        this.i = end + 2;
      } else return;
    }
  }

  value(): Node {
    this.space();
    const t = this.text;
    const start = this.i;
    const c = t[this.i];
    if (c === "{") return this.object();
    if (c === "[") {
      this.i++;
      const items: unknown[] = [];
      for (;;) {
        this.space();
        if (t[this.i] === "]") break;
        items.push(this.value().value);
        this.space();
        if (t[this.i] === ",") this.i++;
        else if (t[this.i] !== "]") this.fail();
      }
      this.i++;
      return { start, end: this.i, value: items };
    }
    if (c === '"') return { start, end: this.string(), value: JSON.parse(t.slice(start, this.i)) };
    const literal = /-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null/y;
    literal.lastIndex = this.i;
    const found = literal.exec(t);
    if (!found) this.fail();
    this.i += found[0].length;
    return { start, end: this.i, value: JSON.parse(found[0]) };
  }

  /** Past a string; where it ends. */
  string(): number {
    const t = this.text;
    let j = this.i + 1;
    while (j < t.length && t[j] !== '"') j += t[j] === "\\" ? 2 : 1;
    if (j >= t.length) this.fail();
    this.i = j + 1;
    return this.i;
  }

  object(): Node {
    const t = this.text;
    const start = this.i++;
    const members: Member[] = [];
    for (;;) {
      this.space();
      if (t[this.i] === "}") break;
      if (t[this.i] !== '"') this.fail();
      const keyStart = this.i;
      const key = JSON.parse(t.slice(keyStart, this.string())) as string;
      this.space();
      if (t[this.i++] !== ":") this.fail();
      const node = this.value();
      members.push({ key, start: keyStart, end: node.end, node });
      this.space();
      if (t[this.i] === ",") this.i++;
      else if (t[this.i] !== "}") this.fail();
    }
    this.i++;
    const value: Record<string, unknown> = {};
    for (const m of members) value[m.key] = m.node.value;
    return { start, end: this.i, value, members };
  }
}

function parse(text: string): Node {
  const parser = new Parser(text);
  const node = parser.value();
  parser.space();
  if (parser.i < text.length) parser.fail();
  return node;
}

/** What a file holds; `{}` for one with nothing but whitespace or comments. Throws when it is
 *  not JSON with comments. */
export function readJsonc(text: string): unknown {
  return blank(text) ? {} : parse(text).value;
}

const blank = (text: string) => {
  const parser = new Parser(text);
  parser.space();
  return parser.i >= text.length;
};

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/** Whether two values hold the same, whatever the order of their keys. */
function same(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) || Array.isArray(b))
    return (
      Array.isArray(a) &&
      Array.isArray(b) &&
      a.length === b.length &&
      a.every((item, i) => same(item, b[i]))
    );
  if (isObject(a) && isObject(b)) {
    const keys = Object.keys(a);
    return (
      keys.length === Object.keys(b).length &&
      keys.every((k) => Object.hasOwn(b, k) && same(a[k], b[k]))
    );
  }
  return a === b;
}

/** `value` under `path` in a copy of `root`; `path` taken out when `value` is undefined. */
function changed(root: unknown, path: string[], value: unknown): unknown {
  const copy = structuredClone(root) as Record<string, unknown>;
  let at = copy;
  for (const key of path.slice(0, -1)) {
    if (!isObject(at[key])) at[key] = {};
    at = at[key] as Record<string, unknown>;
  }
  if (value === undefined) delete at[path.at(-1)!];
  else at[path.at(-1)!] = value;
  return copy;
}

/** The text with `value` under `path`, read back to hold exactly that; throws if it would not. */
function checked(text: string, before: unknown, path: string[], value: unknown): string {
  if (!same(readJsonc(text), changed(before, path, value)))
    throw new Error("the edit would change more than Alexein's entry");
  return text;
}

/** The leading whitespace of the line `at` is on. */
function lineIndent(text: string, at: number): string {
  const start = text.lastIndexOf("\n", at - 1) + 1;
  return /^[ \t]*/.exec(text.slice(start))![0];
}

/** The file's indent: the first indented line's, or two spaces. */
function indentUnit(text: string): string {
  return /\n([ \t]+)["/]/.exec(text)?.[1] ?? "  ";
}

/** Where a member goes in an object opened at `open`: after a comment on the line of the brace. */
function afterBrace(text: string, open: number): number {
  let p = open + 1;
  while (text[p] === " " || text[p] === "\t") p++;
  if (text.startsWith("//", p)) {
    const end = text.indexOf("\n", p);
    return end < 0 ? text.length : end;
  }
  return open + 1;
}

function last(members: Member[], key: string): Member | undefined {
  return members.filter((m) => m.key === key).at(-1);
}

/** `value` set under `path` (the last key the member's own), every other byte kept. */
export function setIn(text: string, path: string[], value: unknown): string {
  if (blank(text)) return JSON.stringify(changed({}, path, value), null, 2) + "\n";
  const root = parse(text);
  if (!root.members) throw new Error("its settings are not a JSON object");
  const unit = indentUnit(text);
  let node = root;
  for (let k = 0; k < path.length; k++) {
    const member = last(node.members!, path[k]!);
    if (!member) {
      const nested = path.slice(k + 1).reduceRight<unknown>((v, key) => ({ [key]: v }), value);
      return checked(insert(text, node, path[k]!, nested, unit), root.value, path, value);
    }
    if (k === path.length - 1) {
      const indent = lineIndent(text, member.start);
      const edited =
        text.slice(0, member.node.start) + render(value, indent, unit) + text.slice(member.end);
      return checked(edited, root.value, path, value);
    }
    if (!member.node.members) throw new Error(`its "${path[k]}" is not a JSON object`);
    node = member.node;
  }
  return text;
}

function render(value: unknown, indent: string, unit: string): string {
  return JSON.stringify(value, null, unit).replace(/\n/g, `\n${indent}`);
}

function insert(text: string, node: Node, key: string, value: unknown, unit: string): string {
  const members = node.members!;
  const indent = members.length
    ? lineIndent(text, members[0]!.start)
    : lineIndent(text, node.start) + unit;
  const entry = `${JSON.stringify(key)}: ${render(value, indent, unit)}`;
  const close = node.end - 1;
  if (!members.length && !text.slice(node.start + 1, close).trim())
    return `${text.slice(0, node.start + 1)}\n${indent}${entry}\n${lineIndent(text, node.start)}${text.slice(close)}`;
  const at = afterBrace(text, node.start);
  return `${text.slice(0, at)}\n${indent}${entry}${members.length ? "," : ""}${text.slice(at)}`;
}

/** The member at `path` taken out, every other byte kept; undefined when it is not there. */
export function dropIn(text: string, path: string[]): string | undefined {
  if (blank(text)) return undefined;
  const root = parse(text);
  let node = root;
  for (const key of path.slice(0, -1)) {
    const member = node.members && last(node.members, key);
    if (!member?.node.members) return undefined;
    node = member.node;
  }
  const members = node.members ?? [];
  const member = last(members, path.at(-1)!);
  if (!member) return undefined;
  let start = member.start;
  let end = member.end;
  let after = end;
  while (
    text[after] === " " ||
    text[after] === "\t" ||
    text[after] === "\n" ||
    text[after] === "\r"
  )
    after++;
  if (text[after] === ",") {
    end = after + 1;
    // The whole line, when the member starts one.
    const lineStart = text.lastIndexOf("\n", start - 1);
    if (lineStart >= 0 && !text.slice(lineStart + 1, start).trim()) start = lineStart;
  } else {
    const index = members.indexOf(member);
    start = index > 0 ? members[index - 1]!.end : node.start + 1;
  }
  return checked(text.slice(0, start) + text.slice(end), root.value, path, undefined);
}
