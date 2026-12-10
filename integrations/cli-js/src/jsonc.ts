/**
 * Settings files in JSON with comments and trailing commas (Zed's, Kilo's, Amp's ...): read, and
 * one member set or taken out by editing the text where it stands, so the rest of the file - its
 * comments, order, spacing and line endings - stays as the person wrote it. Every edit is read back
 * before it is kept: one that would change any other value, or lose a comment, is refused.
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
  /** Past a byte order mark, which some editors put first. */
  i: number;
  /** Each comment passed, and where it starts. */
  readonly comments: [number, string][] = [];
  constructor(readonly text: string) {
    this.i = text.startsWith("\ufeff") ? 1 : 0;
  }

  fail(): never {
    throw new SyntaxError(`not JSON at character ${this.i}`);
  }

  /** Past whitespace and comments. */
  space(): void {
    const t = this.text;
    for (;;) {
      while (this.i < t.length && " \t\r\n".includes(t[this.i]!)) this.i++;
      const start = this.i;
      if (t.startsWith("//", this.i)) {
        const end = t.indexOf("\n", this.i);
        this.i = end < 0 ? t.length : end;
      } else if (t.startsWith("/*", this.i)) {
        const end = t.indexOf("*/", this.i + 2);
        if (end < 0) this.fail();
        this.i = end + 2;
      } else return;
      this.comments.push([start, t.slice(start, this.i)]);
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
      if (t[this.i] !== ":") this.fail();
      this.i++;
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

/** A file's top value, and each comment in it with where it starts. */
interface Parsed {
  root: Node;
  comments: [number, string][];
}

function parse(text: string): Parsed {
  const parser = new Parser(text);
  const root = parser.value();
  parser.space();
  if (parser.i < text.length) parser.fail();
  return { root, comments: parser.comments };
}

/** What a file holds; `{}` for one with nothing but whitespace or comments. Throws when it is
 *  not JSON with comments. */
export function readJsonc(text: string): unknown {
  return blank(text) ? {} : parse(text).root.value;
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

/** The text, read back to hold exactly `value` under `path`, and every comment `before` held but
 *  those in `gone`, the span the edit replaced; throws if it would not. */
function checked(
  text: string,
  before: Parsed,
  path: string[],
  value: unknown,
  gone?: [number, number],
): string {
  const after = parse(text);
  const kept = before.comments.filter(([at]) => !gone || at < gone[0] || at >= gone[1]);
  if (
    !same(after.root.value, changed(before.root.value, path, value)) ||
    !same(
      after.comments.map(([, comment]) => comment),
      kept.map(([, comment]) => comment),
    )
  )
    throw new Error("the edit would change more than Alexein's entry");
  return text;
}

/** How the file is written: its indent, its line ending, and whether it is all on one line. */
interface Style {
  unit: string;
  eol: string;
  flat: boolean;
}

function styleOf(text: string): Style {
  return {
    unit: /\n([ \t]+)["/]/.exec(text)?.[1] ?? "  ",
    eol: text.includes("\r\n") ? "\r\n" : "\n",
    flat: !text.replace(/[ \t\r\n]+$/, "").includes("\n"),
  };
}

/** The leading whitespace of the line `at` is on. */
function lineIndent(text: string, at: number): string {
  const start = text.lastIndexOf("\n", at - 1) + 1;
  return /^[ \t]*/.exec(text.slice(start))![0];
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
  const style = styleOf(text);
  if (blank(text)) {
    // What is there - a byte order mark, comments - stays, before the new object.
    const lead = text.replace(/[ \t\r\n]+$/, "");
    const json = JSON.stringify(changed({}, path, value), null, 2) + "\n";
    return `${lead}${/[^﻿]/.test(lead) ? style.eol : ""}${json.replace(/\n/g, style.eol)}`;
  }
  const before = parse(text);
  if (!before.root.members) throw new Error("its settings are not a JSON object");
  let node = before.root;
  for (let k = 0; k < path.length; k++) {
    const member = last(node.members!, path[k]!);
    if (!member) {
      const nested = path.slice(k + 1).reduceRight<unknown>((v, key) => ({ [key]: v }), value);
      return checked(insert(text, node, path[k]!, nested, style), before, path, value);
    }
    if (k === path.length - 1) {
      const indent = lineIndent(text, member.start);
      const edited =
        text.slice(0, member.node.start) + render(value, indent, style) + text.slice(member.end);
      return checked(edited, before, path, value, [member.node.start, member.end]);
    }
    if (!member.node.members) throw new Error(`its "${path[k]}" is not a JSON object`);
    node = member.node;
  }
  return text;
}

function render(value: unknown, indent: string, style: Style): string {
  return style.flat
    ? JSON.stringify(value)
    : JSON.stringify(value, null, style.unit).replace(/\n/g, `${style.eol}${indent}`);
}

function insert(text: string, node: Node, key: string, value: unknown, style: Style): string {
  const members = node.members!;
  const comma = members.length ? "," : "";
  if (style.flat) {
    const at = node.start + 1;
    return `${text.slice(0, at)}${JSON.stringify(key)}:${render(value, "", style)}${comma}${text.slice(at)}`;
  }
  const { eol } = style;
  const indent = members.length
    ? lineIndent(text, members[0]!.start)
    : lineIndent(text, node.start) + style.unit;
  const entry = `${JSON.stringify(key)}: ${render(value, indent, style)}`;
  const close = node.end - 1;
  if (!members.length && !text.slice(node.start + 1, close).trim())
    return `${text.slice(0, node.start + 1)}${eol}${indent}${entry}${eol}${lineIndent(text, node.start)}${text.slice(close)}`;
  const at = afterBrace(text, node.start);
  return `${text.slice(0, at)}${eol}${indent}${entry}${comma}${text.slice(at)}`;
}

/**
 * The member at `path` taken out, with its comma, every other byte kept; undefined when it is not
 * there. An object it leaves empty goes too, when it holds no comment: what `setIn` added, taken
 * out again.
 */
export function dropIn(text: string, path: string[]): string | undefined {
  if (blank(text)) return undefined;
  const before = parse(text);
  // Each member down `path`, with the object it is in.
  const chain: [Node, Member][] = [];
  let node = before.root;
  for (const key of path) {
    const member = node.members && last(node.members, key);
    if (!member) return undefined;
    chain.push([node, member]);
    node = member.node;
  }
  const holds = (at: number, span: { start: number; end: number }) =>
    at >= span.start && at < span.end;
  let k = chain.length - 1;
  while (
    k > 0 &&
    chain[k]![0].members!.length === 1 &&
    !before.comments.some(([at]) => holds(at, chain[k]![0]) && !holds(at, chain[k]![1]))
  )
    k--;
  const [parent, member] = chain[k]!;
  // Its comma: the one after it, else, for the last member, the one before it.
  const scan = new Parser(text);
  scan.i = member.end;
  scan.space();
  let comma = text[scan.i] === "," ? scan.i : undefined;
  const index = parent.members!.indexOf(member);
  if (comma === undefined && index > 0) {
    scan.i = parent.members![index - 1]!.end;
    scan.space();
    comma = scan.i;
  }
  let start = member.start;
  while (text[start - 1] === " " || text[start - 1] === "\t") start--;
  const edited =
    comma === undefined
      ? text.slice(0, start) + text.slice(member.end)
      : comma >= member.end
        ? text.slice(0, start) + text.slice(member.end, comma) + text.slice(comma + 1)
        : text.slice(0, comma) + text.slice(comma + 1, start) + text.slice(member.end);
  const at = comma !== undefined && comma < member.start ? start - 1 : start;
  return checked(withoutBlankLine(edited, at), before, path.slice(0, k + 1), undefined, [
    member.start,
    member.end,
  ]);
}

/** The text without the line `at` is on, when an edit left nothing on it. */
function withoutBlankLine(text: string, at: number): string {
  const start = text.lastIndexOf("\n", at - 1) + 1;
  const end = text.indexOf("\n", at);
  if (start === 0 || end < 0 || /[^ \t\r]/.test(text.slice(start, end))) return text;
  return text.slice(0, start) + text.slice(end + 1);
}
