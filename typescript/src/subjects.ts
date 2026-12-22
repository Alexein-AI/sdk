/**
 * What the routes about people and things answer: one subject whole, what a memory links to, how
 * the person writes, the lessons they taught assistants, and the rules they said yes or no to. Each
 * keeps its JSON in `raw`.
 */

import { type Json, count, maybe, maybeStrings, object, objects, strings, text } from "./json.js";
import { type Fact, parseFact } from "./memories.js";
import type { Value } from "./reads.js";

/**
 * How one person or thing relates to another, in words (`link`): the day it was said, the ref of
 * the fact that says it, and the ref of the excerpt that fact was learned from (null when unknown,
 * and on `subject()` links).
 */
export interface Link {
  readonly link: string;
  readonly ref: string;
  readonly date: string | null;
  readonly source: string | null;
  readonly raw: Json;
}

const parseLink = (raw: Json): Link => ({
  link: text(raw.link),
  ref: text(raw.ref),
  date: maybe(raw.date),
  source: maybe(raw.source),
  raw,
});

/**
 * A line for a model, with the refs of the facts it rests on: a subject's `about`, and a
 * conversation about it (whose one ref is an excerpt of that conversation).
 */
export interface Line {
  readonly text: string;
  readonly refs: string[];
  readonly date: string | null;
  readonly raw: Json;
}

/**
 * One person or thing by name, whole: `about`, a few lines on how it went; `values`, each
 * property's newest value; `timeline`, its facts oldest first; `conversations` about it; `links`
 * to other people and things. `facts` is 0 when memory holds nothing by that name, and then
 * `suggestions` names the nearest it does.
 */
export interface Subject {
  readonly name: string;
  readonly facts: number;
  readonly about: Line[];
  readonly values: Value[];
  readonly timeline: Fact[];
  readonly conversations: Line[];
  readonly links: Link[];
  readonly suggestions: string[] | null;
  readonly raw: Json;
}

export function parseSubject(value: unknown): Subject {
  const raw = object(value);
  return {
    name: text(raw.name),
    facts: count(raw.facts),
    about: objects(raw.about).map((a) => ({
      text: text(a.text),
      refs: strings(a.refs),
      date: null,
      raw: a,
    })),
    values: objects(raw.values).map((v) => ({
      attribute: text(v.attribute),
      value: text(v.value),
      since: maybe(v.since),
      negated: v.negated === true,
      raw: v,
    })),
    timeline: objects(raw.timeline).map(parseFact),
    conversations: objects(raw.conversations).map((c) => ({
      text: text(c.text),
      refs: c.ref ? [text(c.ref)] : [],
      date: maybe(c.date),
      raw: c,
    })),
    links: objects(raw.links).map(parseLink),
    suggestions: maybeStrings(raw.suggestions),
    raw,
  };
}

/** What the people and things one memory names link to, newest said first. Iterable. */
export interface Related extends Iterable<Link> {
  readonly links: Link[];
  readonly raw: Json;
}

export function parseRelated(value: unknown): Related {
  const raw = object(value);
  const links = objects(raw.links).map(parseLink);
  return { links, raw, [Symbol.iterator]: () => links[Symbol.iterator]() };
}

/**
 * A plain line for a model, and the refs of the facts it cites. `kind` says what it is: `style`
 * from `howTheyWork()` (`surface` names where it is for), or `lesson` from `lessons()` (`from` says
 * what it came from: `correction`, `feedback` or `said`). The counts a card rests on are in `raw`.
 */
export interface Card {
  readonly kind: string;
  readonly text: string;
  readonly refs: string[];
  readonly surface: string | null;
  readonly from: string[];
  readonly raw: Json;
}

const parseCard = (raw: Json): Card => ({
  kind: text(raw.kind),
  text: text(raw.text),
  refs: strings(raw.refs),
  surface: maybe(raw.surface),
  from: strings(raw.from),
  raw,
});

/**
 * How someone writes: `cards`, each their style on one surface; `voice`, how they write, or null
 * when memory has too few of their messages to say. `procedures` is empty: the API no longer fills
 * it.
 */
export interface Ways {
  readonly who: string;
  readonly cards: Card[];
  readonly procedures: string[];
  readonly voice: string | null;
  readonly raw: Json;
}

export function parseWays(value: unknown): Ways {
  const raw = object(value);
  return {
    who: text(raw.who),
    cards: objects(raw.cards).map(parseCard),
    procedures: strings(raw.procedures),
    voice: maybe(raw.voice),
    raw,
  };
}

/**
 * What an assistant should know before a task like `task`: `cards`, the lessons the person taught and
 * said yes to, most like it first. `lessons` is empty: the API does not fill it.
 */
export interface Lessons {
  readonly task: string;
  readonly cards: Card[];
  readonly lessons: Card[];
  readonly raw: Json;
}

export function parseLessons(value: unknown): Lessons {
  const raw = object(value);
  return {
    task: text(raw.task),
    cards: objects(raw.cards).map(parseCard),
    lessons: objects(raw.lessons).map(parseCard),
    raw,
  };
}

/**
 * How the person wants one kind of job done: `when`, the job it is for, its `steps` in order, and its
 * `ref`. `steps` is null where only its name was given: `open(ref)` reads it whole.
 */
export interface NamedProcedure {
  readonly when: string;
  readonly steps: string[] | null;
  readonly ref: string;
}

/**
 * The procedures the person said yes to: those closest to a job, nearest first, or the names of the
 * newest. `total` is how many they have. Closest is not the same job: often none of them is it.
 */
export interface Procedures {
  readonly procedures: NamedProcedure[];
  readonly total: number;
  readonly raw: Json;
}

export function parseProcedures(value: unknown): Procedures {
  const raw = object(value);
  return {
    procedures: objects(raw.procedures).map((one) => ({
      when: text(one.when),
      steps: maybeStrings(one.steps),
      ref: text(one.ref),
    })),
    total: count(raw.total),
    raw,
  };
}

/**
 * Something the person said that may be how they always want it: the id an answer names it by
 * (`rule`), its words, and the refs of the facts it came from. One suggested with an item's
 * `procedure` has no refs: it has `when` and `steps`, `by`, the app or key that sent it, and `said`,
 * the item's own words. The four are null on any other, but for `when` and `steps` once the person
 * reworded it.
 */
export interface Rule {
  readonly rule: string;
  readonly text: string;
  readonly refs: string[];
  readonly when: string | null;
  readonly steps: string[] | null;
  readonly by: string | null;
  readonly said: string | null;
  /** On one that waits: the ids of the rules followed now that a yes to it ends. Show the person those first. */
  readonly replaces: string[];
}

const parseRule = (raw: Json): Rule => ({
  rule: text(raw.rule),
  text: text(raw.text),
  refs: strings(raw.refs),
  when: maybe(raw.when),
  steps: maybeStrings(raw.steps),
  by: maybe(raw.by),
  said: maybe(raw.said),
  replaces: strings(raw.replaces),
});

/**
 * What the person taught their assistants: `rules`, which they said yes to and every assistant is
 * given; `proposed`, which wait for their answer and none is given.
 */
export interface Rules {
  readonly rules: Rule[];
  readonly proposed: Rule[];
  readonly raw: Json;
}

export function parseRules(value: unknown): Rules {
  const raw = object(value);
  return {
    rules: objects(raw.rules).map(parseRule),
    proposed: objects(raw.proposed).map(parseRule),
    raw,
  };
}

/**
 * The person's answer to a rule, kept: its id, a new one when they reworded it, whether assistants
 * are given it, and the ids of the rules a yes `replaced`, for the same job or in its earlier words.
 */
export interface RuleAnswer {
  readonly rule: string;
  readonly keep: boolean;
  readonly replaced: string[];
}

export function parseRuleAnswer(value: unknown): RuleAnswer {
  const raw = object(value);
  return { rule: text(raw.rule), keep: raw.keep === true, replaced: strings(raw.replaced) };
}
