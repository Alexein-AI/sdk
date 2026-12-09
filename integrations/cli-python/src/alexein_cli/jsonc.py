"""Settings files in JSON with comments and trailing commas (Zed's, Kilo's, Amp's ...): read, and
one member set or taken out by editing the text where it stands, so the rest of the file - its
comments, order and spacing - stays as the person wrote it. Every edit is read back before it is
kept: one that would change anything else is refused. The same as `@alexein/cli`'s `jsonc.ts`."""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from typing import Any

_LITERAL = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")
_MISSING = object()


@dataclass
class _Member:
    key: str
    # Where its key starts, and where its value ends.
    start: int
    end: int
    node: _Node


@dataclass
class _Node:
    start: int
    end: int
    value: Any
    # An object's members, in the order written; None for anything else.
    members: list[_Member] | None = field(default=None)


class _Parser:
    def __init__(self, text: str) -> None:
        self.text = text
        self.i = 0

    def fail(self) -> None:
        raise ValueError(f"not JSON at character {self.i}")

    def space(self) -> None:
        """Past whitespace and comments."""
        t = self.text
        while True:
            while self.i < len(t) and t[self.i].isspace():
                self.i += 1
            if t.startswith("//", self.i):
                end = t.find("\n", self.i)
                self.i = len(t) if end < 0 else end
            elif t.startswith("/*", self.i):
                end = t.find("*/", self.i + 2)
                if end < 0:
                    self.fail()
                self.i = end + 2
            else:
                return

    def at(self) -> str:
        return self.text[self.i] if self.i < len(self.text) else ""

    def value(self) -> _Node:
        self.space()
        t = self.text
        start = self.i
        c = self.at()
        if c == "{":
            return self.object()
        if c == "[":
            self.i += 1
            items: list[Any] = []
            while True:
                self.space()
                if self.at() == "]":
                    break
                items.append(self.value().value)
                self.space()
                if self.at() == ",":
                    self.i += 1
                elif self.at() != "]":
                    self.fail()
            self.i += 1
            return _Node(start, self.i, items)
        if c == '"':
            end = self.string()
            return _Node(start, end, json.loads(t[start:end]))
        found = _LITERAL.match(t, self.i)
        if not found:
            self.fail()
            raise AssertionError  # unreachable: for the type checker
        self.i = found.end()
        return _Node(start, self.i, json.loads(found.group()))

    def string(self) -> int:
        """Past a string; where it ends."""
        t = self.text
        j = self.i + 1
        while j < len(t) and t[j] != '"':
            j += 2 if t[j] == "\\" else 1
        if j >= len(t):
            self.fail()
        self.i = j + 1
        return self.i

    def object(self) -> _Node:
        t = self.text
        start = self.i
        self.i += 1
        members: list[_Member] = []
        while True:
            self.space()
            if self.at() == "}":
                break
            if self.at() != '"':
                self.fail()
            key_start = self.i
            key = json.loads(t[key_start : self.string()])
            self.space()
            if self.at() != ":":
                self.fail()
            self.i += 1
            node = self.value()
            members.append(_Member(key, key_start, node.end, node))
            self.space()
            if self.at() == ",":
                self.i += 1
            elif self.at() != "}":
                self.fail()
        self.i += 1
        return _Node(start, self.i, {m.key: m.node.value for m in members}, members)


def _parse(text: str) -> _Node:
    parser = _Parser(text)
    node = parser.value()
    parser.space()
    if parser.i < len(text):
        parser.fail()
    return node


def _blank(text: str) -> bool:
    parser = _Parser(text)
    parser.space()
    return parser.i >= len(text)


def read_jsonc(text: str) -> Any:
    """What a file holds; `{}` for one with nothing but whitespace or comments. Raises
    ValueError when it is not JSON with comments."""
    return {} if _blank(text) else _parse(text).value


def _same(a: Any, b: Any) -> bool:
    """Whether two values hold the same, whatever the order of their keys (and with 1 and True
    told apart, as JSON tells them)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, list) or isinstance(b, list):
        return (
            isinstance(a, list)
            and isinstance(b, list)
            and len(a) == len(b)  # pyright: ignore[reportUnknownArgumentType]
            and all(_same(x, y) for x, y in zip(a, b, strict=True))  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
        )
    if isinstance(a, dict) or isinstance(b, dict):
        return (
            isinstance(a, dict)
            and isinstance(b, dict)
            and a.keys() == b.keys()  # pyright: ignore[reportUnknownMemberType]
            and all(_same(a[k], b[k]) for k in a)  # pyright: ignore[reportUnknownVariableType]
        )
    return a == b


def _changed(root: Any, path: list[str], value: Any) -> Any:
    """`value` under `path` in a copy of `root`; `path` taken out when `value` is _MISSING."""
    result = copy.deepcopy(root)
    at = result
    for key in path[:-1]:
        if not isinstance(at.get(key), dict):
            at[key] = {}
        at = at[key]
    if value is _MISSING:
        at.pop(path[-1], None)
    else:
        at[path[-1]] = value
    return result


def _checked(text: str, before: Any, path: list[str], value: Any) -> str:
    """The text, read back to hold exactly `value` under `path`; raises if it would not."""
    if not _same(read_jsonc(text), _changed(before, path, value)):
        raise ValueError("the edit would change more than Alexein's entry")
    return text


def _line_indent(text: str, at: int) -> str:
    """The leading whitespace of the line `at` is on."""
    start = text.rfind("\n", 0, at) + 1
    found = re.match(r"[ \t]*", text[start:])
    return found.group() if found else ""


def _indent_unit(text: str) -> str:
    """The file's indent: the first indented line's, or two spaces."""
    found = re.search(r'\n([ \t]+)["/]', text)
    return found.group(1) if found else "  "


def _after_brace(text: str, open_at: int) -> int:
    """Where a member goes in an object opened at `open_at`: after a comment on the brace's line."""
    p = open_at + 1
    while p < len(text) and text[p] in " \t":
        p += 1
    if text.startswith("//", p):
        end = text.find("\n", p)
        return len(text) if end < 0 else end
    return open_at + 1


def _last(members: list[_Member], key: str) -> _Member | None:
    found = [m for m in members if m.key == key]
    return found[-1] if found else None


def _render(value: Any, indent: str, unit: str) -> str:
    return json.dumps(value, indent=unit, ensure_ascii=False).replace("\n", "\n" + indent)


def _insert(text: str, node: _Node, key: str, value: Any, unit: str) -> str:
    members = node.members or []
    indent = (
        _line_indent(text, members[0].start) if members else _line_indent(text, node.start) + unit
    )
    entry = f"{json.dumps(key, ensure_ascii=False)}: {_render(value, indent, unit)}"
    close = node.end - 1
    if not members and not text[node.start + 1 : close].strip():
        closing = _line_indent(text, node.start)
        return f"{text[: node.start + 1]}\n{indent}{entry}\n{closing}{text[close:]}"
    at = _after_brace(text, node.start)
    return f"{text[:at]}\n{indent}{entry}{',' if members else ''}{text[at:]}"


def set_in(text: str, path: list[str], value: Any) -> str:
    """`value` set under `path` (the last key the member's own), every other byte kept."""
    if _blank(text):
        return json.dumps(_changed({}, path, value), indent=2, ensure_ascii=False) + "\n"
    root = _parse(text)
    if root.members is None:
        raise ValueError("its settings are not a JSON object")
    unit = _indent_unit(text)
    node = root
    for k, key in enumerate(path):
        member = _last(node.members or [], key)
        if member is None:
            nested: Any = value
            for inner in reversed(path[k + 1 :]):
                nested = {inner: nested}
            return _checked(_insert(text, node, key, nested, unit), root.value, path, value)
        if k == len(path) - 1:
            indent = _line_indent(text, member.start)
            edited = text[: member.node.start] + _render(value, indent, unit) + text[member.end :]
            return _checked(edited, root.value, path, value)
        if member.node.members is None:
            raise ValueError(f'its "{key}" is not a JSON object')
        node = member.node
    return text


def drop_in(text: str, path: list[str]) -> str | None:
    """The member at `path` taken out, every other byte kept; None when it is not there."""
    if _blank(text):
        return None
    root = _parse(text)
    node = root
    for key in path[:-1]:
        member = _last(node.members, key) if node.members is not None else None
        if member is None or member.node.members is None:
            return None
        node = member.node
    members = node.members or []
    member = _last(members, path[-1])
    if member is None:
        return None
    start, end = member.start, member.end
    after = end
    while after < len(text) and text[after] in " \t\r\n":
        after += 1
    if after < len(text) and text[after] == ",":
        end = after + 1
        # The whole line, when the member starts one.
        line_start = text.rfind("\n", 0, start)
        if line_start >= 0 and not text[line_start + 1 : start].strip():
            start = line_start
    else:
        index = members.index(member)
        start = members[index - 1].end if index > 0 else node.start + 1
    return _checked(text[:start] + text[end:], root.value, path, _MISSING)
