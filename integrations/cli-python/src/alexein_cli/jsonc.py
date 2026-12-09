"""Settings files in JSON with comments and trailing commas (Zed's, Kilo's, Amp's ...): read, and
one member set or taken out by editing the text where it stands, so the rest of the file - its
comments, order, spacing and line endings - stays as the person wrote it. Every edit is read back
before it is kept: one that would change any other value, or lose a comment, is refused. The same
as `@alexein/cli`'s `jsonc.ts`."""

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
        # Past a byte order mark, which some editors put first.
        self.i = 1 if text.startswith("\ufeff") else 0
        # Each comment passed, and where it starts.
        self.comments: list[tuple[int, str]] = []

    def fail(self) -> None:
        raise ValueError(f"not JSON at character {self.i}")

    def space(self) -> None:
        """Past whitespace and comments."""
        t = self.text
        while True:
            while self.i < len(t) and t[self.i] in " \t\r\n":
                self.i += 1
            start = self.i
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
            self.comments.append((start, t[start : self.i]))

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


@dataclass
class _Parsed:
    """A file's top value, and each comment in it with where it starts."""

    root: _Node
    comments: list[tuple[int, str]]


def _parse(text: str) -> _Parsed:
    parser = _Parser(text)
    root = parser.value()
    parser.space()
    if parser.i < len(text):
        parser.fail()
    return _Parsed(root, parser.comments)


def _blank(text: str) -> bool:
    parser = _Parser(text)
    parser.space()
    return parser.i >= len(text)


def read_jsonc(text: str) -> Any:
    """What a file holds; `{}` for one with nothing but whitespace or comments. Raises
    ValueError when it is not JSON with comments."""
    return {} if _blank(text) else _parse(text).root.value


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


def _checked(
    text: str,
    before: _Parsed,
    path: list[str],
    value: Any,
    gone: tuple[int, int] | None = None,
) -> str:
    """The text, read back to hold exactly `value` under `path`, and every comment `before` held
    but those in `gone`, the span the edit replaced; raises if it would not."""
    after = _parse(text)
    kept = [c for at, c in before.comments if gone is None or at < gone[0] or at >= gone[1]]
    if (
        not _same(after.root.value, _changed(before.root.value, path, value))
        or [c for _, c in after.comments] != kept
    ):
        raise ValueError("the edit would change more than Alexein's entry")
    return text


@dataclass(frozen=True)
class _Style:
    """How the file is written: its indent, its line ending, and whether it is all on one line."""

    unit: str
    eol: str
    flat: bool


def _style_of(text: str) -> _Style:
    found = re.search(r'\n([ \t]+)["/]', text)
    return _Style(
        unit=found.group(1) if found else "  ",
        eol="\r\n" if "\r\n" in text else "\n",
        flat="\n" not in text.rstrip(" \t\r\n"),
    )


def _line_indent(text: str, at: int) -> str:
    """The leading whitespace of the line `at` is on."""
    start = text.rfind("\n", 0, at) + 1
    found = re.match(r"[ \t]*", text[start:])
    return found.group() if found else ""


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


def _render(value: Any, indent: str, style: _Style) -> str:
    if style.flat:
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    rendered = json.dumps(value, indent=style.unit, ensure_ascii=False)
    return rendered.replace("\n", style.eol + indent)


def _insert(text: str, node: _Node, key: str, value: Any, style: _Style) -> str:
    members = node.members or []
    comma = "," if members else ""
    name = json.dumps(key, ensure_ascii=False)
    if style.flat:
        at = node.start + 1
        return f"{text[:at]}{name}:{_render(value, '', style)}{comma}{text[at:]}"
    eol = style.eol
    indent = (
        _line_indent(text, members[0].start)
        if members
        else _line_indent(text, node.start) + style.unit
    )
    entry = f"{name}: {_render(value, indent, style)}"
    close = node.end - 1
    if not members and not text[node.start + 1 : close].strip():
        closing = _line_indent(text, node.start)
        return f"{text[: node.start + 1]}{eol}{indent}{entry}{eol}{closing}{text[close:]}"
    at = _after_brace(text, node.start)
    return f"{text[:at]}{eol}{indent}{entry}{comma}{text[at:]}"


def set_in(text: str, path: list[str], value: Any) -> str:
    """`value` set under `path` (the last key the member's own), every other byte kept."""
    style = _style_of(text)
    if _blank(text):
        # What is there - a byte order mark, comments - stays, before the new object.
        lead = text.rstrip(" \t\r\n")
        made = json.dumps(_changed({}, path, value), indent=2, ensure_ascii=False) + "\n"
        between = style.eol if lead.lstrip("\ufeff") else ""
        return lead + between + made.replace("\n", style.eol)
    before = _parse(text)
    if before.root.members is None:
        raise ValueError("its settings are not a JSON object")
    node = before.root
    for k, key in enumerate(path):
        member = _last(node.members or [], key)
        if member is None:
            nested: Any = value
            for inner in reversed(path[k + 1 :]):
                nested = {inner: nested}
            return _checked(_insert(text, node, key, nested, style), before, path, value)
        if k == len(path) - 1:
            indent = _line_indent(text, member.start)
            edited = text[: member.node.start] + _render(value, indent, style) + text[member.end :]
            return _checked(edited, before, path, value, (member.node.start, member.end))
        if member.node.members is None:
            raise ValueError(f'its "{key}" is not a JSON object')
        node = member.node
    return text


def drop_in(text: str, path: list[str]) -> str | None:
    """The member at `path` taken out, with its comma, every other byte kept; None when it is not
    there. An object it leaves empty goes too, when it holds no comment: what `set_in` added,
    taken out again."""
    if _blank(text):
        return None
    before = _parse(text)
    # Each member down `path`, with the object it is in.
    chain: list[tuple[_Node, _Member]] = []
    node = before.root
    for key in path:
        member = _last(node.members, key) if node.members is not None else None
        if member is None:
            return None
        chain.append((node, member))
        node = member.node

    def holds(at: int, start: int, end: int) -> bool:
        return start <= at < end

    k = len(chain) - 1
    while k > 0:
        container, inner = chain[k]
        if len(container.members or []) != 1 or any(
            holds(at, container.start, container.end) and not holds(at, inner.start, inner.end)
            for at, _ in before.comments
        ):
            break
        k -= 1
    parent, member = chain[k]
    members = parent.members or []
    # Its comma: the one after it, else, for the last member, the one before it.
    scan = _Parser(text)
    scan.i = member.end
    scan.space()
    comma: int | None = scan.i if scan.at() == "," else None
    index = members.index(member)
    if comma is None and index > 0:
        scan.i = members[index - 1].end
        scan.space()
        comma = scan.i
    start = member.start
    while start > 0 and text[start - 1] in " \t":
        start -= 1
    if comma is None:
        edited, at = text[:start] + text[member.end :], start
    elif comma >= member.end:
        edited = text[:start] + text[member.end : comma] + text[comma + 1 :]
        at = start
    else:
        edited = text[:comma] + text[comma + 1 : start] + text[member.end :]
        at = start - 1
    return _checked(
        _without_blank_line(edited, at), before, path[: k + 1], _MISSING, (member.start, member.end)
    )


def _without_blank_line(text: str, at: int) -> str:
    """The text without the line `at` is on, when an edit left nothing on it."""
    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at)
    if start == 0 or end < 0 or re.search(r"[^ \t\r]", text[start:end]):
        return text
    return text[:start] + text[end + 1 :]
