package alexein

import (
	"context"
	"errors"
	"strings"
	"testing"
)

// Failing open: an outage does not fail Search or Add, and nothing else.

func TestFailingOpenRidesOutAnOutageOfSearchAndAdd(t *testing.T) {
	for _, outage := range []reply{refuse(503, map[string]any{"detail": "down"}), refuse(500, nil),
		refuse(429, nil), {Hangup: true}} {
		logger, logs := logged()
		user, _ := dana(t, func(sent) reply { return outage }, WithFailOpen(true), WithLogger(logger))
		found, err := user.Search(bg, "q", nil)
		if err != nil || !found.Failed || found.Query != "q" || len(found.Memories) != 0 || found.Context() != "" {
			t.Fatalf("search: %v %+v", err, found)
		}
		added, err := user.Add(bg, "x", nil)
		if err != nil || !added.Failed || len(added.Items) != 0 || added.Waiting != 0 {
			t.Fatalf("add: %v %+v", err, added)
		}
		said := logs.String()
		if strings.Count(said, "level=WARN") != 2 || !strings.Contains(said, "so search for dana was skipped") ||
			!strings.Contains(said, "so add for dana was skipped") {
			t.Fatalf("logged %s", said)
		}
	}
}

func TestFailingOpenReturnsTheCallersOwnCancel(t *testing.T) {
	user, _ := dana(t, func(sent) reply { return refuse(503, nil) }, WithFailOpen(true))
	ctx, cancel := context.WithCancel(bg)
	cancel()
	if _, err := user.Search(ctx, "q", nil); !errors.Is(err, context.Canceled) {
		t.Fatalf("search: %v", err)
	}
	if _, err := user.Add(ctx, "x", nil); !errors.Is(err, context.Canceled) {
		t.Fatalf("add: %v", err)
	}
}

func TestFailingOpenStillReturnsAMistake(t *testing.T) {
	for _, status := range []int{400, 401, 402, 403, 422} {
		user, _ := dana(t, func(sent) reply { return refuse(status, map[string]any{"detail": "no"}) }, WithFailOpen(true))
		if _, err := user.Search(bg, "q", nil); err == nil {
			t.Errorf("search %d", status)
		}
		if _, err := user.Add(bg, "x", nil); err == nil {
			t.Errorf("add %d", status)
		}
	}
}

func TestFailingOpenIsOnlySearchAndAdd(t *testing.T) {
	user, _ := dana(t, func(sent) reply { return refuse(503, nil) }, WithFailOpen(true), WithMaxRetries(0))
	_, err := user.Grep(bg, "x", nil)
	var down *ServiceUnavailableError
	if !errors.As(err, &down) {
		t.Fatalf("%v", err)
	}
	if _, err := user.Summary(bg); err == nil {
		t.Fatal("summary rode out an outage")
	}
}

func TestWithoutFailingOpenAnOutageIsReturned(t *testing.T) {
	user, _ := dana(t, func(sent) reply { return refuse(503, nil) }, WithMaxRetries(0))
	if _, err := user.Search(bg, "q", nil); err == nil {
		t.Fatal("search")
	}
	if _, err := user.Add(bg, "x", nil); err == nil {
		t.Fatal("add")
	}
}

func TestAnAddFailingPartWayKeepsWhatWasSaved(t *testing.T) {
	user, rec := dana(t, func(s sent) reply {
		if len(rec2(s)) > 0 {
			return refuse(503, nil)
		}
		return ok(map[string]any{"items": []map[string]any{{"id": "a", "status": "queued"}}, "waiting": 1})
	}, WithFailOpen(true), WithMaxRetries(0))
	items := make([]Item, 501)
	for i := range items {
		items[i] = Item{Text: "x"}
	}
	got, err := user.AddItems(bg, items, nil)
	if err != nil || !got.Failed || len(got.Items) != 1 || got.Waiting != 1 || len(rec.all()) != 2 {
		t.Fatalf("%v %+v after %d", err, got, len(rec.all()))
	}
}

// rec2 is the Idempotency-Key's batch index, when it is not the first.
func rec2(s sent) string {
	key := s.Header.Get("Idempotency-Key")
	if strings.HasSuffix(key, "-0") {
		return ""
	}
	return key
}
