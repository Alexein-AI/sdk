"""What a caller sends: an item to add and who said it."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal, TypeAlias, TypedDict, cast

Json = dict[str, Any]
# A connector's kinds to narrow to: one, or several.
Kinds: TypeAlias = "str | Sequence[str]"
# How a search went, for `feedback`: wrong, the answer missing from it, or fine.
Verdict: TypeAlias = Literal["wrong", "missing", "ok"]


class Author(TypedDict, total=False):
    """Who said it. `id` is your stable id for the person, the strongest sign of who someone is;
    `email` and `handle` help memory recognise them elsewhere; `self` marks the app user whose
    memory this is."""

    id: str
    name: str
    email: str
    handle: str
    self: bool


class Procedure(TypedDict):
    """How the person wants a repeated job done: `when` it applies ("When releasing") and its
    `steps`, in order."""

    when: str
    steps: list[str]


class Item(TypedDict, total=False):
    """One thing to remember. Only `text` is required. Send it again with the same `id` to edit
    it; set `expires` (an ISO date) for what stops being true. `procedure`, on the app user's own
    words (an `author` with `self`), waits in `rules()` for their yes; None takes it back while it
    waits."""

    text: str
    kind: Literal["message", "document", "note"]
    id: str
    at: str
    author: str | Author
    role: str
    session: str
    title: str
    about: list[str]
    procedure: Procedure | None
    expires: str
    metadata: Json


def listed(raw: Json, key: str) -> list[Any]:
    """A list the API answered under `key`; empty when it sent none."""
    found = raw.get(key)
    return cast("list[Any]", found) if isinstance(found, list) else []
