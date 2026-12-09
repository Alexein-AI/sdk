package alexein

import (
	"errors"
	"fmt"
	"strings"
	"testing"
)

// The Iter methods: every entry, page after page, following Next until it is "".

func pages(key string, n int) func(sent) reply {
	return func(s sent) reply {
		cursor, _ := s.Body["cursor"].(string)
		at := 0
		if cursor != "" {
			fmt.Sscanf(cursor, "c%d", &at)
		}
		next := any(nil)
		if at+1 < n {
			next = fmt.Sprintf("c%d", at+1)
		}
		entry := map[string]any{"id": fmt.Sprint(at), "ref": fmt.Sprint(at), "user": fmt.Sprint(at), "type": "item"}
		return ok(map[string]any{key: []any{entry}, "next": next})
	}
}

func TestIterFactsFollowsNext(t *testing.T) {
	user, rec := dana(t, pages("facts", 3))
	it := user.IterFacts(bg, 7)
	got := []string{}
	for it.Next() {
		got = append(got, it.Value().Ref)
	}
	if it.Err() != nil || strings.Join(got, ",") != "0,1,2" {
		t.Fatalf("%v %v", it.Err(), got)
	}
	cursors := []any{}
	for _, s := range rec.all() {
		cursors = append(cursors, s.Body["cursor"])
		if fmt.Sprint(s.Body["limit"]) != "7" {
			t.Fatalf("limit %v", s.Body["limit"])
		}
	}
	if fmt.Sprint(cursors) != "[<nil> c1 c2]" {
		t.Fatalf("cursors %v", cursors)
	}
	if it.Next() {
		t.Fatal("an iterator done stays done")
	}
}

func TestIterUsersItemsAndExport(t *testing.T) {
	client, rec := newMemory(t, pages("users", 2))
	it := client.IterUsers(bg, 0)
	n := 0
	for it.Next() {
		n++
	}
	if n != 2 || rec.last().Header.Get("X-Alexein-User") != "" {
		t.Fatalf("%d users", n)
	}
	user, rec := dana(t, pages("items", 2))
	items := user.IterItems(bg, 0, Filters{"author": "dana"})
	ids := []string{}
	for items.Next() {
		ids = append(ids, items.Value().ID)
	}
	if strings.Join(ids, ",") != "0,1" || rec.last().Body["filters"] == nil {
		t.Fatalf("%v %v", ids, rec.last().Body)
	}
	user, _ = dana(t, pages("entries", 2))
	records := user.IterExport(bg, 0)
	types := []string{}
	for records.Next() {
		types = append(types, records.Value().Type)
	}
	if strings.Join(types, ",") != "item,item" {
		t.Fatalf("%v", types)
	}
}

func TestAnEmptyPageWithANextIsFollowed(t *testing.T) {
	user, _ := dana(t, answers(ok(map[string]any{"facts": []any{}, "next": "c1"}),
		ok(map[string]any{"facts": []any{map[string]any{"ref": "f"}}, "next": nil})))
	it := user.IterFacts(bg, 0)
	if !it.Next() || it.Value().Ref != "f" || it.Next() {
		t.Fatal("the page after an empty one")
	}
}

func TestAPageThatFailsEndsTheIteration(t *testing.T) {
	user, _ := dana(t, answers(ok(map[string]any{"facts": []any{map[string]any{"ref": "f"}}, "next": "c1"}),
		refuse(404, map[string]any{"detail": "gone"})))
	it := user.IterFacts(bg, 0)
	n := 0
	for it.Next() {
		n++
	}
	var nf *NotFoundError
	if n != 1 || !errors.As(it.Err(), &nf) {
		t.Fatalf("%d %v", n, it.Err())
	}
}
