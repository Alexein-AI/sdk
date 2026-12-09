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
    expect(dropIn('{ "a": 1, "alexein": 2 }', ["alexein"])).toBe('{ "a": 1 }');
    expect(dropIn('{ "s": { "alexein": 2 } }', ["s", "alexein"])).toBe("{ }");
    expect(dropIn('{ "s": { /* mine */ "alexein": 2 } }', ["s", "alexein"])).toBe(
      '{ "s": { /* mine */ } }',
    );
    expect(dropIn('{ "a": 1 }', ["alexein"])).toBeUndefined();
    expect(dropIn('{ "s": 1 }', ["s", "alexein"])).toBeUndefined();
  });

  it("keeps a comment on the line before the last member", () => {
    const text =
      '{\n  "mcpServers": {\n    "other": {}, // keep me\n    "alexein": {"url": "u"}\n  }\n}\n';
    expect(dropIn(text, ["mcpServers", "alexein"])).toBe(
      '{\n  "mcpServers": {\n    "other": {} // keep me\n  }\n}\n',
    );
    expect(dropIn('{\n  // first\n  "alexein": {},\n  // second\n  "b": 2\n}', ["alexein"])).toBe(
      '{\n  // first\n  // second\n  "b": 2\n}',
    );
  });

  it("keeps a byte order mark, line endings, a one-line file and comments alone", () => {
    expect(setIn('\ufeff{\n  "a": 1\n}\n', ["b"], 2)).toBe('\ufeff{\n  "b": 2,\n  "a": 1\n}\n');
    expect(setIn('{\r\n  "a": 1\r\n}\r\n', ["s", "alexein"], ENTRY)).toBe(
      '{\r\n  "s": {\r\n    "alexein": {\r\n      "url": "https://api.test/mcp"\r\n    }\r\n  },\r\n  "a": 1\r\n}\r\n',
    );
    expect(setIn('{"a":1}', ["s", "alexein"], ENTRY)).toBe(
      '{"s":{"alexein":{"url":"https://api.test/mcp"}},"a":1}',
    );
    expect(setIn("// mine\n", ["a"], 1)).toBe('// mine\n{\n  "a": 1\n}\n');
    expect(dropIn('{\r\n  "alexein": 1,\r\n  "a": 2\r\n}', ["alexein"])).toBe('{\r\n  "a": 2\r\n}');
    expect(() => readJsonc("\x0b{}")).toThrow();
  });

  it("refuses what is not an object to put the member in", () => {
    expect(() => setIn("[]", ["a"], 1)).toThrow();
    expect(() => setIn('{ "servers": [] }', ["servers", "alexein"], ENTRY)).toThrow();
  });
});
