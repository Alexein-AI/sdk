package alexein

import "encoding/json"

// What the routes about people and things answer: one subject whole, what a memory links to, how
// the person writes, the lessons they taught assistants, and the rules they said yes or no to.

// Link is how one person or thing relates to another, in words: the day it was said, the ref of
// the fact that says it, and Source, the ref of the excerpt that fact was learned from ("" when
// unknown, and on Subject links).
type Link struct {
	Link   string
	Ref    string
	Date   string
	Source string
	Raw    json.RawMessage
}

func parseLink(raw json.RawMessage) Link {
	f, _ := fieldsOf(raw)
	return Link{
		Link: f.text("link"), Ref: f.text("ref"), Date: f.text("date"), Source: f.text("source"),
		Raw: rawOf(raw),
	}
}

// Line is a line for a model, with the refs of the facts it rests on: a subject's About, and a
// conversation about it (whose one ref is an excerpt of that conversation).
type Line struct {
	Text string
	Refs []string
	Date string
	Raw  json.RawMessage
}

// Subject is one person or thing by name, whole: About, a few lines on how it went; Values,
// each property's newest value; Timeline, its facts oldest first; Conversations about it; Links
// to other people and things. Facts is 0 when memory holds nothing by that name, and then
// Suggestions names the nearest it does.
type Subject struct {
	Name          string
	Facts         int
	About         []Line
	Values        []Value
	Timeline      []Fact
	Conversations []Line
	Links         []Link
	Suggestions   []string
	Raw           json.RawMessage
}

func parseSubject(raw json.RawMessage) *Subject {
	f, _ := fieldsOf(raw)
	return &Subject{
		Name:  f.text("name"),
		Facts: f.count("facts"),
		About: each(f, "about", func(raw json.RawMessage) Line {
			a, _ := fieldsOf(raw)
			return Line{Text: a.text("text"), Refs: a.strings("refs"), Raw: rawOf(raw)}
		}),
		Values:   each(f, "values", parseValue),
		Timeline: each(f, "timeline", parseFact),
		Conversations: each(f, "conversations", func(raw json.RawMessage) Line {
			c, _ := fieldsOf(raw)
			refs := []string{}
			if ref := c.text("ref"); ref != "" {
				refs = append(refs, ref)
			}
			return Line{Text: c.text("text"), Refs: refs, Date: c.text("date"), Raw: rawOf(raw)}
		}),
		Links:       each(f, "links", parseLink),
		Suggestions: f.maybeStrings("suggestions"),
		Raw:         rawOf(raw),
	}
}

// Related is what the people and things one memory names link to, newest said first.
type Related struct {
	Links []Link
	Raw   json.RawMessage
}

func parseRelated(raw json.RawMessage) *Related {
	f, _ := fieldsOf(raw)
	return &Related{Links: each(f, "links", parseLink), Raw: rawOf(raw)}
}

// Card is a plain line for a model, and the refs of the facts it cites. Kind says what it is:
// "style" from HowTheyWork (Surface names where it is for), or "lesson" from Lessons (From says
// what it came from: "correction", "feedback" or "said"). The counts a card rests on are in Raw.
type Card struct {
	Kind    string
	Text    string
	Refs    []string
	Surface string
	From    []string
	Raw     json.RawMessage
}

func parseCard(raw json.RawMessage) Card {
	f, _ := fieldsOf(raw)
	return Card{
		Kind: f.text("kind"), Text: f.text("text"), Refs: f.strings("refs"),
		Surface: f.text("surface"), From: f.strings("from"), Raw: rawOf(raw),
	}
}

// Ways is how someone writes: Cards, each their style on one surface; Voice, how they write, or
// "" when memory has too few of their messages to say. Procedures is empty: the API no longer
// fills it.
type Ways struct {
	Who        string
	Cards      []Card
	Procedures []string
	Voice      string
	Raw        json.RawMessage
}

func parseWays(raw json.RawMessage) *Ways {
	f, _ := fieldsOf(raw)
	return &Ways{
		Who: f.text("who"), Cards: each(f, "cards", parseCard),
		Procedures: f.strings("procedures"), Voice: f.text("voice"), Raw: rawOf(raw),
	}
}

// Lessons is what an assistant should know before a task like Task: Cards, the lessons the
// person taught and said yes to, most like it first. Lessons is empty: the API does not fill it.
type Lessons struct {
	Task    string
	Cards   []Card
	Lessons []Card
	Raw     json.RawMessage
}

func parseLessons(raw json.RawMessage) *Lessons {
	f, _ := fieldsOf(raw)
	return &Lessons{
		Task: f.text("task"), Cards: each(f, "cards", parseCard), Lessons: each(f, "lessons", parseCard),
		Raw: rawOf(raw),
	}
}

// NamedProcedure is how the person wants one kind of job done: When, the job it is for, its Steps
// in order, and its Ref. Steps is nil where only its name was given: Open(Ref) reads it whole.
type NamedProcedure struct {
	When  string
	Steps []string
	Ref   string
}

func parseNamedProcedure(raw json.RawMessage) NamedProcedure {
	f, _ := fieldsOf(raw)
	return NamedProcedure{When: f.text("when"), Steps: f.maybeStrings("steps"), Ref: f.text("ref")}
}

// Procedures is the procedures the person said yes to: those closest to a job, nearest first, or
// the names of the newest. Total is how many they have. Closest is not the same job: often none
// of them is it.
type Procedures struct {
	Procedures []NamedProcedure
	Total      int
	Raw        json.RawMessage
}

func parseProcedures(raw json.RawMessage) *Procedures {
	f, _ := fieldsOf(raw)
	return &Procedures{
		Procedures: each(f, "procedures", parseNamedProcedure), Total: f.count("total"), Raw: rawOf(raw),
	}
}

// Rule is something the person said that may be how they always want it: Rule, the id an answer
// names it by, its words, and the refs of the facts it came from. One suggested with an item's
// Procedure has no Refs: it has When and Steps, By, the app or key that sent it, and Said, the
// item's own words. The four are empty on any other, but for When and Steps once the person
// reworded it. On one that waits, Replaces holds the ids of the rules followed now that a yes to
// it ends: show the person those before they answer.
type Rule struct {
	Rule     string
	Text     string
	Refs     []string
	When     string
	Steps    []string
	By       string
	Said     string
	Replaces []string
}

func parseRule(raw json.RawMessage) Rule {
	f, _ := fieldsOf(raw)
	return Rule{Rule: f.text("rule"), Text: f.text("text"), Refs: f.strings("refs"),
		When: f.text("when"), Steps: f.maybeStrings("steps"), By: f.text("by"), Said: f.text("said"),
		Replaces: f.strings("replaces")}
}

// Rules is what the person taught their assistants: Rules, which they said yes to and every
// assistant is given; Proposed, which wait for their answer and none is given.
type Rules struct {
	Rules    []Rule
	Proposed []Rule
	Raw      json.RawMessage
}

func parseRules(raw json.RawMessage) *Rules {
	f, _ := fieldsOf(raw)
	return &Rules{
		Rules: each(f, "rules", parseRule), Proposed: each(f, "proposed", parseRule), Raw: rawOf(raw),
	}
}

// RuleAnswer is the person's answer to a rule, kept: its id, a new one when they reworded it,
// whether assistants are given it, and the ids of the rules a yes Replaced, for the same job or in
// its earlier words.
type RuleAnswer struct {
	Rule     string
	Keep     bool
	Replaced []string
	Raw      json.RawMessage
}

func parseRuleAnswer(raw json.RawMessage) *RuleAnswer {
	f, _ := fieldsOf(raw)
	return &RuleAnswer{Rule: f.text("rule"), Keep: f.boolean("keep"), Replaced: f.strings("replaced"), Raw: rawOf(raw)}
}
