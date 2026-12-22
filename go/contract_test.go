package alexein

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

// Every method against the API's own contract, contract/openapi.json at the repository's root -
// the document the Python and TypeScript clients are held to as well. Refresh it with
// scripts/refresh-openapi.sh; a route or field the API renames or drops then fails here, before a
// release.

type schema struct {
	Ref        string             `json:"$ref"`
	Type       any                `json:"type"`
	AnyOf      []schema           `json:"anyOf"`
	Properties map[string]*schema `json:"properties"`
	Required   []string           `json:"required"`
}

type parameter struct {
	Name     string `json:"name"`
	In       string `json:"in"`
	Required bool   `json:"required"`
}

type operation struct {
	Parameters  []parameter `json:"parameters"`
	RequestBody *struct {
		Content map[string]struct {
			Schema schema `json:"schema"`
		} `json:"content"`
	} `json:"requestBody"`
}

type document struct {
	Info struct {
		Version string `json:"version"`
	} `json:"info"`
	Servers []struct {
		URL string `json:"url"`
	} `json:"servers"`
	Paths      map[string]map[string]operation `json:"paths"`
	Components struct {
		Schemas map[string]*schema `json:"schemas"`
	} `json:"components"`
}

// notOffered is documented, and left out of the client on purpose, as the Python and TypeScript
// clients leave it out. events/lookup is the console's: it takes the ingestion service's own
// event ids, which a customer never holds. search and profile as a GET put their arguments in the
// address, for a quick look with curl; the client sends the POST, which takes every field and
// keeps a question out of the URL.
var notOffered = map[string]bool{
	"post /memory/events/lookup": true,
	"get /memory/search":         true,
	"get /memory/profile":        true,
}

func contract(t *testing.T) *document {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "contract", "openapi.json"))
	if err != nil {
		t.Fatal(err)
	}
	var doc document
	if err := json.Unmarshal(raw, &doc); err != nil {
		t.Fatal(err)
	}
	return &doc
}

func (d *document) resolve(s *schema) *schema {
	for s.Ref != "" {
		s = d.Components.Schemas[s.Ref[strings.LastIndex(s.Ref, "/")+1:]]
	}
	return s
}

// takes says whether s takes value, as far as JSON types go.
func (d *document) takes(s *schema, value any) bool {
	s = d.resolve(s)
	if len(s.AnyOf) > 0 {
		for i := range s.AnyOf {
			if d.takes(&s.AnyOf[i], value) {
				return true
			}
		}
		return false
	}
	if s.Type == nil {
		return true
	}
	var kind string
	switch v := value.(type) {
	case nil:
		kind = "null"
	case bool:
		kind = "boolean"
	case string:
		kind = "string"
	case json.Number:
		kind = "number"
		if !strings.ContainsAny(v.String(), ".eE") {
			kind = "integer"
		}
	case []any:
		kind = "array"
	case map[string]any:
		kind = "object"
	}
	types := []any{s.Type}
	if listed, ok := s.Type.([]any); ok {
		types = listed
	}
	for _, t := range types {
		if t == kind || (t == "number" && kind == "integer") {
			return true
		}
	}
	return false
}

// everyRequest sends every method, with every option it has, to a service that answers {}.
func everyRequest(t *testing.T) []sent {
	client, rec := newMemory(t, nil)
	user, _ := client.User("dana")
	filters := Filters{"metadata": map[string]any{"priority": map[string]any{"gte": 3}}}
	origin := Origin{Provider: "github", Source: "items", Kind: []string{"issue"}}
	page := &PageOptions{Limit: 5, Cursor: "c"}
	calls := []func() error{
		func() error { _, err := client.Me(bg); return err },
		func() error { _, err := client.Users(bg, &PageOptions{Limit: 10, Cursor: "c"}); return err },
		func() error {
			_, err := user.AddItems(bg, []Item{{Text: "t", ID: "i", At: "2026-10-01", About: []string{"project:atlas"}, LiftExpiry: true, Procedure: &Procedure{When: "When releasing", Steps: []string{"Run the tests"}}}},
				&AddOptions{Wait: true, Redact: true, Kind: "note", Session: "s", Role: "user", Title: "T",
					Author:   &Author{ID: "u1", Name: "Dana", Email: "d@x", Handle: "@d", Self: true},
					Metadata: map[string]any{"k": 1}})
			return err
		},
		func() error {
			_, err := user.Search(bg, "q", &SearchOptions{Before: "2026-12-01", After: "2026-01-01", Filters: filters, Fast: true, Origin: origin})
			return err
		},
		func() error { _, err := user.Grep(bg, "p", &GrepOptions{Limit: 5, Origin: origin}); return err },
		func() error {
			_, err := user.Latest(bg, &LatestOptions{K: 3, Place: "eng", After: "2026-01-01", Before: "2026-12-01", Filters: filters, Origin: origin})
			return err
		},
		func() error { _, err := user.Around(bg, "mem_1", &AroundOptions{Width: 3}); return err },
		func() error { _, err := user.Open(bg, "mem_1"); return err },
		func() error { _, err := user.Subject(bg, "Acme", &SubjectOptions{Limit: 10}); return err },
		func() error { _, err := user.Related(bg, "mem_1"); return err },
		func() error {
			_, err := user.HowTheyWork(bg, &HowTheyWorkOptions{Who: "Ada", Surface: "slack"})
			return err
		},
		func() error { _, err := user.Lessons(bg, "Draft a reply"); return err },
		func() error { _, err := user.Procedures(bg, "a release"); return err },
		func() error { _, err := user.Rules(bg); return err },
		func() error {
			_, err := user.AnswerRule(bg, "r1", true, &AnswerRuleOptions{Procedure: &Procedure{When: "When releasing", Steps: []string{"Run the tests"}}})
			return err
		},
		func() error { _, err := user.History(bg, "s", &HistoryOptions{Attribute: "a"}); return err },
		func() error { _, err := user.Summary(bg); return err },
		func() error { _, err := user.Profile(bg, &ProfileOptions{MaxTokens: 800}); return err },
		func() error { _, err := user.Facts(bg, page); return err },
		func() error {
			_, err := user.OpenItems(bg, &OpenItemsOptions{Kind: []string{"issue"}, Provider: "github", Place: "p", Mine: Bool(false), WithinDays: 7, Limit: 5})
			return err
		},
		func() error { _, err := user.Sources(bg); return err },
		func() error {
			_, err := user.Items(bg, &ItemsOptions{Limit: 5, Cursor: "c", Filters: filters})
			return err
		},
		func() error { _, err := user.Item(bg, "i"); return err },
		func() error { _, err := user.Status(bg, []string{"i"}); return err },
		func() error {
			_, err := user.Forget(bg, ForgetOptions{Items: []string{"i"}, Sessions: []string{"s"}, Refs: []string{"mem_1"}})
			return err
		},
		func() error { _, err := user.Correct(bg, "mem_1", "x"); return err },
		func() error {
			_, err := user.Feedback(bg, "srch_1", VerdictWrong, &FeedbackOptions{Note: "She moved to Porto."})
			return err
		},
		func() error { _, err := user.Refresh(bg); return err },
		func() error { _, err := user.Versions(bg, "i"); return err },
		func() error { _, err := user.Export(bg, page); return err },
		func() error { _, err := user.Delete(bg); return err },
	}
	for _, call := range calls {
		if err := call(); err != nil {
			t.Fatal(err)
		}
	}
	return rec.all()
}

func (d *document) operation(t *testing.T, s sent) operation {
	t.Helper()
	op, ok := d.Paths[s.Path][strings.ToLower(s.Method)]
	if !ok {
		t.Fatalf("%s %s is not in the contract", s.Method, s.Path)
	}
	return op
}

func TestTheContractIsTheVersionThisClientSpeaks(t *testing.T) {
	doc := contract(t)
	minor := func(v string) string { return strings.Join(strings.SplitN(v, ".", 3)[:2], ".") }
	if minor(doc.Info.Version) != minor(Version) {
		t.Fatalf("the API is %s, this client %s: a patch is the client's own, the major and minor the API's",
			doc.Info.Version, Version)
	}
	if doc.Servers[0].URL != DefaultBaseURL+"/v2" {
		t.Fatalf("server %s", doc.Servers[0].URL)
	}
}

func TestTheContractDocumentsEveryRequestsPathMethodAndBody(t *testing.T) {
	doc := contract(t)
	for _, s := range everyRequest(t) {
		op := doc.operation(t, s)
		if s.Method == "GET" {
			if s.Body != nil {
				t.Errorf("%s: a GET with a body", s.Path)
			}
			continue
		}
		if op.RequestBody == nil {
			if len(s.Body) != 0 {
				t.Errorf("%s takes no fields: %v", s.Path, s.Body)
			}
			continue
		}
		given := op.RequestBody.Content["application/json"].Schema
		taken := doc.resolve(&given)
		for field, value := range s.Body {
			property, ok := taken.Properties[field]
			if !ok {
				t.Errorf("%s: %s is not in the API", s.Path, field)
			} else if !doc.takes(property, value) {
				t.Errorf("%s: %s = %v is not what the API takes", s.Path, field, value)
			}
		}
		for _, field := range taken.Required {
			if _, ok := s.Body[field]; !ok {
				t.Errorf("%s: %s is required", s.Path, field)
			}
		}
	}
}

func TestTheContractTakesEveryItemAndAuthorField(t *testing.T) {
	doc := contract(t)
	for _, s := range everyRequest(t) {
		if s.Path != "/memory/add" {
			continue
		}
		item, author := doc.Components.Schemas["Item"], doc.Components.Schemas["Author"]
		for _, sentItem := range s.Body["items"].([]any) {
			fields := sentItem.(map[string]any)
			if _, ok := fields["expires"]; !ok {
				t.Error("the item sent no expires: LiftExpiry is not covered")
			}
			for field, value := range fields {
				if property, ok := item.Properties[field]; !ok || !doc.takes(property, value) {
					t.Errorf("item field %s = %v", field, value)
				}
			}
			for field, value := range fields["author"].(map[string]any) {
				if property, ok := author.Properties[field]; !ok || !doc.takes(property, value) {
					t.Errorf("author field %s = %v", field, value)
				}
			}
		}
	}
}

func TestTheContractDocumentsEveryHeaderSent(t *testing.T) {
	doc := contract(t)
	for _, s := range everyRequest(t) {
		taken := map[string]bool{}
		userRequired := false
		for _, p := range doc.operation(t, s).Parameters {
			if p.In == "header" {
				taken[p.Name] = true
				if p.Name == "X-Alexein-User" {
					userRequired = p.Required
				}
			}
		}
		if (s.Header.Get("X-Alexein-User") != "") != userRequired {
			t.Errorf("%s: X-Alexein-User sent %q, required %v", s.Path, s.Header.Get("X-Alexein-User"), userRequired)
		}
		for name := range s.Header {
			if strings.HasPrefix(name, "X-") || name == "Idempotency-Key" {
				if !taken[name] {
					t.Errorf("%s: the route does not take %s", s.Path, name)
				}
			}
		}
	}
}

func TestTheContractHasAMethodForEveryRoute(t *testing.T) {
	doc := contract(t)
	reached := map[string]bool{}
	for _, s := range everyRequest(t) {
		reached[strings.ToLower(s.Method)+" "+s.Path] = true
	}
	var documented, missing, extra []string
	for path, ops := range doc.Paths {
		for method := range ops {
			route := method + " " + path
			documented = append(documented, route)
			if !notOffered[route] && !reached[route] {
				missing = append(missing, route)
			}
		}
	}
	for route := range notOffered {
		if !contains(documented, route) {
			t.Errorf("%s is no longer documented: drop it from notOffered", route)
		}
	}
	for route := range reached {
		if !contains(documented, route) {
			extra = append(extra, route)
		}
	}
	sort.Strings(missing)
	sort.Strings(extra)
	if len(missing) > 0 || len(extra) > 0 {
		t.Fatalf("no method for %v; not documented %v", missing, extra)
	}
}

func contains(list []string, s string) bool {
	for _, each := range list {
		if each == s {
			return true
		}
	}
	return false
}
