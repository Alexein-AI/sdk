package alexein

import (
	"context"
	"log/slog"
	"net/http"
	"os"
	"regexp"
	"strings"
	"time"
)

const (
	// DefaultBaseURL is the API's host; the client adds /v2.
	DefaultBaseURL = "https://api.alexein.ai"
	// DefaultTimeout is how long one attempt may take: long enough for the slowest search and an
	// add that waits. A caller that cannot wait sets less.
	DefaultTimeout = 60 * time.Second
	// DefaultMaxRetries is how many more times a 429, a 503, a timeout or an unreached service
	// is tried.
	DefaultMaxRetries = 2

	keysPage = "https://app.alexein.ai/console/keys"
)

// integrationToken is one short lowercase word, added to the User-Agent: "langgraph".
var integrationToken = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,31}$`)

// userID is an app user id as the API takes it (any id an app already has, up to 128 characters
// with no control character and no space at either end), checked before a round trip. ASCII
// only: the X-Alexein-User header carries no other text faithfully.
var userID = regexp.MustCompile(`^[!-~](?:[ -~]{0,126}[!-~])?$`)

// Option sets one of the client's settings. Each has a default; see [New].
type Option func(*settings)

type settings struct {
	key        *string
	baseURL    *string
	timeout    time.Duration
	maxRetries int
	failOpen   bool
	integ      string
	logger     *slog.Logger
	http       *http.Client
}

// WithAPIKey sets the API key. Without it, ALEXEIN_API_KEY from the environment.
func WithAPIKey(key string) Option { return func(s *settings) { s.key = &key } }

// WithBaseURL sets the API's host. Without it, ALEXEIN_API_URL from the environment, else
// https://api.alexein.ai. A trailing / or /v2 names the same host.
func WithBaseURL(url string) Option { return func(s *settings) { s.baseURL = &url } }

// WithTimeout sets how long one attempt may take: 60 s by default.
func WithTimeout(timeout time.Duration) Option { return func(s *settings) { s.timeout = timeout } }

// WithMaxRetries sets how many more times a 429, a 503, a timeout or an unreached service is
// tried: 2 by default.
func WithMaxRetries(n int) Option { return func(s *settings) { s.maxRetries = n } }

// WithFailOpen rides out an outage - memory unreachable, timing out, or answering 429 or 5xx
// after its retries: Search answers an empty result and Add saves nothing, each with Failed set
// and a warning logged, instead of returning the error. A wrong key or request still returns
// its error.
func WithFailOpen(failOpen bool) Option { return func(s *settings) { s.failOpen = failOpen } }

// WithIntegration adds one short lowercase word to the User-Agent (alexein-go/0.3.0 my-app), so
// the console's request logs show where calls came from.
func WithIntegration(word string) Option { return func(s *settings) { s.integ = word } }

// WithLogger sets where warnings go: [slog.Default] by default.
func WithLogger(logger *slog.Logger) Option { return func(s *settings) { s.logger = logger } }

// WithHTTPClient sets the HTTP client to send with: one of the client's own by default. The
// per-attempt timeout is applied through each request's context, whatever the client's own.
func WithHTTPClient(client *http.Client) Option { return func(s *settings) { s.http = client } }

// Client is an Alexein client for one API key. Make one with [New]; it is safe for concurrent
// use. client.User("dana") is the memory of one of your app users.
type Client struct {
	// BaseURL is the API's host, without /v2.
	BaseURL string
	// Timeout is how long one attempt may take.
	Timeout    time.Duration
	MaxRetries int
	FailOpen   bool
	// Integration is the word in the User-Agent, or "".
	Integration string

	key       string
	userAgent string
	logger    *slog.Logger
	http      *http.Client
	ownHTTP   bool
	// sleep waits between attempts; tests replace it.
	sleep func(context.Context, time.Duration) error
}

// New makes a client. With no options it reads ALEXEIN_API_KEY (required) and ALEXEIN_API_URL
// from the environment. Without a key it returns an [*AlexeinError] naming the variable and
// where to make a key; a setting out of range matches [ErrInvalidArgument].
func New(opts ...Option) (*Client, error) {
	s := settings{timeout: DefaultTimeout, maxRetries: DefaultMaxRetries}
	for _, opt := range opts {
		opt(&s)
	}
	key := os.Getenv("ALEXEIN_API_KEY")
	if s.key != nil {
		key = *s.key
	}
	if key == "" {
		said := "no API key: pass alexein.WithAPIKey(...), or set ALEXEIN_API_KEY. Make one in " +
			"the console, under API keys: " + keysPage
		return nil, &AlexeinError{Detail: said, message: said}
	}
	if s.integ != "" && !integrationToken.MatchString(s.integ) {
		return nil, invalid("integration must be one short lowercase word: %q", s.integ)
	}
	if s.timeout <= 0 {
		return nil, invalid("timeout must be more than 0: %v", s.timeout)
	}
	if s.maxRetries < 0 {
		return nil, invalid("max retries must be 0 or more: %d", s.maxRetries)
	}
	base := os.Getenv("ALEXEIN_API_URL")
	if s.baseURL != nil {
		base = *s.baseURL
	}
	if base == "" {
		base = DefaultBaseURL
	}
	agent := "alexein-go/" + Version
	if s.integ != "" {
		agent += " " + s.integ
	}
	if s.logger == nil {
		s.logger = slog.Default()
	}
	own := s.http == nil
	if own {
		s.http = &http.Client{}
	}
	return &Client{
		BaseURL:     normalizeBaseURL(base),
		Timeout:     s.timeout,
		MaxRetries:  s.maxRetries,
		FailOpen:    s.failOpen,
		Integration: s.integ,
		key:         key,
		userAgent:   agent,
		logger:      s.logger,
		http:        s.http,
		ownHTTP:     own,
		sleep:       sleep,
	}, nil
}

// normalizeBaseURL is the host a base URL names: http://localhost:8210/v2/ is
// http://localhost:8210.
func normalizeBaseURL(url string) string {
	url = strings.TrimRight(strings.TrimSpace(url), "/")
	return strings.TrimRight(strings.TrimSuffix(url, "/v2"), "/")
}

// checkUserID is nil for a usable app user id, else an error saying what one is.
func checkUserID(id string) error {
	if !userID.MatchString(id) {
		return invalid("not a usable app user id: %q (up to 128 characters, no control "+
			"characters, no space at either end, ASCII only)", id)
	}
	return nil
}

// User is the memory of one of your app users, by the id your app already has for them (a
// UUID, an email): up to 128 characters, no control characters, no space at either end, ASCII
// only. Any other id is an error matching [ErrInvalidArgument], before any request.
func (c *Client) User(id string) (*User, error) {
	if err := checkUserID(id); err != nil {
		return nil, err
	}
	return &User{ID: id, client: c}, nil
}

// Me is what this key is: its organisation, project, and whether it writes. Names no app user.
func (c *Client) Me(ctx context.Context) (*Me, error) {
	raw, err := c.send(ctx, request{method: http.MethodGet, path: "/me"}, "")
	if err != nil {
		return nil, err
	}
	return parseMe(raw), nil
}

// Users lists the app users of this key's project with memory, a page at a time in id order.
func (c *Client) Users(ctx context.Context, opts *PageOptions) (*UsersPage, error) {
	o := orZero(opts)
	raw, err := c.send(ctx, post("users", body{"limit": o.Limit, "cursor": o.Cursor}), "")
	if err != nil {
		return nil, err
	}
	return parseUsersPage(raw), nil
}

// IterUsers is every app user with memory, across pages, limit to a page (0: the API's
// default).
func (c *Client) IterUsers(ctx context.Context, limit int) *Iter[AppUser] {
	return newIter(ctx, func(ctx context.Context, cursor string) ([]AppUser, string, error) {
		page, err := c.Users(ctx, &PageOptions{Limit: limit, Cursor: cursor})
		if err != nil {
			return nil, "", err
		}
		return page.Users, page.Next, nil
	})
}

// Close releases the idle connections of the client's own HTTP client; one given with
// [WithHTTPClient] is left as it is. The client can still be used after.
func (c *Client) Close() {
	if c.ownHTTP {
		c.http.CloseIdleConnections()
	}
}

func orZero[T any](opts *T) T {
	if opts == nil {
		var zero T
		return zero
	}
	return *opts
}
