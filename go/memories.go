package alexein

import (
	"encoding/json"
	"regexp"
	"strings"
	"unicode/utf8"
)

// The memories Search, Grep, Latest, Around and Open answer: known lines, facts and excerpts,
// told apart by their type. Each keeps the JSON it was read from as Raw.

// MemoryEntry is one memory: a [Known], a [Fact] or an [Excerpt]. Tell them apart with a type
// switch, or read the ones of one type with a result's Known, Facts and Excerpts.
type MemoryEntry interface {
	// MemoryType is "known", "fact" or "excerpt".
	MemoryType() string
}

// Known is a line memory takes to be true now.
type Known struct {
	Text string
	// Section is what kind of line: "rules", "current", "preferences", ...; "" when not said.
	Section string
	// Ref is the fact it came from, or "" for a line made of several.
	Ref string
	Raw json.RawMessage
}

// Fact is something learned from what was said, with its ref.
type Fact struct {
	// Ref opens it with user.Open; names it to Forget and Correct.
	Ref  string
	Text string
	// Source is the ref of the excerpt it came from, or "".
	Source string
	// Date is when it was said, or "".
	Date string
	Raw  json.RawMessage
}

// Excerpt is part of what was said or delivered, with its ref.
type Excerpt struct {
	Ref  string
	Text string
	// Date is when it happened, or "" when unknown.
	Date string
	// AddedAt is when memory took it.
	AddedAt string
	Session string
	// Roles are the roles of who spoke in it: "user", "assistant", "other" for someone else. A
	// line from Grep or Latest carries roles only when the person or an assistant spoke, so one
	// without is read as ["other"].
	Roles []string
	Raw   json.RawMessage
}

func (Known) MemoryType() string   { return "known" }
func (Fact) MemoryType() string    { return "fact" }
func (Excerpt) MemoryType() string { return "excerpt" }

func parseKnown(raw json.RawMessage) Known {
	f, _ := fieldsOf(raw)
	return Known{Text: f.text("text"), Section: f.text("section"), Ref: f.text("ref"), Raw: rawOf(raw)}
}

func parseFact(raw json.RawMessage) Fact {
	f, _ := fieldsOf(raw)
	return Fact{
		Ref: f.text("ref"), Text: f.text("text"), Source: f.text("source"), Date: f.text("date"),
		Raw: rawOf(raw),
	}
}

func parseExcerpt(raw json.RawMessage) Excerpt {
	f, _ := fieldsOf(raw)
	roles := []string{"other"}
	if _, sent := f["roles"]; sent {
		roles = f.strings("roles")
	}
	return Excerpt{
		Ref: f.text("ref"), Text: f.text("text"), Date: f.text("date"), AddedAt: f.text("added_at"),
		Session: f.text("session"), Roles: roles, Raw: rawOf(raw),
	}
}

// parseMemory is one memory by its type; nil for a type this version does not know.
func parseMemory(raw json.RawMessage) MemoryEntry {
	f, _ := fieldsOf(raw)
	switch kind, typed := f.text("type"), f.present("type"); {
	case kind == "known":
		return parseKnown(raw)
	case kind == "fact":
		return parseFact(raw)
	case kind == "excerpt" || !typed:
		// A line from grep or latest carries no type: everything such a list holds is an excerpt.
		return parseExcerpt(raw)
	}
	return nil
}

func parseMemories(f fields, key string) []MemoryEntry {
	out := []MemoryEntry{}
	for _, raw := range f.list(key) {
		if memory := parseMemory(raw); memory != nil {
			out = append(out, memory)
		}
	}
	return out
}

func refsOf(memories []MemoryEntry) []string {
	refs := []string{}
	for _, m := range memories {
		switch m := m.(type) {
		case Fact:
			if m.Ref != "" {
				refs = append(refs, m.Ref)
			}
		case Excerpt:
			if m.Ref != "" {
				refs = append(refs, m.Ref)
			}
		}
	}
	return refs
}

// lineBreak is a line break and the spaces around it: an excerpt's text is its header, a blank
// line, then what was said, often over several lines, and in a prompt each memory is one line.
var lineBreak = regexp.MustCompile(`[\s\v\x{85}\p{Z}\x{FEFF}]*[\r\n][\s\v\x{85}\p{Z}\x{FEFF}]*`)

// line is one memory as one line of a prompt: "- <text>", an excerpt with a date
// "- <YYYY-MM-DD>: <text>", its line breaks made spaces.
func line(memory MemoryEntry) string {
	var text, dated string
	switch m := memory.(type) {
	case Known:
		text = m.Text
	case Fact:
		text = m.Text
	case Excerpt:
		text = m.Text
		if m.Date != "" {
			dated = firstRunes(m.Date, 10) + ": "
		}
	}
	return "- " + dated + lineBreak.ReplaceAllString(strings.TrimSpace(text), " ")
}

func firstRunes(s string, n int) string {
	for i := range s {
		if n == 0 {
			return s[:i]
		}
		n--
	}
	return s
}

// SearchResult is what memory holds for a question. Memories come in order: known lines, then
// facts, then excerpts. Answerable is false when memory does not seem to hold the answer, and
// nil when it was not checked. Failed is true when a fail-open client could not reach memory,
// and the result is empty for that reason. SearchID is what Feedback takes to say how the
// search went ("" when failed).
type SearchResult struct {
	Query      string
	Answerable *bool
	Notes      []string
	Memories   []MemoryEntry
	// Sources is the sources the API sent, or nil when it sent none.
	Sources  []json.RawMessage
	Failed   bool
	SearchID string
	Raw      json.RawMessage
}

func parseSearchResult(raw json.RawMessage) *SearchResult {
	f, _ := fieldsOf(raw)
	return &SearchResult{
		Query:      f.text("query"),
		Answerable: f.maybeBool("answerable"),
		Notes:      f.strings("notes"),
		Memories:   parseMemories(f, "memories"),
		Sources:    f.list("sources"),
		SearchID:   f.text("search_id"),
		Raw:        rawOf(raw),
	}
}

// unavailableSearch is what a fail-open client answers when memory could not be reached.
func unavailableSearch(query string) *SearchResult {
	return &SearchResult{Query: query, Notes: []string{}, Memories: []MemoryEntry{}, Failed: true, Raw: emptyObject}
}

// Known is the known lines among the memories, in order.
func (r *SearchResult) Known() []Known { return ofType[Known](r.Memories) }

// Facts is the facts among the memories, in order.
func (r *SearchResult) Facts() []Fact { return ofType[Fact](r.Memories) }

// Excerpts is the excerpts among the memories, in order.
func (r *SearchResult) Excerpts() []Excerpt { return ofType[Excerpt](r.Memories) }

// Refs is every ref, in order: each opens with user.Open. Known lines have none.
func (r *SearchResult) Refs() []string { return refsOf(r.Memories) }

// Context is the text to paste into a prompt, at most 4000 characters: see [SearchResult.ContextMax].
func (r *SearchResult) Context() string { return r.ContextMax(4000) }

// ContextMax is the text to paste into a prompt: each note on its own line, a blank line, then
// each memory on its own line as "- <text>" (an excerpt with a date as "- <YYYY-MM-DD>: <text>";
// a memory's own line breaks made spaces), cut at a whole memory so it is never longer than
// maxChars characters. Empty when there are no memories, or when not even the first fits. The
// Python and TypeScript clients write the same text.
func (r *SearchResult) ContextMax(maxChars int) string {
	head := ""
	if len(r.Notes) > 0 {
		head = strings.Join(r.Notes, "\n") + "\n\n"
	}
	out := ""
	for _, memory := range r.Memories {
		var grown string
		if out == "" {
			grown = head + line(memory)
		} else {
			grown = out + "\n" + line(memory)
		}
		if utf8.RuneCountInString(grown) > maxChars {
			break
		}
		out = grown
	}
	return out
}

func ofType[T MemoryEntry](memories []MemoryEntry) []T {
	out := []T{}
	for _, m := range memories {
		if m, ok := m.(T); ok {
			out = append(out, m)
		}
	}
	return out
}

// Memories are memories in order, from Grep (with Pattern and Total), Latest (with Places when
// a place matched nothing: the places there are) or Around.
type Memories struct {
	Memories []MemoryEntry
	Pattern  string
	// Total is how many Grep matched, or nil when not said.
	Total *int
	// Places is nil unless Latest's place matched nothing.
	Places []string
	Raw    json.RawMessage
}

func parseMemoriesResult(raw json.RawMessage) *Memories {
	f, _ := fieldsOf(raw)
	return &Memories{
		Memories: parseMemories(f, "memories"),
		Pattern:  f.text("pattern"),
		Total:    f.maybeCount("total"),
		Places:   f.maybeStrings("places"),
		Raw:      rawOf(raw),
	}
}

// OpenedProcedure is how the person wants a job done, which they said yes to. Profile names a long
// one by its Ref.
type OpenedProcedure struct {
	Ref   string
	Text  string
	When  string
	Steps []string
	Raw   json.RawMessage
}

// MemoryType is "procedure".
func (OpenedProcedure) MemoryType() string { return "procedure" }

func parseProcedure(raw json.RawMessage) OpenedProcedure {
	f, _ := fieldsOf(raw)
	return OpenedProcedure{Ref: f.text("ref"), Text: f.text("text"), When: f.text("when"),
		Steps: f.strings("steps"), Raw: rawOf(raw)}
}

// Opened is one memory whole: an [Excerpt], a [Fact] with the excerpts it was learned from, or an
// [OpenedProcedure].
type Opened struct {
	// Memory is a Fact, an Excerpt or an OpenedProcedure.
	Memory  MemoryEntry
	Sources []Excerpt
	Raw     json.RawMessage
}

func parseOpened(raw json.RawMessage) *Opened {
	f, _ := fieldsOf(raw)
	memory := f["memory"]
	m, _ := fieldsOf(memory)
	opened := &Opened{Sources: each(f, "sources", parseExcerpt), Raw: rawOf(raw)}
	switch m.text("type") {
	case "fact":
		opened.Memory = parseFact(memory)
	case "procedure":
		opened.Memory = parseProcedure(memory)
	default:
		opened.Memory = parseExcerpt(memory)
	}
	return opened
}
