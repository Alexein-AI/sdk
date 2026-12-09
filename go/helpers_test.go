package alexein

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// A client whose every request is answered by a function on a local server, and the requests it
// was sent. Retries record their pauses instead of sleeping them.

type sent struct {
	Method string
	Path   string // without /v2: /memory/search, /me
	Header http.Header
	Body   map[string]any // nil for a GET
}

// route is the request's route: search, users/delete, me.
func (s sent) route() string {
	return strings.TrimPrefix(strings.TrimPrefix(s.Path, "/memory/"), "/")
}

// reply is what the server answers: a status, headers, and a body - JSON of Body, or Text as
// it is. Hangup closes the connection with no answer.
type reply struct {
	Status int
	Header map[string]string
	Body   any
	Text   *string
	Hangup bool
}

func ok(body any) reply { return reply{Status: 200, Body: body} }

func refuse(status int, body any) reply { return reply{Status: status, Body: body} }

// fixture is a JSON document as a value to answer with.
func fixture(doc string) json.RawMessage { return json.RawMessage(doc) }

type recorder struct {
	mu       sync.Mutex
	requests []sent
	waited   []time.Duration
	answer   func(sent) reply
}

func (r *recorder) all() []sent {
	r.mu.Lock()
	defer r.mu.Unlock()
	return append([]sent(nil), r.requests...)
}

func (r *recorder) last() sent {
	all := r.all()
	return all[len(all)-1]
}

func (r *recorder) routes() []string {
	out := []string{}
	for _, s := range r.all() {
		out = append(out, s.route())
	}
	return out
}

func (r *recorder) ServeHTTP(w http.ResponseWriter, req *http.Request) {
	raw, _ := io.ReadAll(req.Body)
	s := sent{Method: req.Method, Path: strings.TrimPrefix(req.URL.Path, "/v2"), Header: req.Header.Clone()}
	if len(raw) > 0 {
		dec := json.NewDecoder(bytes.NewReader(raw))
		dec.UseNumber()
		_ = dec.Decode(&s.Body)
	}
	r.mu.Lock()
	r.requests = append(r.requests, s)
	r.mu.Unlock()
	got := r.answer(s)
	if got.Hangup {
		conn, _, err := w.(http.Hijacker).Hijack()
		if err == nil {
			conn.Close()
		}
		return
	}
	for name, value := range got.Header {
		w.Header().Set(name, value)
	}
	status := got.Status
	if status == 0 {
		status = 200
	}
	w.WriteHeader(status)
	switch {
	case got.Text != nil:
		_, _ = io.WriteString(w, *got.Text)
	case got.Body != nil:
		_ = json.NewEncoder(w).Encode(got.Body)
	default:
		_, _ = io.WriteString(w, "{}")
	}
}

// newMemory is a client of a local server that answers each request with answer, and what the
// server was sent. Without an answer, every request is answered {}.
func newMemory(t *testing.T, answer func(sent) reply, opts ...Option) (*Client, *recorder) {
	t.Helper()
	if answer == nil {
		answer = func(sent) reply { return ok(map[string]any{}) }
	}
	rec := &recorder{answer: answer}
	server := httptest.NewServer(rec)
	t.Cleanup(server.Close)
	all := append([]Option{WithAPIKey("ak_test"), WithBaseURL(server.URL)}, opts...)
	client, err := New(all...)
	if err != nil {
		t.Fatal(err)
	}
	client.sleep = func(_ context.Context, d time.Duration) error {
		rec.mu.Lock()
		rec.waited = append(rec.waited, d)
		rec.mu.Unlock()
		return nil
	}
	return client, rec
}

// dana is the app user "dana" of a client like newMemory's.
func dana(t *testing.T, answer func(sent) reply, opts ...Option) (*User, *recorder) {
	t.Helper()
	client, rec := newMemory(t, answer, opts...)
	user, err := client.User("dana")
	if err != nil {
		t.Fatal(err)
	}
	return user, rec
}

// answers answers each request with the next of replies, the last one again once they run out.
func answers(replies ...reply) func(sent) reply {
	var mu sync.Mutex
	return func(sent) reply {
		mu.Lock()
		defer mu.Unlock()
		next := replies[0]
		if len(replies) > 1 {
			replies = replies[1:]
		}
		return next
	}
}

// logged is a logger that writes to a buffer, and the buffer.
func logged() (*slog.Logger, *bytes.Buffer) {
	var buf bytes.Buffer
	return slog.New(slog.NewTextHandler(&buf, nil)), &buf
}

// asJSON is v as compact JSON, to compare request bodies and results with what was expected.
func asJSON(t *testing.T, v any) string {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	var out bytes.Buffer
	if err := json.Compact(&out, b); err != nil {
		t.Fatal(err)
	}
	return out.String()
}

// sameJSON fails unless got and want are the same JSON, whatever their key order.
func sameJSON(t *testing.T, got any, want string) {
	t.Helper()
	var g, w any
	if err := json.Unmarshal([]byte(asJSON(t, got)), &g); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal([]byte(want), &w); err != nil {
		t.Fatalf("bad want %s: %v", want, err)
	}
	if asJSON(t, g) != asJSON(t, w) {
		t.Fatalf("got  %s\nwant %s", asJSON(t, g), asJSON(t, w))
	}
}

var bg = context.Background()
