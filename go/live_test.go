package alexein

import (
	"os"
	"strings"
	"testing"
	"time"
)

// The quickstart, end to end, against a running service. Skipped unless ALEXEIN_API_KEY is set;
// ALEXEIN_API_URL defaults to a local stack (http://localhost:8210). Needs a key that writes.
// Free: the search is fast, and the app user made here is deleted at the end.
func TestLiveQuickstart(t *testing.T) {
	if os.Getenv("ALEXEIN_API_KEY") == "" {
		t.Skip("set ALEXEIN_API_KEY to run")
	}
	if os.Getenv("ALEXEIN_API_URL") == "" {
		t.Setenv("ALEXEIN_API_URL", "http://localhost:8210")
	}
	client, err := New(WithIntegration("live-test"))
	if err != nil {
		t.Fatal(err)
	}
	id := "go-live-" + strings.ReplaceAll(newUUID(), "-", "")[:12]
	user, err := client.User(id)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _, _ = user.Delete(bg) })
	added, err := user.Add(bg, "I moved to Lisbon for the job at Acme.", &AddOptions{
		ID: "move", Role: "user", Author: &Author{Name: "Dana", Self: true}, Wait: true,
	})
	if err != nil || strings.Join(added.IDs(), ",") != "move" {
		t.Fatalf("%v %+v", err, added)
	}
	deadline := time.Now().Add(time.Minute)
	for {
		statuses, err := user.Status(bg, []string{"move"})
		if err != nil {
			t.Fatal(err)
		}
		if statuses.ByID()["move"] != "queued" {
			break
		}
		if time.Now().After(deadline) {
			t.Fatalf("still queued after a minute: %s", statuses.Raw)
		}
		time.Sleep(time.Second)
	}
	found, err := user.Search(bg, "Where did Dana move for the job at Acme?", &SearchOptions{Fast: Bool(true)})
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(found.Context(), "Lisbon") {
		t.Fatalf("not found: %s", found.Raw)
	}
	if _, err := user.Delete(bg); err != nil {
		t.Fatal(err)
	}
}
