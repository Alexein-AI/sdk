package alexein

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"
)

// Which failures are tried again, how long each wait is, and the timeout of each attempt.

func TestRetryAfterIsWaitedOnA429(t *testing.T) {
	user, rec := dana(t, answers(
		reply{Status: 429, Header: map[string]string{"Retry-After": "2"}, Body: map[string]any{"detail": "slow"}},
		ok(fixture(searchJSON))))
	found, err := user.Search(bg, "x", nil)
	if err != nil || len(found.Memories) != 3 {
		t.Fatalf("%v %+v", err, found)
	}
	if len(rec.all()) != 2 || len(rec.waited) != 1 || rec.waited[0] != 2*time.Second {
		t.Fatalf("%d requests, waited %v", len(rec.all()), rec.waited)
	}
}

func TestAFractionalRetryAfterAndOneOfExactly60(t *testing.T) {
	client, rec := newMemory(t, answers(
		reply{Status: 503, Header: map[string]string{"Retry-After": "0.5"}},
		reply{Status: 503, Header: map[string]string{"Retry-After": "60"}},
		ok(nil)))
	if _, err := client.Me(bg); err != nil {
		t.Fatal(err)
	}
	if fmt.Sprint(rec.waited) != "[500ms 1m0s]" {
		t.Fatalf("waited %v", rec.waited)
	}
}

func TestA503IsTriedThreeTimesWithBackoff(t *testing.T) {
	user, rec := dana(t, func(sent) reply { return refuse(503, map[string]any{"detail": "rebuilding"}) })
	_, err := user.Grep(bg, "x", nil)
	var down *ServiceUnavailableError
	if !errors.As(err, &down) || len(rec.all()) != 3 {
		t.Fatalf("%v after %d", err, len(rec.all()))
	}
	if w := rec.waited; len(w) != 2 || w[0] < 375*time.Millisecond || w[0] > 625*time.Millisecond ||
		w[1] < 750*time.Millisecond || w[1] > 1250*time.Millisecond {
		t.Fatalf("waited %v", w)
	}
}

func TestARetryAfterPast60IsNotWaited(t *testing.T) {
	user, rec := dana(t, func(sent) reply {
		return reply{Status: 429, Header: map[string]string{"Retry-After": "61"}, Body: map[string]any{"detail": "later"}}
	})
	_, err := user.Grep(bg, "x", nil)
	var limited *RateLimitError
	if !errors.As(err, &limited) || len(rec.all()) != 1 || len(rec.waited) != 0 {
		t.Fatalf("%v after %d", err, len(rec.all()))
	}
}

func TestAnUnreadableRetryAfterMeansBackoff(t *testing.T) {
	user, rec := dana(t, answers(reply{Status: 429, Header: map[string]string{"Retry-After": "soon"}}, ok(nil)))
	if _, err := user.Grep(bg, "x", nil); err != nil {
		t.Fatal(err)
	}
	if len(rec.waited) != 1 || rec.waited[0] < 375*time.Millisecond || rec.waited[0] > 625*time.Millisecond {
		t.Fatalf("waited %v", rec.waited)
	}
}

func TestNothingElseIsRetried(t *testing.T) {
	for _, status := range []int{400, 401, 402, 403, 404, 422, 500, 502, 504} {
		user, rec := dana(t, func(sent) reply { return refuse(status, map[string]any{"detail": "no"}) })
		if _, err := user.Grep(bg, "x", nil); err == nil || len(rec.all()) != 1 {
			t.Errorf("%d: %v after %d", status, err, len(rec.all()))
		}
	}
}

func TestMaxRetries(t *testing.T) {
	busy := func(sent) reply { return refuse(503, map[string]any{"detail": "busy"}) }
	client, rec := newMemory(t, busy, WithMaxRetries(0))
	if _, err := client.Me(bg); err == nil || len(rec.all()) != 1 {
		t.Fatalf("none: %d", len(rec.all()))
	}
	client, rec = newMemory(t, busy, WithMaxRetries(5))
	if _, err := client.Me(bg); err == nil || len(rec.all()) != 6 {
		t.Fatalf("five: %d", len(rec.all()))
	}
}

func TestAnUnreachedServiceIsRetriedThenAConnectionError(t *testing.T) {
	user, rec := dana(t, func(sent) reply { return reply{Hangup: true} })
	_, err := user.Grep(bg, "x", nil)
	var conn *APIConnectionError
	if !errors.As(err, &conn) || len(rec.all()) != 3 {
		t.Fatalf("%v after %d", err, len(rec.all()))
	}
	client, rec := newMemory(t, answers(reply{Hangup: true}, ok(map[string]any{"kind": "key", "writes": true})))
	me, err := client.Me(bg)
	if err != nil || !me.Writes || len(rec.all()) != 2 {
		t.Fatalf("recovery: %v after %d", err, len(rec.all()))
	}
}

// hanging is a server that answers nothing until the request gives up, and how many it was sent.
func hanging(t *testing.T) (*httptest.Server, *atomic.Int32) {
	count := &atomic.Int32{}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		count.Add(1)
		// Read to the end first: only then does the server notice the client hang up.
		_, _ = io.Copy(io.Discard, r.Body)
		<-r.Context().Done()
	}))
	t.Cleanup(server.Close)
	return server, count
}

func TestTheTimeoutIsPerAttempt(t *testing.T) {
	server, count := hanging(t)
	client, _ := New(WithAPIKey("ak"), WithBaseURL(server.URL), WithTimeout(20*time.Millisecond), WithMaxRetries(1))
	client.sleep = func(context.Context, time.Duration) error { return nil }
	user, _ := client.User("dana")
	_, err := user.Grep(bg, "x", nil)
	var timeout *APITimeoutError
	if !errors.As(err, &timeout) || !timeout.Outage() || count.Load() != 2 {
		t.Fatalf("%T %v after %d", err, err, count.Load())
	}
}

func TestTheCallersContextEndsTheCall(t *testing.T) {
	server, count := hanging(t)
	client, _ := New(WithAPIKey("ak"), WithBaseURL(server.URL))
	user, _ := client.User("dana")
	ctx, cancel := context.WithTimeout(bg, 30*time.Millisecond)
	defer cancel()
	_, err := user.Grep(ctx, "x", nil)
	var timeout *APITimeoutError
	if !errors.As(err, &timeout) || !errors.Is(err, context.DeadlineExceeded) || count.Load() != 1 {
		t.Fatalf("%T %v after %d", err, err, count.Load())
	}
	cancelled, stop := context.WithCancel(bg)
	stop()
	_, err = user.Grep(cancelled, "x", nil)
	var conn *APIConnectionError
	if !errors.As(err, &conn) || errors.As(err, &timeout) || !errors.Is(err, context.Canceled) {
		t.Fatalf("%T %v", err, err)
	}
}

func TestAWaitEndsWithTheCallersContext(t *testing.T) {
	user, rec := dana(t, func(sent) reply {
		return reply{Status: 503, Header: map[string]string{"Retry-After": "30"}}
	})
	user.client.sleep = sleep
	ctx, cancel := context.WithTimeout(bg, 30*time.Millisecond)
	defer cancel()
	start := time.Now()
	_, err := user.Grep(ctx, "x", nil)
	var down *ServiceUnavailableError
	if !errors.As(err, &down) || time.Since(start) > 5*time.Second || len(rec.all()) != 1 {
		t.Fatalf("%v after %v", err, time.Since(start))
	}
}
