"""Settings files with comments: a member set or taken out, every other byte kept - the same as
`@alexein/cli`'s."""

from __future__ import annotations

import pytest

from alexein_cli.jsonc import drop_in, read_jsonc, set_in

ENTRY = {"url": "https://api.test/mcp"}


def test_reads_comments_trailing_commas_and_strings_that_look_like_comments() -> None:
    text = '// top\n{\n  "a": "http://x // y", /* b */ "b": [1, 2,],\n  "c": { "d": null, },\n}\n'
    assert read_jsonc(text) == {"a": "http://x // y", "b": [1, 2], "c": {"d": None}}
    assert read_jsonc("  // nothing\n") == {}
    for broken in ('{ "a": ', '{ "a": 1 } x'):
        with pytest.raises(ValueError):
            read_jsonc(broken)


def test_adds_a_member_after_a_comment_on_the_braces_line_and_takes_it_out() -> None:
    text = '{ // mine\n  "servers": {\n    "other": {}, // theirs\n  },\n}\n'
    added = set_in(text, ["servers", "alexein"], ENTRY)
    assert added == (
        '{ // mine\n  "servers": {\n    "alexein": {\n      "url": "https://api.test/mcp"\n'
        '    },\n    "other": {}, // theirs\n  },\n}\n'
    )
    assert drop_in(added, ["servers", "alexein"]) == text


def test_adds_the_object_a_member_goes_in_and_writes_an_empty_file() -> None:
    added = set_in('{\n\t"theme": "x"\n}', ["servers", "alexein"], ENTRY)
    assert read_jsonc(added) == {"servers": {"alexein": ENTRY}, "theme": "x"}
    assert '\t"servers": {' in added
    assert set_in("", ["servers", "alexein"], ENTRY) == (
        '{\n  "servers": {\n    "alexein": {\n      "url": "https://api.test/mcp"\n    }\n  }\n}\n'
    )
    assert read_jsonc(set_in("{}", ["a"], 1)) == {"a": 1}
    assert read_jsonc(set_in("{\n  // only a comment\n}", ["a"], 1)) == {"a": 1}


def test_replaces_a_member_that_is_there_and_leaves_the_rest() -> None:
    text = '{\n  "servers": { "alexein": { "url": "old" }, "b": 2 }, // c\n}'
    added = set_in(text, ["servers", "alexein"], ENTRY)
    assert read_jsonc(added) == {"servers": {"alexein": ENTRY, "b": 2}}
    assert "// c" in added
    assert set_in(added, ["servers", "alexein"], ENTRY) == added


def test_takes_out_the_last_and_the_only_member_and_nothing_that_is_not_there() -> None:
    assert drop_in('{ "a": 1, "alexein": 2 }', ["alexein"]) == '{ "a": 1 }'
    assert drop_in('{ "s": { "alexein": 2 } }', ["s", "alexein"]) == "{ }"
    assert drop_in('{ "s": { /* mine */ "alexein": 2 } }', ["s", "alexein"]) == (
        '{ "s": { /* mine */ } }'
    )
    assert drop_in('{ "a": 1 }', ["alexein"]) is None
    assert drop_in('{ "s": 1 }', ["s", "alexein"]) is None


def test_keeps_a_comment_on_the_line_before_the_last_member() -> None:
    text = (
        '{\n  "mcpServers": {\n    "other": {}, // keep me\n    "alexein": {"url": "u"}\n  }\n}\n'
    )
    assert drop_in(text, ["mcpServers", "alexein"]) == (
        '{\n  "mcpServers": {\n    "other": {} // keep me\n  }\n}\n'
    )
    text = '{\n  // first\n  "alexein": {},\n  // second\n  "b": 2\n}'
    assert drop_in(text, ["alexein"]) == '{\n  // first\n  // second\n  "b": 2\n}'


def test_keeps_a_byte_order_mark_line_endings_a_one_line_file_and_comments_alone() -> None:
    assert set_in('\ufeff{\n  "a": 1\n}\n', ["b"], 2) == '\ufeff{\n  "b": 2,\n  "a": 1\n}\n'
    assert set_in('{\r\n  "a": 1\r\n}\r\n', ["s", "alexein"], ENTRY) == (
        '{\r\n  "s": {\r\n    "alexein": {\r\n      "url": "https://api.test/mcp"\r\n'
        '    }\r\n  },\r\n  "a": 1\r\n}\r\n'
    )
    assert set_in('{"a":1}', ["s", "alexein"], ENTRY) == (
        '{"s":{"alexein":{"url":"https://api.test/mcp"}},"a":1}'
    )
    assert set_in("// mine\n", ["a"], 1) == '// mine\n{\n  "a": 1\n}\n'
    assert drop_in('{\r\n  "alexein": 1,\r\n  "a": 2\r\n}', ["alexein"]) == '{\r\n  "a": 2\r\n}'
    with pytest.raises(ValueError):
        read_jsonc("\x0b{}")


def test_refuses_what_is_not_an_object_to_put_the_member_in() -> None:
    with pytest.raises(ValueError):
        set_in("[]", ["a"], 1)
    with pytest.raises(ValueError):
        set_in('{ "servers": [] }', ["servers", "alexein"], ENTRY)
