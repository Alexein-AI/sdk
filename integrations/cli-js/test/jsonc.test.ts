/** Settings files with comments: a member set or taken out, every other byte kept. */

import { describe, expect, it } from "vitest";

import { dropIn, readJsonc, setIn } from "../src/jsonc.js";

const ENTRY = { url: "https://api.test/mcp" };

describe("jsonc", () => {
  it("reads comments, trailing commas and strings that look like comments", () => {
    expect(
      readJsonc(
        '// top\n{\n  "a": "http://x // y", /* b */ "b": [1, 2,],\n  "c": { "d": null, },\n}\n',
      ),
    ).toEqual({ a: "http://x // y", b: [1, 2], c: { d: null } });
    expect(readJsonc("  // nothing\n")).toEqual({});
    expect(() => readJsonc('{ "a": ')).toThrow();
    expect(() => readJsonc('{ "a": 1 } x')).toThrow();
  });

  it("adds a member to an object that has others, after a comment on the brace's line", () => {
    const text = '{ // mine\n  "servers": {\n    "other": {}, // theirs\n  },\n}\n';
    const set = setIn(text, ["servers", "alexein"], ENTRY);
    expect(set).toBe(
      '{ // mine\n  "servers": {\n    "alexein": {\n      "url": "https://api.test/mcp"\n    },\n    "other": {}, // theirs\n  },\n}\n',
    );
    expect(dropIn(set, ["servers", "alexein"])).toBe(text);
  });

  it("adds the object a member goes in when there is none, and to an empty file", () => {
    expect(readJsonc(setIn('{\n\t"theme": "x"\n}', ["servers", "alexein"], ENTRY))).toEqual({
      servers: { alexein: ENTRY },
      theme: "x",
    });
    expect(setIn('{\n\t"theme": "x"\n}', ["servers", "alexein"], ENTRY)).toContain(
      '\t"servers": {',
    );
    expect(setIn("", ["servers", "alexein"], ENTRY)).toBe(
      '{\n  "servers": {\n    "alexein": {\n      "url": "https://api.test/mcp"\n    }\n  }\n}\n',
    );
    expect(readJsonc(setIn("{}", ["a"], 1))).toEqual({ a: 1 });
    expect(readJsonc(setIn("{\n  // only a comment\n}", ["a"], 1))).toEqual({ a: 1 });
  });

  it("replaces a member that is there, and leaves the rest", () => {
    const text = '{\n  "servers": { "alexein": { "url": "old" }, "b": 2 }, // c\n}';
    const set = setIn(text, ["servers", "alexein"], ENTRY);
    expect(readJsonc(set)).toEqual({ servers: { alexein: ENTRY, b: 2 } });
    expect(set).toContain("// c");
    expect(setIn(set, ["servers", "alexein"], ENTRY)).toBe(set);
  });

  it("takes out the last member, the only member, and nothing that is not there", () => {
    expect(readJsonc(dropIn('{ "a": 1, "alexein": 2 }', ["alexein"])!)).toEqual({ a: 1 });
    expect(readJsonc(dropIn('{ "s": { "alexein": 2 } }', ["s", "alexein"])!)).toEqual({ s: {} });
    expect(dropIn('{ "a": 1 }', ["alexein"])).toBeUndefined();
    expect(dropIn('{ "s": 1 }', ["s", "alexein"])).toBeUndefined();
  });

  it("refuses what is not an object to put the member in", () => {
    expect(() => setIn("[]", ["a"], 1)).toThrow();
    expect(() => setIn('{ "servers": [] }', ["servers", "alexein"], ENTRY)).toThrow();
  });
});
