package alexein

import "encoding/json"

// What the routes about people and things answer: one subject whole, what a memory links to, how
// the person works, and the lessons they taught assistants.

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
// "routine" or "style" from HowTheyWork (Surface names where a style is for), "lesson" from
// Lessons (From says what it came from: "correction", "feedback" or "said"), or "strategy",
// "failure" or "workflow" among a Lessons' Lessons. The counts a card rests on are in Raw.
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

// Ways is how someone works: Cards, each a routine or a writing style; Procedures, each
// routine's counts written out for a model; Voice, how they write, or "" when memory has too
// few of their messages to say.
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
// person taught, most like it first; Lessons, what earlier attempts at similar tasks taught.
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
