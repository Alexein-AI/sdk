package alexein

import (
	"errors"
	"regexp"
	"testing"
)

// The request each method sends: its route, headers and body. Fields left unset are not sent.

func TestHeaders(t *testing.T) {
	user, rec := dana(t, nil, WithIntegration("my-app"))
	if _, err := user.Search(bg, "q", nil); err != nil {
		t.Fatal(err)
	}
	h := rec.last().Header
	if h.Get("Authorization") != "Bearer ak_test" || h.Get("X-Alexein-User") != "dana" ||
		h.Get("Content-Type") != "application/json" || h.Get("User-Agent") != "alexein-go/"+Version+" my-app" {
		t.Fatalf("headers %v", h)
	}
	if !regexp.MustCompile(`^req_[0-9a-f]{32}$`).MatchString(h.Get("X-Request-Id")) {
		t.Fatalf("X-Request-Id %q", h.Get("X-Request-Id"))
	}
	if h.Get("Idempotency-Key") != "" {
		t.Fatal("only an add carries an Idempotency-Key")
	}
}

func TestMeAndUsersNameNoAppUser(t *testing.T) {
	client, rec := newMemory(t, nil)
	if _, err := client.Me(bg); err != nil {
		t.Fatal(err)
	}
	me := rec.last()
	if me.Method != "GET" || me.Path != "/me" || me.Body != nil || me.Header.Get("Content-Type") != "" {
		t.Fatalf("me: %+v", me)
	}
	if _, err := client.Users(bg, &PageOptions{Limit: 10, Cursor: "c"}); err != nil {
		t.Fatal(err)
	}
	users := rec.last()
	if users.Path != "/memory/users" || users.Header.Get("X-Alexein-User") != "" {
		t.Fatalf("users: %+v", users)
	}
	sameJSON(t, users.Body, `{"limit": 10, "cursor": "c"}`)
	for _, s := range rec.all() {
		if s.Header.Get("X-Alexein-User") != "" {
			t.Fatalf("%s sent an app user", s.Path)
		}
	}
}

func TestEachMethodsRouteAndBody(t *testing.T) {
	user, rec := dana(t, nil)
	filters := Filters{"metadata": map[string]any{"priority": map[string]any{"gte": 3}}}
	origin := Origin{Provider: "github", Source: "items", Kind: []string{"issue"}}
	cases := []struct {
		call  func() error
		route string
		body  string
	}{
		{func() error {
			_, err := user.Search(bg, "q", &SearchOptions{Before: "2026-12-01", After: "2026-01-01", Filters: filters, Fast: true, Origin: origin})
			return err
		}, "search", `{"query": "q", "before": "2026-12-01", "after": "2026-01-01", "fast": true,
			"filters": {"metadata": {"priority": {"gte": 3}}}, "provider": "github", "source": "items", "kind": ["issue"]}`},
		{func() error { _, err := user.Search(bg, "q", nil); return err }, "search", `{"query": "q"}`},
		{func() error { _, err := user.Grep(bg, "p", &GrepOptions{Limit: 5, Origin: origin}); return err },
			"grep", `{"pattern": "p", "limit": 5, "provider": "github", "source": "items", "kind": ["issue"]}`},
		{func() error {
			_, err := user.Latest(bg, &LatestOptions{K: 3, Place: "eng", After: "2026-01-01", Before: "2026-12-01"})
			return err
		}, "latest", `{"k": 3, "place": "eng", "after": "2026-01-01", "before": "2026-12-01"}`},
		{func() error { _, err := user.Latest(bg, nil); return err }, "latest", `{}`},
		{func() error { _, err := user.Around(bg, "mem_1", &AroundOptions{Width: 3}); return err }, "around", `{"ref": "mem_1", "width": 3}`},
		{func() error { _, err := user.Around(bg, "mem_1", nil); return err }, "around", `{"ref": "mem_1"}`},
		{func() error { _, err := user.Open(bg, "mem_1"); return err }, "open", `{"ref": "mem_1"}`},
		{func() error { _, err := user.Subject(bg, "Acme", &SubjectOptions{Limit: 10}); return err }, "subject", `{"name": "Acme", "limit": 10}`},
		{func() error { _, err := user.Related(bg, "mem_1"); return err }, "related", `{"ref": "mem_1"}`},
		{func() error {
			_, err := user.HowTheyWork(bg, &HowTheyWorkOptions{Who: "Ada", Surface: "slack"})
			return err
		},
			"how_they_work", `{"who": "Ada", "surface": "slack"}`},
		{func() error { _, err := user.HowTheyWork(bg, nil); return err }, "how_they_work", `{}`},
		{func() error { _, err := user.Lessons(bg, "Draft a reply"); return err }, "lessons", `{"task": "Draft a reply"}`},
		{func() error { _, err := user.Procedures(bg, "a release"); return err }, "procedures", `{"job": "a release"}`},
		{func() error { _, err := user.Procedures(bg, ""); return err }, "procedures", `{}`},
		{func() error { _, err := user.Rules(bg); return err }, "rules", `{}`},
		{func() error { _, err := user.AnswerRule(bg, "r2", true); return err }, "rules/answer", `{"rule": "r2", "keep": true}`},
		{func() error { _, err := user.AnswerRule(bg, "r2", false); return err }, "rules/answer", `{"rule": "r2", "keep": false}`},
		{func() error { _, err := user.AnswerRule(bg, "r2", true, nil); return err }, "rules/answer", `{"rule": "r2", "keep": true}`},
		{func() error {
			_, err := user.AnswerRule(bg, "r2", true, &AnswerRuleOptions{Procedure: &Procedure{When: "w", Steps: []string{"s"}}})
			return err
		},
			"rules/answer", `{"rule": "r2", "keep": true, "procedure": {"when": "w", "steps": ["s"]}}`},
		{func() error { _, err := user.History(bg, "s", &HistoryOptions{Attribute: "a"}); return err }, "history", `{"subject": "s", "attribute": "a"}`},
		{func() error { _, err := user.Summary(bg); return err }, "summary", `{}`},
		{func() error { _, err := user.Profile(bg, &ProfileOptions{MaxTokens: 800}); return err }, "profile", `{"max_tokens": 800}`},
		{func() error { _, err := user.Profile(bg, nil); return err }, "profile", `{}`},
		{func() error { _, err := user.Facts(bg, &PageOptions{Limit: 5, Cursor: "c"}); return err }, "facts", `{"limit": 5, "cursor": "c"}`},
		{func() error {
			_, err := user.OpenItems(bg, &OpenItemsOptions{Kind: []string{"issue"}, Provider: "github", Place: "p", Mine: Bool(false), WithinDays: 7, Limit: 5})
			return err
		}, "open_items", `{"kind": ["issue"], "provider": "github", "place": "p", "mine": false, "within_days": 7, "limit": 5}`},
		{func() error { _, err := user.OpenItems(bg, &OpenItemsOptions{Mine: Bool(true)}); return err }, "open_items", `{"mine": true}`},
		{func() error { _, err := user.Sources(bg); return err }, "sources", `{}`},
		{func() error {
			_, err := user.Items(bg, &ItemsOptions{Limit: 5, Cursor: "c", Filters: filters})
			return err
		},
			"items", `{"limit": 5, "cursor": "c", "filters": {"metadata": {"priority": {"gte": 3}}}}`},
		{func() error { _, err := user.Item(bg, "i"); return err }, "item", `{"id": "i"}`},
		{func() error { _, err := user.Status(bg, []string{"i", "j"}); return err }, "status", `{"items": ["i", "j"]}`},
		{func() error {
			_, err := user.Forget(bg, ForgetOptions{Items: []string{"i"}, Sessions: []string{"s"}, Refs: []string{"mem_1"}})
			return err
		}, "forget", `{"items": ["i"], "sessions": ["s"], "refs": ["mem_1"]}`},
		{func() error {
			_, err := user.Forget(bg, ForgetOptions{Sessions: []string{"s"}, Items: []string{}})
			return err
		}, "forget", `{"sessions": ["s"]}`},
		{func() error { _, err := user.Correct(bg, "mem_1", "x"); return err }, "correct", `{"ref": "mem_1", "replacement": "x"}`},
		{func() error { _, err := user.Correct(bg, "mem_1", ""); return err }, "correct", `{"ref": "mem_1"}`},
		{func() error {
			_, err := user.Feedback(bg, "srch_1", VerdictWrong, &FeedbackOptions{Note: "She moved to Porto."})
			return err
		}, "feedback", `{"search_id": "srch_1", "verdict": "wrong", "note": "She moved to Porto."}`},
		{func() error { _, err := user.Feedback(bg, "srch_1", VerdictOK, nil); return err }, "feedback", `{"search_id": "srch_1", "verdict": "ok"}`},
		{func() error { _, err := user.Refresh(bg); return err }, "refresh", `{}`},
		{func() error { _, err := user.Versions(bg, "i"); return err }, "versions", `{"id": "i"}`},
		{func() error { _, err := user.Export(bg, &PageOptions{Limit: 5, Cursor: "c"}); return err }, "export", `{"limit": 5, "cursor": "c"}`},
		{func() error { _, err := user.Delete(bg); return err }, "users/delete", `{}`},
	}
	for _, c := range cases {
		if err := c.call(); err != nil {
			t.Fatalf("%s: %v", c.route, err)
		}
		got := rec.last()
		if got.Method != "POST" || got.route() != c.route || got.Header.Get("X-Alexein-User") != "dana" {
			t.Fatalf("%s: sent %s %s for %q", c.route, got.Method, got.Path, got.Header.Get("X-Alexein-User"))
		}
		sameJSON(t, got.Body, c.body)
	}
}

func TestMistakesAreCaughtBeforeSending(t *testing.T) {
	user, rec := dana(t, nil)
	if _, err := user.Forget(bg, ForgetOptions{Items: []string{}}); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("forget naming nothing: %v", err)
	}
	if _, err := user.Feedback(bg, "", VerdictWrong, nil); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("feedback with no search id: %v", err)
	}
	failed := unavailableSearch("q")
	if _, err := user.Feedback(bg, failed.SearchID, VerdictMissing, nil); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("feedback on a failed search: %v", err)
	}
	if len(rec.all()) != 0 {
		t.Fatalf("sent %v", rec.routes())
	}
}
