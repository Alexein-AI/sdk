package alexein

import (
	"errors"
	"strings"
	"testing"
	"time"
)

// The settings: from the options, else the environment, else the defaults.

func TestNoKeyIsAnErrorNamingTheVariable(t *testing.T) {
	t.Setenv("ALEXEIN_API_KEY", "")
	_, err := New()
	var failure *AlexeinError
	if !errors.As(err, &failure) {
		t.Fatalf("want an *AlexeinError, got %v", err)
	}
	for _, want := range []string{"ALEXEIN_API_KEY", "https://app.alexein.ai/console/keys"} {
		if !strings.Contains(err.Error(), want) {
			t.Errorf("%q does not name %s", err, want)
		}
	}
	if _, err := New(WithAPIKey("")); err == nil {
		t.Error("an empty key given is no key")
	}
}

func TestTheEnvironmentGivesKeyAndHost(t *testing.T) {
	t.Setenv("ALEXEIN_API_KEY", "ak_env")
	t.Setenv("ALEXEIN_API_URL", "http://localhost:8210/v2/")
	client, err := New()
	if err != nil {
		t.Fatal(err)
	}
	if client.key != "ak_env" || client.BaseURL != "http://localhost:8210" {
		t.Fatalf("key %q, base %q", client.key, client.BaseURL)
	}
	given, _ := New(WithAPIKey("ak_given"), WithBaseURL("https://eu.example"))
	if given.key != "ak_given" || given.BaseURL != "https://eu.example" {
		t.Fatalf("the options come first: %q %q", given.key, given.BaseURL)
	}
}

func TestDefaults(t *testing.T) {
	t.Setenv("ALEXEIN_API_URL", "")
	client, err := New(WithAPIKey("ak"))
	if err != nil {
		t.Fatal(err)
	}
	if client.BaseURL != DefaultBaseURL || client.Timeout != 60*time.Second ||
		client.MaxRetries != 2 || client.FailOpen || client.Integration != "" {
		t.Fatalf("%+v", client)
	}
	if client.userAgent != "alexein-go/"+Version {
		t.Fatalf("User-Agent %q", client.userAgent)
	}
}

func TestTheBaseURLIsTheHost(t *testing.T) {
	for given, want := range map[string]string{
		"https://api.alexein.ai":        "https://api.alexein.ai",
		"https://api.alexein.ai/":       "https://api.alexein.ai",
		"https://api.alexein.ai/v2":     "https://api.alexein.ai",
		"http://localhost:8210/v2/":     "http://localhost:8210",
		" http://localhost:8210//v2 ":   "http://localhost:8210",
		"https://proxy.example/alexein": "https://proxy.example/alexein",
	} {
		if got := normalizeBaseURL(given); got != want {
			t.Errorf("%q: got %q, want %q", given, got, want)
		}
	}
}

func TestIntegrationIsOneWordInTheUserAgent(t *testing.T) {
	client, err := New(WithAPIKey("ak"), WithIntegration("langgraph"))
	if err != nil {
		t.Fatal(err)
	}
	if client.userAgent != "alexein-go/"+Version+" langgraph" {
		t.Fatalf("User-Agent %q", client.userAgent)
	}
	for _, bad := range []string{"Lang Graph", "-x", "a/b", strings.Repeat("a", 33)} {
		if _, err := New(WithAPIKey("ak"), WithIntegration(bad)); !errors.Is(err, ErrInvalidArgument) {
			t.Errorf("%q: %v", bad, err)
		}
	}
}

func TestSettingsOutOfRange(t *testing.T) {
	for _, opt := range []Option{WithTimeout(0), WithTimeout(-time.Second), WithMaxRetries(-1)} {
		if _, err := New(WithAPIKey("ak"), opt); !errors.Is(err, ErrInvalidArgument) {
			t.Errorf("want ErrInvalidArgument, got %v", err)
		}
	}
	if client, err := New(WithAPIKey("ak"), WithMaxRetries(0)); err != nil || client.MaxRetries != 0 {
		t.Fatalf("no retries is a setting: %v", err)
	}
}

func TestAppUserIDs(t *testing.T) {
	client, _ := New(WithAPIKey("ak"))
	for _, good := range []string{
		"dana", "user_42", "auth0|65f1c2", "dana@example.com", "550e8400-e29b-41d4-a716-446655440000",
		"a b", "x", strings.Repeat("a", 128),
	} {
		if user, err := client.User(good); err != nil || user.ID != good {
			t.Errorf("%q: %v", good, err)
		}
	}
	for _, bad := range []string{
		"", " dana", "dana ", "da\nna", "da\tna", "danè", "дана", strings.Repeat("a", 129), "\x7f",
	} {
		if _, err := client.User(bad); !errors.Is(err, ErrInvalidArgument) {
			t.Errorf("%q: want ErrInvalidArgument, got %v", bad, err)
		}
	}
}
