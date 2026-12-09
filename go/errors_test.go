package alexein

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"testing"
)

// Every error class, what it holds, and errors.As / errors.Is over it.

func TestEachStatusIsItsErrorType(t *testing.T) {
	cases := []struct {
		status int
		match  func(error) bool
		outage bool
	}{
		{400, func(e error) bool { var x *InvalidRequestError; return errors.As(e, &x) }, false},
		{401, func(e error) bool { var x *AuthenticationError; return errors.As(e, &x) }, false},
		{402, func(e error) bool { var x *QuotaExceededError; return errors.As(e, &x) }, false},
		{403, func(e error) bool { var x *PermissionDeniedError; return errors.As(e, &x) }, false},
		{404, func(e error) bool { var x *NotFoundError; return errors.As(e, &x) }, false},
		{409, func(e error) bool { var x *InvalidRequestError; return errors.As(e, &x) }, false},
		{413, func(e error) bool { var x *InvalidRequestError; return errors.As(e, &x) }, false},
		{422, func(e error) bool { var x *InvalidRequestError; return errors.As(e, &x) }, false},
		{429, func(e error) bool { var x *RateLimitError; return errors.As(e, &x) }, true},
		{500, func(e error) bool { var x *ServiceUnavailableError; return errors.As(e, &x) }, true},
		{502, func(e error) bool { var x *ServiceUnavailableError; return errors.As(e, &x) }, true},
		{503, func(e error) bool { var x *ServiceUnavailableError; return errors.As(e, &x) }, true},
	}
	for _, c := range cases {
		user, _ := dana(t, func(sent) reply { return refuse(c.status, map[string]any{"detail": "no"}) }, WithMaxRetries(0))
		_, err := user.Grep(bg, "x", nil)
		if !c.match(err) {
			t.Errorf("%d: %T", c.status, err)
		}
		var base *AlexeinError
		if !errors.As(err, &base) || base.Status != c.status || base.Detail != "no" || base.Outage() != c.outage {
			t.Errorf("%d: %+v", c.status, base)
		}
		if err.Error() != fmt.Sprintf("%d: no", c.status) {
			t.Errorf("%d: message %q", c.status, err)
		}
		if errors.Is(err, ErrInvalidArgument) {
			t.Errorf("%d: an answer is not an argument mistake", c.status)
		}
	}
}

func TestA422NamesEachField(t *testing.T) {
	user, _ := dana(t, func(sent) reply {
		return refuse(422, map[string]any{"detail": "Invalid request", "errors": []map[string]any{
			{"field": "items.0.text", "message": "Field required"}}})
	})
	_, err := user.Add(bg, "x", nil)
	var invalidErr *InvalidRequestError
	if !errors.As(err, &invalidErr) || invalidErr.Detail != "Invalid request" ||
		len(invalidErr.Errors) != 1 || invalidErr.Errors[0] != (FieldError{"items.0.text", "Field required"}) {
		t.Fatalf("%+v", invalidErr)
	}
}

func TestAValidatorsOwnShapeIsReadToo(t *testing.T) {
	user, _ := dana(t, func(sent) reply {
		return refuse(422, map[string]any{"detail": []map[string]any{
			{"loc": []any{"body", "query"}, "msg": "Field required", "type": "missing"},
			{"loc": []any{"body"}, "msg": "bad body"}}})
	})
	_, err := user.Search(bg, "x", nil)
	var base *AlexeinError
	if !errors.As(err, &base) || base.Detail != "query: Field required; bad body" ||
		base.Errors[0].Field != "query" || base.Errors[1].Field != "" {
		t.Fatalf("%+v", base)
	}
}

func TestQuotaExceededSaysWhichAndUntilWhen(t *testing.T) {
	user, rec := dana(t, func(sent) reply {
		return refuse(402, map[string]any{"detail": "This month's events are used.", "limit": "events",
			"used": 10000, "included": 10000, "resets_at": "2027-01-01T00:00:00Z", "upgrade": "https://app.alexein.ai/console/billing"})
	})
	_, err := user.Add(bg, "x", nil)
	var quota *QuotaExceededError
	if !errors.As(err, &quota) || quota.Limit != "events" || *quota.Used != 10000 || *quota.Included != 10000 ||
		quota.ResetsAt != "2027-01-01T00:00:00Z" || !strings.HasSuffix(quota.Upgrade, "/billing") || quota.Outage() {
		t.Fatalf("%+v", quota)
	}
	if len(rec.all()) != 1 {
		t.Fatal("a 402 is never retried")
	}
	bare := errorFor(402, []byte(`{"detail": "used"}`), "r")
	if q := bare.(*QuotaExceededError); q.Used != nil || q.Limit != "" {
		t.Fatalf("%+v", q)
	}
}

func TestTheRequestIDIsTheAnswersElseOurOwn(t *testing.T) {
	user, rec := dana(t, func(sent) reply {
		return reply{Status: 404, Header: map[string]string{"X-Request-Id": "req_theirs"}, Body: map[string]any{"detail": "no"}}
	})
	_, err := user.History(bg, "x", nil)
	var nf *NotFoundError
	if !errors.As(err, &nf) || nf.RequestID != "req_theirs" {
		t.Fatalf("%+v", nf)
	}
	user, rec = dana(t, func(sent) reply { return refuse(403, map[string]any{"detail": "reads only"}) })
	_, err = user.Forget(bg, ForgetOptions{Items: []string{"i"}})
	var denied *PermissionDeniedError
	if !errors.As(err, &denied) || denied.RequestID != rec.last().Header.Get("X-Request-Id") {
		t.Fatalf("%+v", denied)
	}
}

func TestAnAnswerThatIsNotJSON(t *testing.T) {
	page := "<html>Bad gateway</html>\n"
	user, _ := dana(t, func(sent) reply { return reply{Status: 502, Text: &page} }, WithMaxRetries(0))
	_, err := user.Summary(bg)
	var down *ServiceUnavailableError
	if !errors.As(err, &down) || down.Detail != "<html>Bad gateway</html>" {
		t.Fatalf("%+v", down)
	}
	fine := "not json"
	user, _ = dana(t, func(sent) reply { return reply{Status: 200, Text: &fine} })
	_, err = user.Summary(bg)
	var base *AlexeinError
	if !errors.As(err, &base) || base.Status != 200 || !strings.Contains(err.Error(), "not JSON") {
		t.Fatalf("%v", err)
	}
	bare := ""
	user, _ = dana(t, func(sent) reply { return reply{Status: 401, Text: &bare} })
	if _, err = user.Summary(bg); err.Error() != "401" {
		t.Fatalf("%q", err)
	}
}

func TestUnreachedIsAConnectionErrorAndAnOutage(t *testing.T) {
	user, _ := dana(t, func(sent) reply { return reply{Hangup: true} }, WithMaxRetries(0))
	_, err := user.Grep(bg, "x", nil)
	var conn *APIConnectionError
	var timeout *APITimeoutError
	if !errors.As(err, &conn) || errors.As(err, &timeout) || !conn.Outage() || conn.Status != 0 ||
		!strings.HasPrefix(err.Error(), "Alexein could not be reached") || errors.Unwrap(conn.AlexeinError) == nil {
		t.Fatalf("%T %v", err, err)
	}
}

func TestATimeoutIsAConnectionErrorToo(t *testing.T) {
	err := unreachedError(true, context.DeadlineExceeded, "req_1")
	var conn *APIConnectionError
	var base *AlexeinError
	if !errors.As(err, &conn) || !errors.As(err, &base) || !base.Outage() || base.RequestID != "req_1" ||
		!errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("%T %v", err, err)
	}
}
