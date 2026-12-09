package alexein

import (
	"encoding/json"
	"strings"
	"testing"
	"unicode/utf8"
)

// search: the result's parts, and Context(), the text of it for a prompt.

const (
	note        = "Values are listed as stated, newest first."
	knownLine   = "- Alice Chen · home city: Lisbon (said 2026-10-01); Berlin (said 2024-06-01)"
	factLine    = "- (said 2026-10-01) Alice lives in Lisbon"
	excerptLine = "- 2026-10-01: I just moved to Lisbon from Berlin for the new job at Acme."
)

func searched(doc string) *SearchResult { return parseSearchResult(json.RawMessage(doc)) }

func TestSearchReadsTheAnswerIntoTypedMemories(t *testing.T) {
	user, _ := dana(t, func(sent) reply { return ok(fixture(searchJSON)) })
	found, err := user.Search(bg, "Where does Alice live?", nil)
	if err != nil {
		t.Fatal(err)
	}
	if found.Query != "Where does Alice live?" || found.Answerable == nil || !*found.Answerable ||
		found.SearchID != "srch_7Hq2mN4xKd9" || found.Failed || found.Sources != nil {
		t.Fatalf("%+v", found)
	}
	types := []string{}
	for _, m := range found.Memories {
		types = append(types, m.MemoryType())
	}
	if strings.Join(types, ",") != "known,fact,excerpt" || strings.Join(found.Notes, "") != note {
		t.Fatalf("%v %v", types, found.Notes)
	}
	fact := found.Facts()[0]
	if fact.Ref != "mem_5pQ1zX8gHd2" || fact.Source != "mem_9fK2xQ7aLp3" || fact.Date != "" ||
		fact.Text != "(said 2026-10-01) Alice lives in Lisbon" {
		t.Fatalf("%+v", fact)
	}
	sameJSON(t, fact.Raw, factJSON)
	excerpt := found.Excerpts()[0]
	if excerpt.AddedAt != "2026-10-01T09:30:02+00:00" || excerpt.Session != "onboarding" ||
		strings.Join(excerpt.Roles, ",") != "user" {
		t.Fatalf("%+v", excerpt)
	}
	if len(found.Known()) != 1 || !strings.HasPrefix(found.Known()[0].Text, "Alice Chen") {
		t.Fatalf("%+v", found.Known())
	}
	if strings.Join(found.Refs(), ",") != "mem_5pQ1zX8gHd2,mem_9fK2xQ7aLp3" {
		t.Fatalf("refs %v", found.Refs())
	}
	sameJSON(t, found.Raw, searchJSON)
}

func TestSearchReadsSectionsDatesAndUnknownTypes(t *testing.T) {
	found := searched(`{"query": "q", "answerable": null, "sources": [{"a": 1}], "memories": [
		{"type": "known", "text": "k", "section": "current", "ref": null},
		{"type": "fact", "ref": "f", "text": "t", "date": "2026-10-01T09:30:00+00:00"},
		{"type": "hunch", "text": "a type this version does not know"},
		{"ref": "e", "text": "no type: an excerpt"}]}`)
	if found.Answerable != nil || len(found.Sources) != 1 || len(found.Memories) != 3 {
		t.Fatalf("%+v", found)
	}
	known, fact, excerpt := found.Memories[0].(Known), found.Memories[1].(Fact), found.Memories[2].(Excerpt)
	if known.Section != "current" || known.Ref != "" || fact.Date != "2026-10-01T09:30:00+00:00" {
		t.Fatalf("%+v %+v", known, fact)
	}
	if strings.Join(excerpt.Roles, ",") != "other" {
		t.Fatalf("an excerpt with no roles is someone else's: %v", excerpt.Roles)
	}
}

func TestUnavailableIsEmptyAndFailed(t *testing.T) {
	found := unavailableSearch("q")
	if found.Query != "q" || !found.Failed || found.Answerable != nil || len(found.Memories) != 0 || found.Context() != "" {
		t.Fatalf("%+v", found)
	}
}

func TestContextIsWhatTheOtherClientsWrite(t *testing.T) {
	found := searched(searchJSON)
	want := note + "\n\n" + knownLine + "\n" + factLine + "\n" + excerptLine
	if got := found.Context(); got != want {
		t.Fatalf("got\n%s\nwant\n%s", got, want)
	}
}

func TestContextHasNoBlankLineWithoutNotes(t *testing.T) {
	bare := searched(strings.Replace(searchJSON, `"notes": ["`+note+`"]`, `"notes": []`, 1))
	if got := bare.Context(); got != knownLine+"\n"+factLine+"\n"+excerptLine {
		t.Fatalf("got\n%s", got)
	}
	two := searched(`{"notes": ["one", "two"], "memories": [` + factJSON + `]}`)
	if got := two.Context(); got != "one\ntwo\n\n"+factLine {
		t.Fatalf("got %q", got)
	}
}

func TestContextCutsAtAWholeMemory(t *testing.T) {
	found := searched(searchJSON)
	head := note + "\n\n"
	chars := utf8.RuneCountInString
	if got := found.ContextMax(chars(head + knownLine)); got != head+knownLine {
		t.Fatalf("got %q", got)
	}
	if got := found.ContextMax(chars(head+knownLine) + 1 + chars(factLine)); got != head+knownLine+"\n"+factLine {
		t.Fatalf("got %q", got)
	}
	if got := found.ContextMax(chars(head+knownLine) - 1); got != "" {
		t.Fatalf("got %q", got)
	}
	whole := found.Context()
	for max := 0; max <= chars(whole)+1; max++ {
		cut := found.ContextMax(max)
		if chars(cut) > max || !strings.HasPrefix(whole, cut) {
			t.Fatalf("%d: %q", max, cut)
		}
	}
}

func TestContextIsEmptyWithNoMemories(t *testing.T) {
	if got := searched(`{"query": "q", "notes": ["n"], "memories": []}`).Context(); got != "" {
		t.Fatalf("got %q", got)
	}
}

func TestContextDatesAnExcerptOnlyWhenKnown(t *testing.T) {
	undated := searched(`{"memories": [` + strings.Replace(excerptJSON, `"date": "2026-10-01T09:30:00+00:00"`, `"date": null`, 1) + `]}`)
	if got := undated.Context(); got != "- I just moved to Lisbon from Berlin for the new job at Acme." {
		t.Fatalf("got %q", got)
	}
}

func TestContextKeepsEachMemoryOnOneLine(t *testing.T) {
	text := "Context: chat (app), 1 Oct 2026. Dana. Turn 1.\n\nDana: Vegetarian.\r\n No nuts. "
	quoted, _ := json.Marshal(text)
	found := searched(`{"notes": [], "memories": [{"type": "excerpt", "ref": "e", "date": "2026-10-01",
		"text": ` + string(quoted) + `}, ` + factJSON + `]}`)
	want := "- 2026-10-01: Context: chat (app), 1 Oct 2026. Dana. Turn 1. Dana: Vegetarian. No nuts.\n" + factLine
	if got := found.Context(); got != want {
		t.Fatalf("got\n%q\nwant\n%q", got, want)
	}
	if found.Excerpts()[0].Text != text {
		t.Fatal("the memory itself keeps its line breaks")
	}
}
