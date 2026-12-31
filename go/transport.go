package alexein

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	mathrand "math/rand"
	"net"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const longestWait = 60 * time.Second

var retryAfter = regexp.MustCompile(`^\d+(\.\d+)?$`)

type body map[string]any

type request struct {
	method  string
	path    string
	body    body
	headers map[string]string
}

func post(route string, b body) request {
	return request{method: http.MethodPost, path: "/memory/" + route, body: b}
}

func compact(b body) map[string]any {
	out := map[string]any{}
	for k, v := range b {
		switch v := v.(type) {
		case nil:
			continue
		case string:
			if v == "" {
				continue
			}
		case int:
			if v == 0 {
				continue
			}
		case bool:
			if !v {
				continue
			}
		case *bool:
			if v == nil {
				continue
			}
			out[k] = *v
			continue
		case []string:
			if len(v) == 0 {
				continue
			}
		case map[string]any:
			if v == nil {
				continue
			}
		}
		out[k] = v
	}
	return out
}

func requestID() string {
	var b [16]byte
	_, _ = rand.Read(b[:])
	return "req_" + hex.EncodeToString(b[:])
}

func newUUID() string {
	var b [16]byte
	_, _ = rand.Read(b[:])
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:16])
}

func sleep(ctx context.Context, d time.Duration) error {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-timer.C:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func pauseFor(attempt, status int, header http.Header) (time.Duration, bool) {
	if status != 0 {
		if status != 429 && status != 503 {
			return 0, false
		}
		if after := strings.TrimSpace(header.Get("Retry-After")); retryAfter.MatchString(after) {
			seconds, _ := strconv.ParseFloat(after, 64)
			wait := time.Duration(seconds * float64(time.Second))
			return wait, wait <= longestWait
		}
	}
	backoff := 0.5 * math.Pow(2, float64(attempt)) * (0.75 + mathrand.Float64()*0.5)
	return time.Duration(backoff * float64(time.Second)), true
}

type answer struct {
	status  int
	header  http.Header
	body    []byte
	failure error
}

func (c *Client) send(ctx context.Context, r request, user string) (json.RawMessage, error) {
	rid := requestID()
	var payload []byte
	if r.method == http.MethodPost {
		var err error
		if payload, err = json.Marshal(compact(r.body)); err != nil {
			return nil, invalid("the request cannot be sent as JSON: %v", err)
		}
	}
	for attempt := 0; ; attempt++ {
		got := c.attempt(ctx, r, payload, user, rid)
		if got.failure == nil && got.status >= 200 && got.status < 300 {
			if len(bytes.TrimSpace(got.body)) == 0 {
				return emptyObject, nil
			}
			if !json.Valid(got.body) {
				said := fmt.Sprintf("%d: the answer is not JSON: %.200s", got.status, got.body)
				return nil, &AlexeinError{Status: got.status, Detail: said, message: said,
					RequestID: answeredID(got.header, rid)}
			}
			return got.body, nil
		}
		failure := got.failure
		if failure == nil {
			failure = errorFor(got.status, got.body, answeredID(got.header, rid))
		}
		if ctx.Err() != nil || attempt >= c.MaxRetries {
			return nil, failure
		}
		pause, again := pauseFor(attempt, got.status, got.header)
		if !again {
			return nil, failure
		}
		if c.sleep(ctx, pause) != nil {
			return nil, failure
		}
	}
}

func answeredID(header http.Header, rid string) string {
	if said := header.Get("X-Request-Id"); said != "" {
		return said
	}
	return rid
}

func (c *Client) attempt(ctx context.Context, r request, payload []byte, user, rid string) answer {
	attemptCtx, cancel := context.WithTimeout(ctx, c.Timeout)
	defer cancel()
	var reader io.Reader
	if payload != nil {
		reader = bytes.NewReader(payload)
	}
	req, err := http.NewRequestWithContext(attemptCtx, r.method, c.BaseURL+"/v2"+r.path, reader)
	if err != nil {
		return answer{failure: unreachedError(false, err, rid)}
	}
	req.Header.Set("Authorization", "Bearer "+c.key)
	req.Header.Set("User-Agent", c.userAgent)
	req.Header.Set("X-Request-Id", rid)
	for name, value := range r.headers {
		req.Header.Set(name, value)
	}
	if user != "" {
		req.Header.Set("X-Alexein-User", user)
	}
	if payload != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := c.http.Do(req)
	if err != nil {
		return answer{failure: c.unreached(ctx, attemptCtx, err, rid)}
	}
	defer resp.Body.Close()
	said, err := io.ReadAll(resp.Body)
	if err != nil {
		return answer{failure: c.unreached(ctx, attemptCtx, err, rid)}
	}
	return answer{status: resp.StatusCode, header: resp.Header, body: said}
}

func (c *Client) unreached(ctx, attemptCtx context.Context, err error, rid string) error {
	if ctx.Err() != nil {
		return unreachedError(errors.Is(ctx.Err(), context.DeadlineExceeded), ctx.Err(), rid)
	}
	var netErr net.Error
	timedOut := errors.Is(attemptCtx.Err(), context.DeadlineExceeded) ||
		(errors.As(err, &netErr) && netErr.Timeout())
	return unreachedError(timedOut, err, rid)
}
