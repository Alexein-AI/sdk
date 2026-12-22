"""What the routes about people and things answer: one subject whole, what a memory links to, how
the person writes, the lessons they taught assistants, and the rules they said yes or no to. Each
keeps its JSON in `raw`."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from alexein._memories import Fact
from alexein._results import Value
from alexein._types import Json, listed


@dataclass(frozen=True)
class Link:
    """How one person or thing relates to another, in words (`link`): the day it was said, the
    ref of the fact that says it, and the ref of the excerpt that fact was learned from (None
    when unknown, and on `subject()` links)."""

    link: str
    ref: str
    date: str | None = None
    source: str | None = None

    @classmethod
    def parse(cls, raw: Json) -> Link:
        return cls(raw.get("link", ""), raw.get("ref", ""), raw.get("date"), raw.get("source"))


@dataclass(frozen=True)
class Line:
    """A line for a model, with the refs of the facts it rests on: a subject's `about`, and a
    conversation about it (whose one ref is an excerpt of that conversation)."""

    text: str
    refs: list[str] = field(default_factory=list[str])
    date: str | None = None


@dataclass(frozen=True)
class Subject:
    """One person or thing by name, whole: `about`, a few lines on how it went; `values`, each
    property's newest value; `timeline`, its facts oldest first; `conversations` about it;
    `links` to other people and things. `facts` is 0 when memory holds nothing by that name,
    and then `suggestions` names the nearest it does."""

    name: str
    facts: int
    about: list[Line]
    values: list[Value]
    timeline: list[Fact]
    conversations: list[Line]
    links: list[Link]
    suggestions: list[str] | None = None
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Subject:
        return cls(
            name=raw.get("name", ""),
            facts=int(raw.get("facts") or 0),
            about=[Line(a.get("text", ""), listed(a, "refs")) for a in listed(raw, "about")],
            values=[
                Value(v.get("attribute", ""), v.get("value", ""), v.get("since"))
                for v in listed(raw, "values")
            ],
            timeline=[Fact.parse(f) for f in listed(raw, "timeline")],
            conversations=[
                Line(c.get("text", ""), [c["ref"]] if c.get("ref") else [], c.get("date"))
                for c in listed(raw, "conversations")
            ],
            links=[Link.parse(link) for link in listed(raw, "links")],
            suggestions=raw.get("suggestions"),
            raw=raw,
        )


@dataclass(frozen=True)
class Related:
    """What the people and things one memory names link to, newest said first. Iterable."""

    links: list[Link]
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Related:
        return cls([Link.parse(link) for link in listed(raw, "links")], raw)

    def __iter__(self) -> Iterator[Link]:
        return iter(self.links)

    def __len__(self) -> int:
        return len(self.links)


@dataclass(frozen=True)
class Card:
    """A plain line for a model, and the refs of the facts it cites. `kind` says what it is:
    `style` from `how_they_work()` (`surface` names where it is for), or `lesson` from
    `lessons()` (`from_` says what it came from: `correction`, `feedback` or `said`). The counts a
    card rests on are in its `raw`."""

    kind: str
    text: str
    refs: list[str] = field(default_factory=list[str])
    surface: str | None = None
    from_: list[str] = field(default_factory=list[str])
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Card:
        return cls(
            kind=raw.get("kind", ""),
            text=raw.get("text", ""),
            refs=listed(raw, "refs"),
            surface=raw.get("surface"),
            from_=listed(raw, "from"),
            raw=raw,
        )


@dataclass(frozen=True)
class Ways:
    """How someone writes: `cards`, each their style on one surface; `voice`, how they write, or
    None when memory has too few of their messages to say. `procedures` is empty: the API no
    longer fills it."""

    who: str
    cards: list[Card]
    procedures: list[str]
    voice: str | None = None
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Ways:
        return cls(
            who=raw.get("who", ""),
            cards=[Card.parse(c) for c in listed(raw, "cards")],
            procedures=listed(raw, "procedures"),
            voice=raw.get("voice"),
            raw=raw,
        )


@dataclass(frozen=True)
class Lessons:
    """What an assistant should know before a task like `task`: `cards`, the lessons the person
    taught and said yes to, most like it first. `lessons` is empty: the API does not fill it."""

    task: str
    cards: list[Card]
    lessons: list[Card]
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Lessons:
        return cls(
            task=raw.get("task", ""),
            cards=[Card.parse(c) for c in listed(raw, "cards")],
            lessons=[Card.parse(c) for c in listed(raw, "lessons")],
            raw=raw,
        )


@dataclass(frozen=True)
class NamedProcedure:
    """How the person wants one kind of job done: `when`, the job it is for, its `steps` in order,
    and its `ref`. `steps` is None where only its name was given: `open(ref)` reads it whole."""

    when: str
    steps: list[str] | None
    ref: str

    @classmethod
    def parse(cls, raw: Json) -> NamedProcedure:
        return cls(when=raw.get("when", ""), steps=raw.get("steps"), ref=raw.get("ref", ""))


@dataclass(frozen=True)
class Procedures:
    """The procedures the person said yes to: those closest to a job, nearest first, or the names
    of the newest. `total` is how many they have. Closest is not the same job: often none is it."""

    procedures: list[NamedProcedure]
    total: int
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Procedures:
        return cls(
            procedures=[NamedProcedure.parse(p) for p in listed(raw, "procedures")],
            total=raw.get("total", 0),
            raw=raw,
        )


@dataclass(frozen=True)
class Rule:
    """Something the person said that may be how they always want it: the id an answer names it by
    (`rule`), its words, and the refs of the facts it came from. One suggested with an item's
    `procedure` has no refs: it has `when` and `steps`, `by`, the app or key that sent it, and
    `said`, the item's own words. The four are None on any other, but for `when` and `steps` once
    the person reworded it. On one that waits, `replaces` holds the ids of the rules followed now
    that a yes to it ends: show the person those before they answer."""

    rule: str
    text: str
    refs: list[str] = field(default_factory=list[str])
    when: str | None = None
    steps: list[str] | None = None
    by: str | None = None
    said: str | None = None
    replaces: list[str] = field(default_factory=list[str])

    @classmethod
    def parse(cls, raw: Json) -> Rule:
        return cls(
            rule=raw.get("rule", ""),
            text=raw.get("text", ""),
            refs=listed(raw, "refs"),
            when=raw.get("when"),
            steps=raw.get("steps"),
            by=raw.get("by"),
            said=raw.get("said"),
            replaces=listed(raw, "replaces"),
        )


@dataclass(frozen=True)
class Rules:
    """What the person taught their assistants: `rules`, which they said yes to and every assistant
    is given; `proposed`, which wait for their answer and none is given."""

    rules: list[Rule]
    proposed: list[Rule]
    raw: Json = field(default_factory=dict[str, Any], repr=False, compare=False)

    @classmethod
    def parse(cls, raw: Json) -> Rules:
        return cls(
            rules=[Rule.parse(r) for r in listed(raw, "rules")],
            proposed=[Rule.parse(r) for r in listed(raw, "proposed")],
            raw=raw,
        )


@dataclass(frozen=True)
class RuleAnswer:
    """The person's answer to a rule, kept: its id, a new one when they reworded it, whether
    assistants are given it, and the ids of the rules a yes `replaced`, for the same job or in its
    earlier words, which assistants are no longer given."""

    rule: str
    keep: bool
    replaced: list[str] = field(default_factory=list[str])

    @classmethod
    def parse(cls, raw: Json) -> RuleAnswer:
        return cls(raw.get("rule", ""), raw.get("keep") is True, listed(raw, "replaced"))
