package alexein

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"testing"
)

// add: what it takes, the items it sends, batches of 500, and idempotency keys.

func TestAddOneText(t *testing.T) {
	user, rec := dana(t, func(sent) reply { return ok(fixture(addedJSON)) })
	got, err := user.Add(bg, "I moved to Lisbon.", nil)
	if err != nil {
		t.Fatal(err)
	}
	sameJSON(t, rec.last().Body, `{"items": [{"text": "I moved to Lisbon."}]}`)
	if strings.Join(got.IDs(), ",") != "msg-001,pref-diet" || got.Waiting != 1 || got.Failed {
		t.Fatalf("%+v", got)
	}
	if got.Items[0].Redacted != nil || got.Items[1].Redacted["PHONE"] != 1 || got.Items[0].Status != "queued" {
		t.Fatalf("%+v", got.Items)
	}
	sameJSON(t, got.Raw, addedJSON)
}

func TestAddOptionsFillEachItemThatDoesNotSetItsOwn(t *testing.T) {
	user, rec := dana(t, nil)
	_, err := user.AddItems(bg, []Item{
		{Text: "a"},
		{Text: "b", Role: "assistant", Session: "own", Author: &Author{Name: "Bot"}, About: []string{"topic:x"},
			Metadata: map[string]any{"k": 2}, Kind: "note", Title: "B", At: "2026-10-02", Expires: "2027-02-01"},
		{Text: "c", LiftExpiry: true},
	}, &AddOptions{
		Kind: "message", Session: "s", Role: "user", Title: "T", About: []string{"project:atlas"},
		Author:  &Author{ID: "u1", Name: "Dana", Email: "d@x", Handle: "@d", Self: true},
		Expires: "2027-01-01", At: "2026-10-01", Metadata: map[string]any{"k": 1}, Wait: true, Redact: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	defaults := `"kind": "message", "session": "s", "role": "user", "title": "T", "about": ["project:atlas"],
		"author": {"id": "u1", "name": "Dana", "email": "d@x", "handle": "@d", "self": true},
		"at": "2026-10-01", "metadata": {"k": 1}`
	sameJSON(t, rec.last().Body, `{"wait": true, "redact": true, "items": [
		{"text": "a", `+defaults+`, "expires": "2027-01-01"},
		{"text": "b", "kind": "note", "session": "own", "role": "assistant", "title": "B", "about": ["topic:x"],
		 "author": {"name": "Bot"}, "at": "2026-10-02", "expires": "2027-02-01", "metadata": {"k": 2}},
		{"text": "c", `+defaults+`, "expires": null}]}`)
}

func TestAddIDNamesOneItem(t *testing.T) {
	user, rec := dana(t, nil)
	if _, err := user.Add(bg, "Vegetarian.", &AddOptions{ID: "diet", Kind: "note"}); err != nil {
		t.Fatal(err)
	}
	sameJSON(t, rec.last().Body, `{"items": [{"text": "Vegetarian.", "id": "diet", "kind": "note"}]}`)
	_, err := user.AddItems(bg, []Item{{Text: "a"}, {Text: "b"}}, &AddOptions{ID: "x"})
	if !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("one id for several items: %v", err)
	}
	if _, err := user.AddItems(bg, []Item{{Text: "a"}, {Role: "user"}}, nil); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("an item with no text: %v", err)
	}
	if _, err := user.Add(bg, "", nil); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("no text: %v", err)
	}
	if len(rec.all()) != 1 {
		t.Fatalf("a mistake sent a request: %v", rec.routes())
	}
}

func TestAddNothingSendsNothing(t *testing.T) {
	user, rec := dana(t, nil)
	got, err := user.AddItems(bg, nil, &AddOptions{Wait: true})
	if err != nil || len(got.Items) != 0 || got.Waiting != 0 || got.Failed || len(rec.all()) != 0 {
		t.Fatalf("%+v %v %d", got, err, len(rec.all()))
	}
}

func TestAddBatchesOf500WithOneKeyPerCall(t *testing.T) {
	answer := func(s sent) reply {
		items := s.Body["items"].([]any)
		out := []map[string]any{}
		for _, item := range items {
			out = append(out, map[string]any{"id": item.(map[string]any)["id"], "status": "queued"})
		}
		return ok(map[string]any{"items": out, "waiting": len(out)})
	}
	user, rec := dana(t, answer)
	items := make([]Item, 1201)
	for i := range items {
		items[i] = Item{Text: fmt.Sprint("item ", i), ID: fmt.Sprint("i", i)}
	}
	got, err := user.AddItems(bg, items, &AddOptions{Wait: true})
	if err != nil {
		t.Fatal(err)
	}
	all := rec.all()
	if len(all) != 3 {
		t.Fatalf("%d requests", len(all))
	}
	key := regexp.MustCompile(`^([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})-(\d)$`)
	call := ""
	for i, s := range all {
		m := key.FindStringSubmatch(s.Header.Get("Idempotency-Key"))
		if m == nil || m[2] != fmt.Sprint(i) || (call != "" && m[1] != call) {
			t.Fatalf("batch %d key %q", i, s.Header.Get("Idempotency-Key"))
		}
		call = m[1]
		if s.Body["wait"] != true {
			t.Fatal("every batch carries wait")
		}
	}
	if n := []int{len(all[0].Body["items"].([]any)), len(all[1].Body["items"].([]any)), len(all[2].Body["items"].([]any))}; n[0] != 500 || n[1] != 500 || n[2] != 201 {
		t.Fatalf("batch sizes %v", n)
	}
	if len(got.Items) != 1201 || got.Waiting != 1201 || got.IDs()[1200] != "i1200" {
		t.Fatalf("merged: %d items, %d waiting", len(got.Items), got.Waiting)
	}
	if !strings.HasPrefix(string(got.Raw), `{"items":[{"id":"i0","status":"queued"}`) {
		t.Fatalf("merged raw %.80s", got.Raw)
	}
	again, _ := user.Add(bg, "x", nil)
	if strings.HasPrefix(rec.last().Header.Get("Idempotency-Key"), call) || again == nil {
		t.Fatal("each call has a key of its own")
	}
}

func TestARetriedAddSendsTheSameKey(t *testing.T) {
	user, rec := dana(t, answers(refuse(503, nil), ok(fixture(addedJSON))))
	if _, err := user.Add(bg, "x", nil); err != nil {
		t.Fatal(err)
	}
	all := rec.all()
	if len(all) != 2 || all[0].Header.Get("Idempotency-Key") != all[1].Header.Get("Idempotency-Key") ||
		all[0].Header.Get("Idempotency-Key") == "" {
		t.Fatalf("keys %q %q", all[0].Header.Get("Idempotency-Key"), all[1].Header.Get("Idempotency-Key"))
	}
	if all[0].Header.Get("X-Request-Id") != all[1].Header.Get("X-Request-Id") {
		t.Fatal("each attempt of one call sends the same request id")
	}
}
