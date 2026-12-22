package alexein

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"
)

// The result each answer becomes. Every result keeps the JSON it was read from as Raw.

// answered is a user whose every request is answered with doc.
func answered(t *testing.T, doc string) *User {
	t.Helper()
	user, _ := dana(t, func(sent) reply { return ok(fixture(doc)) })
	return user
}

func must[T any](t *testing.T) func(T, error) T {
	return func(got T, err error) T {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
		return got
	}
}

func TestGrepLatestAndAround(t *testing.T) {
	grep := must[*Memories](t)(answered(t, grepJSON).Grep(bg, "peanuts", nil))
	if grep.Pattern != "peanuts" || grep.Total == nil || *grep.Total != 1 || grep.Places != nil || len(grep.Memories) != 1 {
		t.Fatalf("%+v", grep)
	}
	if e := grep.Memories[0].(Excerpt); e.Session != "" || len(e.Roles) != 0 || e.Ref != "mem_7cJ4mE9tRw5" {
		t.Fatalf("%+v", e)
	}
	sameJSON(t, grep.Raw, grepJSON)
	nowhere := must[*Memories](t)(answered(t, latestNowhereJSON).Latest(bg, &LatestOptions{Place: "x"}))
	if len(nowhere.Memories) != 0 || len(nowhere.Places) != 3 || nowhere.Total != nil {
		t.Fatalf("%+v", nowhere)
	}
	around := must[*Memories](t)(answered(t, `{"memories": [`+excerptJSON+`]}`).Around(bg, "mem_9fK2xQ7aLp3", nil))
	if len(around.Memories) != 1 || around.Memories[0].MemoryType() != "excerpt" {
		t.Fatalf("%+v", around)
	}
}

func TestOpen(t *testing.T) {
	fact := must[*Opened](t)(answered(t, `{"memory": `+factJSON+`, "sources": [`+excerptJSON+`]}`).Open(bg, "mem_5pQ1zX8gHd2"))
	if f, ok := fact.Memory.(Fact); !ok || f.Source != "mem_9fK2xQ7aLp3" || len(fact.Sources) != 1 || fact.Sources[0].Session != "onboarding" {
		t.Fatalf("%+v", fact)
	}
	excerpt := must[*Opened](t)(answered(t, `{"memory": `+excerptJSON+`}`).Open(bg, "mem_9fK2xQ7aLp3"))
	if e, ok := excerpt.Memory.(Excerpt); !ok || e.Date != "2026-10-01T09:30:00+00:00" || len(excerpt.Sources) != 0 {
		t.Fatalf("%+v", excerpt)
	}
}

func TestHistory(t *testing.T) {
	h := must[*History](t)(answered(t, historyJSON).History(bg, "Alice Chen", nil))
	if h.Subject != "Alice Chen" || len(h.Values) != 2 || h.Values[1].Value != "Lisbon" ||
		h.Values[1].Since != "2026-10-01" || h.Values[1].Negated || h.Suggestions != nil {
		t.Fatalf("%+v", h)
	}
	missed := must[*History](t)(answered(t, historyMissedJSON).History(bg, "Alice", nil))
	if len(missed.Values) != 0 || strings.Join(missed.Suggestions, ",") != "Alice Chen" {
		t.Fatalf("%+v", missed)
	}
}

func TestSummarySourcesAndProfile(t *testing.T) {
	s := must[*Summary](t)(answered(t, summaryJSON).Summary(bg))
	if s.Items != 214 || s.First != "2024-06-01T10:02:00+00:00" || len(s.Known) != 1 || len(s.Sources) != 1 {
		t.Fatalf("%+v", s)
	}
	if src := s.Sources[0]; src.Provider != "github" || src.Connection != "acme-org" || src.Items != 96 || src.Ended != 3 {
		t.Fatalf("%+v", src)
	}
	sources := must[*Sources](t)(answered(t, `{"sources": [`+sourceJSON+`]}`).Sources(bg))
	if len(sources.Sources) != 1 || sources.Sources[0].Newest != "2026-10-02T17:21:40+00:00" {
		t.Fatalf("%+v", sources)
	}
	p := must[*Profile](t)(answered(t, profileJSON).Profile(bg, nil))
	if !strings.HasPrefix(p.Text, "What is true now:\n- Alice") || p.Updating || len(p.Lines) != 1 ||
		p.Lines[0].Section != "current" || p.Lines[0].Ref != "" {
		t.Fatalf("%+v", p)
	}
}

func TestFactsAndOpenItems(t *testing.T) {
	page := must[*FactsPage](t)(answered(t, factsJSON).Facts(bg, nil))
	if page.Next != "Kx7pW2qLm9vR" || len(page.Facts) != 1 || page.Facts[0].Date != "2026-10-01T09:30:00+00:00" {
		t.Fatalf("%+v", page)
	}
	open := must[*OpenItems](t)(answered(t, openItemsJSON).OpenItems(bg, nil))
	if len(open.Items) != 1 || *open.Items[0].AgeDays != 3 || open.Items[0].AddedAt != "2026-10-01T08:00:02+00:00" {
		t.Fatalf("%+v", open.Items)
	}
	if f := open.FollowUps[0]; f.Title != "Send the contract" || f.Who != "Bob" || *f.AgeDays != 4 {
		t.Fatalf("%+v", f)
	}
}

func TestItemsAndItem(t *testing.T) {
	page := must[*ItemsPage](t)(answered(t, itemsJSON).Items(bg, nil))
	if page.Next != "" || len(page.Items) != 2 {
		t.Fatalf("%+v", page)
	}
	note, stored := page.Items[0], page.Items[1]
	if strings.Join(note.About, ",") != "topic:diet" || note.Metadata["source"] != "crm" || note.Author != nil {
		t.Fatalf("%+v", note)
	}
	if stored.Author == nil || stored.Author.Name != "Alice Chen" || !stored.Author.Self || stored.About != nil ||
		stored.Status != "stored" || stored.Session != "onboarding" {
		t.Fatalf("%+v", stored)
	}
	named := parseStoredItem(json.RawMessage(`{"id": "x", "author": "Dana"}`))
	if named.AuthorText != "Dana" || named.Author != nil {
		t.Fatalf("%+v", named)
	}
	item := must[*StoredItem](t)(answered(t, `{"found": true, "item": `+storedJSON+`}`).Item(bg, "msg-001"))
	if item == nil || item.ID != "msg-001" {
		t.Fatalf("%+v", item)
	}
	if none := must[*StoredItem](t)(answered(t, `{"found": false}`).Item(bg, "nope")); none != nil {
		t.Fatalf("%+v", none)
	}
}

func TestStatusesForgetCorrectAndVersions(t *testing.T) {
	st := must[*Statuses](t)(answered(t, statusesJSON).Status(bg, []string{"msg-001", "nope-404"}))
	if by := st.ByID(); by["msg-001"] != "processed" || by["nope-404"] != "unknown" || st.Items[0].Reason != "" ||
		st.Items[1].Reason != "Memory holds nothing by this id." {
		t.Fatalf("%+v", st)
	}
	f := must[*Forgotten](t)(answered(t, forgottenJSON).Forget(bg, ForgetOptions{Items: []string{"i"}}))
	if f.Erased != (Erased{Items: 1, Facts: 1, Versions: 2, Waiting: 0, Relearning: 3}) || !f.Complete {
		t.Fatalf("%+v", f)
	}
	c := must[*Correction](t)(answered(t, correctionJSON).Correct(bg, "mem_5pQ1zX8gHd2", "x"))
	if c.Retracted != "mem_5pQ1zX8gHd2" || c.Replacement != "correction-334be8de711f8fde" {
		t.Fatalf("%+v", c)
	}
	v := must[*Versions](t)(answered(t, versionsJSON).Versions(bg, "pref-diet"))
	if v.State != "forgotten" || len(v.History) != 2 || *v.History[0].Version != 1 || v.History[1].Version != nil ||
		v.History[1].Why != "forgotten" || v.History[1].Item != nil {
		t.Fatalf("%+v", v)
	}
	sameJSON(t, v.History[0].Item, `{"id": "pref-diet", "kind": "note", "text": "Alice is vegetarian."}`)
}

func TestExportReadsEntriesOrRecords(t *testing.T) {
	old := must[*ExportPage](t)(answered(t, exportJSON).Export(bg, nil))
	if old.User != "user_42" || old.ExportedAt == "" || len(old.Records) != 2 || old.Records[1].Type != "fact" ||
		strings.Join(old.Withheld, ",") != "version" || old.Next != "" {
		t.Fatalf("%+v", old)
	}
	sameJSON(t, old.Records[0].Raw, `{"type": "item", "id": "pref-diet", "text": "Alice is vegan.", "status": "stored"}`)
	now := must[*ExportPage](t)(answered(t, strings.Replace(exportJSON, `"records"`, `"entries"`, 1)).Export(bg, nil))
	if len(now.Records) != 2 || now.Records[0].Type != "item" {
		t.Fatalf("%+v", now)
	}
}

func TestMeUsersAndDelete(t *testing.T) {
	client, _ := newMemory(t, func(s sent) reply {
		if s.route() == "me" {
			return ok(fixture(meJSON))
		}
		return ok(fixture(usersJSON))
	})
	me := must[*Me](t)(client.Me(bg))
	if me.Kind != "key" || me.KeyID != "key_3f9a1c2b7d4e" || !me.Writes || me.CreatedBy != "dev@acme.com" ||
		me.OrgName != "Acme" || me.ProjectName != "Production" || me.Space != "project" || me.Org != "o7k2m9qx4ab" {
		t.Fatalf("%+v", me)
	}
	if !strings.Contains(string(me.Raw), `"created"`) {
		t.Fatal("a field this version does not name is kept in Raw")
	}
	users := must[*UsersPage](t)(client.Users(bg, nil))
	if len(users.Users) != 2 || users.Users[0].Facts != 41 || users.Users[0].LastWrite != "2026-10-01T09:14:02Z" ||
		users.Users[1].LastWrite != "" || users.Next != "" {
		t.Fatalf("%+v", users)
	}
	d := must[*Deleted](t)(answered(t, deletedJSON).Delete(bg))
	if d.User != "user_42" || !d.Deleted {
		t.Fatalf("%+v", d)
	}
}

func TestSubjectRelatedWaysAndLessons(t *testing.T) {
	s := must[*Subject](t)(answered(t, subjectJSON).Subject(bg, "Acme billing migration", nil))
	if s.Facts != 23 || strings.Join(s.About[0].Refs, ",") != "mem_f6,mem_f3" || s.Values[0].Value != "2026-11-23" ||
		s.Timeline[0].Source != "mem_e1" || s.Conversations[0].Refs[0] != "mem_e1" || s.Conversations[0].Date != "2026-08-04" ||
		s.Links[0].Source != "" || s.Suggestions != nil {
		t.Fatalf("%+v", s)
	}
	unknown := must[*Subject](t)(answered(t, subjectUnknownJSON).Subject(bg, "billing", nil))
	if unknown.Facts != 0 || unknown.Suggestions[0] != "acme billing migration" || len(unknown.About) != 0 {
		t.Fatalf("%+v", unknown)
	}
	r := must[*Related](t)(answered(t, relatedJSON).Related(bg, "mem_f2"))
	if len(r.Links) != 1 || r.Links[0].Link != "Alice works at Acme" || r.Links[0].Source != "mem_e9" {
		t.Fatalf("%+v", r)
	}
	w := must[*Ways](t)(answered(t, waysJSON).HowTheyWork(bg, nil))
	if w.Who != "Alice Chen" || len(w.Cards) != 2 || w.Cards[1].Surface != "slack" || w.Voice != "slack: 412 messages" ||
		!strings.Contains(string(w.Cards[0].Raw), "messages") {
		t.Fatalf("%+v", w)
	}
	l := must[*Lessons](t)(answered(t, lessonsJSON).Lessons(bg, "Draft a reply to Ada"))
	if l.Cards[0].From[0] != "correction" || len(l.Lessons) != 0 {
		t.Fatalf("%+v", l)
	}
}

func TestProceduresAreTheClosestToAJob(t *testing.T) {
	p := must[*Procedures](t)(answered(t, proceduresJSON).Procedures(bg, "cutting a release"))
	if p.Total != 7 || p.Procedures[0].Steps[1] != "Ask me" || p.Procedures[1].Steps != nil || p.Procedures[1].Ref != "mem_p2" {
		t.Fatalf("%+v", p)
	}
}

func TestASuggestedProcedureWaitsAndOpens(t *testing.T) {
	steps := &Procedure{When: "When releasing", Steps: []string{"Run the tests", "Put it on staging"}}
	item, err := shape(Item{Text: "t", Procedure: steps}, AddOptions{})
	if err != nil || item["procedure"] != steps {
		t.Fatalf("%v %v", item, err)
	}
	item, _ = shape(Item{Text: "t", DropProcedure: true}, AddOptions{})
	if held, sent := item["procedure"]; !sent || held != nil {
		t.Fatalf("taking it back is a null, sent: %v", item)
	}
	added := parseAddResult([]byte(`{"items": [{"id": "r", "status": "stored", "procedure": "waiting",
		"rule": "r3", "review": "https://app.example/rules/r3"}, {"id": "s", "status": "stored"}]}`))
	if a := added.Items[0]; a.Procedure != "waiting" || a.Rule != "r3" || a.Review != "https://app.example/rules/r3" {
		t.Fatalf("%+v", added)
	}
	if a := added.Items[1]; a.Procedure != "" || a.Rule != "" || a.Review != "" {
		t.Fatalf("%+v", added)
	}
	r := must[*Rules](t)(answered(t, `{"rules": [], "proposed": [{"rule": "r3", "text": "x", "refs": [],
		"when": "When releasing", "steps": ["Run the tests"], "by": "Claude", "said": "s", "replaces": ["r1"]}]}`).Rules(bg))
	if p := r.Proposed[0]; len(p.Replaces) != 1 || p.Replaces[0] != "r1" || p.When != "When releasing" || len(p.Steps) != 1 || p.By != "Claude" || p.Said != "s" {
		t.Fatalf("%+v", p)
	}
	o := must[*Opened](t)(answered(t, `{"memory": {"type": "procedure", "ref": "mem_r3", "text": "x",
		"when": "When releasing", "steps": ["Run the tests"]}}`).Open(bg, "mem_r3"))
	if p, ok := o.Memory.(OpenedProcedure); !ok || p.Steps[0] != "Run the tests" {
		t.Fatalf("%+v", o)
	}
}

func TestRulesAndTheirAnswer(t *testing.T) {
	r := must[*Rules](t)(answered(t, rulesJSON).Rules(bg))
	if r.Rules[0].Text != "Ask before a paid run" || r.Proposed[0].Rule != "r2" || r.Proposed[0].Refs[0] != "mem_f5" {
		t.Fatalf("%+v", r)
	}
	a := must[*RuleAnswer](t)(answered(t, `{"rule": "r2", "keep": true, "replaced": ["r1"]}`).AnswerRule(bg, "r2", true))
	if a.Rule != "r2" || !a.Keep || len(a.Replaced) != 1 {
		t.Fatalf("%+v", a)
	}
	if _, err := answered(t, `{}`).AnswerRule(bg, "", true); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("%v", err)
	}
}

func TestFeedbackAndRefresh(t *testing.T) {
	f := must[*Feedback](t)(answered(t, feedbackJSON).Feedback(bg, "srch_7Hq2mN4xKd9", VerdictWrong, nil))
	if f.SearchID != "srch_7Hq2mN4xKd9" || f.Verdict != "wrong" || f.Status != "queued" {
		t.Fatalf("%+v", f)
	}
	if r := must[*Refreshed](t)(answered(t, refreshedJSON).Refresh(bg)); r.Status != "queued" {
		t.Fatalf("%+v", r)
	}
}

func TestAnAnswerOfAnotherShapeNeverFailsTheCall(t *testing.T) {
	s := parseSummary(json.RawMessage(`{"items": "214", "first": 7, "sources": {"x": 1}, "known": null}`))
	if s.Items != 214 || s.First != "7" || len(s.Sources) != 0 || len(s.Known) != 0 {
		t.Fatalf("%+v", s)
	}
	if got := parseSearchResult(json.RawMessage(`[1, 2]`)); len(got.Memories) != 0 || string(got.Raw) != "{}" {
		t.Fatalf("%+v", got)
	}
	blank := ""
	user, _ := dana(t, func(sent) reply { return reply{Status: 200, Text: &blank} })
	empty := must[*Summary](t)(user.Summary(bg))
	if empty.Items != 0 || string(empty.Raw) != "{}" {
		t.Fatalf("an empty answer is {}: %+v", empty)
	}
}
