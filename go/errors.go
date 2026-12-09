package alexein

import (
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

// ErrInvalidArgument is what a mistake in the arguments matches, caught before any request: an
// app user id the API would refuse, a forget that names nothing, feedback with no search id,
// one id for several items, an item with no text, a setting out of range. The Python client
// raises a ValueError for these, the TypeScript client a RangeError.
var ErrInvalidArgument = errors.New("alexein: invalid argument")

func invalid(format string, args ...any) error {
	return fmt.Errorf("%w: %s", ErrInvalidArgument, fmt.Sprintf(format, args...))
}

// FieldError is one field a 422 named, and what it takes.
type FieldError struct {
	// Field is where in the body: "query", "items.0.text"; empty for the body itself.
	Field   string
	Message string
}

// AlexeinError is every error a request ends in. The other error types each hold one and
// unwrap to it, so errors.As(err, &alexeinErr) matches any of them.
type AlexeinError struct {
	// Status is the HTTP status, or 0 when no response came back.
	Status int
	// Detail is the API's own explanation; for a transport failure, what went wrong.
	Detail string
	// Errors is, on a 422, each field the body got wrong. Empty otherwise.
	Errors []FieldError
	// RequestID is the request's id: the X-Request-Id this client sent, which the API logs and
	// answers with. Quote it when you ask for help, or find the request in the console's request
	// logs.
	RequestID string

	message   string
	unreached bool
	cause     error
}

func (e *AlexeinError) Error() string { return e.message }

// Unwrap is what caused a transport failure (a timeout, a refused connection), if anything.
func (e *AlexeinError) Unwrap() error { return e.cause }

// Outage says whether this means memory is unavailable - unreachable, too slow, too busy or
// failing - rather than that the request or the key is wrong. A client made with
// [WithFailOpen] rides out an outage; a mistake still returns its error.
func (e *AlexeinError) Outage() bool {
	return e.unreached || e.Status == 429 || e.Status >= 500
}

// AuthenticationError is a 401: no key, or one the service did not issue.
type AuthenticationError struct{ *AlexeinError }

func (e *AuthenticationError) Unwrap() error { return e.AlexeinError }

// PermissionDeniedError is a 403: the key reads, and the call writes; or the key's organisation
// is closed.
type PermissionDeniedError struct{ *AlexeinError }

func (e *PermissionDeniedError) Unwrap() error { return e.AlexeinError }

// NotFoundError is a 404: nothing was ever added for this app user, or memory holds nothing by
// the ref or id given. Search answers an empty result instead.
type NotFoundError struct{ *AlexeinError }

func (e *NotFoundError) Unwrap() error { return e.AlexeinError }

// InvalidRequestError is a 400, 413, 422 or any other 4xx: the request itself is wrong.
// Retrying will not help.
type InvalidRequestError struct{ *AlexeinError }

func (e *InvalidRequestError) Unwrap() error { return e.AlexeinError }

// QuotaExceededError is a 402: the organisation has used this month's events or retrievals.
// Only an add (events) and a search (retrievals) return it; every other read is free and never
// refused. Never retried, and not an outage, so a fail-open client returns it too: it lasts
// until ResetsAt, the 1st of next month, or until the plan is upgraded.
type QuotaExceededError struct {
	*AlexeinError
	// Limit is which one was used: "events" or "retrievals"; empty when the answer left it out.
	Limit string
	// Used and Included are its figures; nil when the answer left them out.
	Used     *int
	Included *int
	// ResetsAt is when it lasts until.
	ResetsAt string
	// Upgrade is where to raise it.
	Upgrade string
}

func (e *QuotaExceededError) Unwrap() error { return e.AlexeinError }

// RateLimitError is a 429, after retries: too many requests in flight, or reads too fast.
// Retried for you, after Retry-After seconds (when at most 60) or with backoff.
type RateLimitError struct{ *AlexeinError }

func (e *RateLimitError) Unwrap() error { return e.AlexeinError }

// ServiceUnavailableError is a 5xx, after retries (503 is retried; the rest are not): the
// service is busy or failing.
type ServiceUnavailableError struct{ *AlexeinError }

func (e *ServiceUnavailableError) Unwrap() error { return e.AlexeinError }

// APIConnectionError is the service not reached, after retries. Its Outage is always true.
type APIConnectionError struct{ *AlexeinError }

func (e *APIConnectionError) Unwrap() error { return e.AlexeinError }

// APITimeoutError is the service not answering in time, after retries. It unwraps to an
// [*APIConnectionError].
type APITimeoutError struct{ *APIConnectionError }

func (e *APITimeoutError) Unwrap() error { return e.APIConnectionError }

// errorFor is the error an answer with this status and body is.
func errorFor(status int, body []byte, requestID string) error {
	f, isObject := fieldsOf(body)
	var detail string
	var errs []FieldError
	if !isObject {
		detail = strings.TrimSpace(string(body))
	} else {
		listed := f.list("errors")
		if listed == nil && !f.isString("detail") {
			listed = f.list("detail") // a validator's [{loc, msg}], from a proxy or an older service
		}
		errs = fieldErrors(listed)
		if f.isString("detail") {
			detail = f.text("detail")
		} else {
			said := make([]string, 0, len(errs))
			for _, e := range errs {
				if e.Field != "" {
					said = append(said, e.Field+": "+e.Message)
				} else {
					said = append(said, e.Message)
				}
			}
			detail = strings.Join(said, "; ")
		}
	}
	message := fmt.Sprint(status)
	if detail != "" {
		message = fmt.Sprintf("%d: %s", status, detail)
	}
	base := &AlexeinError{Status: status, Detail: detail, Errors: errs, RequestID: requestID, message: message}
	switch {
	case status == 401:
		return &AuthenticationError{base}
	case status == 402:
		return &QuotaExceededError{
			AlexeinError: base,
			Limit:        f.text("limit"),
			Used:         f.maybeCount("used"),
			Included:     f.maybeCount("included"),
			ResetsAt:     f.text("resets_at"),
			Upgrade:      f.text("upgrade"),
		}
	case status == 403:
		return &PermissionDeniedError{base}
	case status == 404:
		return &NotFoundError{base}
	case status == 429:
		return &RateLimitError{base}
	case status >= 500:
		return &ServiceUnavailableError{base}
	case status >= 400:
		return &InvalidRequestError{base}
	}
	return base
}

// fieldErrors reads [{field, message}], or a validator's [{loc, msg}].
func fieldErrors(given []json.RawMessage) []FieldError {
	out := make([]FieldError, 0, len(given))
	for _, raw := range given {
		e, _ := fieldsOf(raw)
		if loc := e.list("loc"); loc != nil {
			parts := make([]string, 0, len(loc))
			for i, part := range loc {
				said := textOf(part)
				if i == 0 && said == "body" {
					continue
				}
				parts = append(parts, said)
			}
			out = append(out, FieldError{Field: strings.Join(parts, "."), Message: e.text("msg")})
			continue
		}
		out = append(out, FieldError{Field: e.text("field"), Message: e.text("message")})
	}
	return out
}

// unreachedError is a request that got no answer: a timeout, or a connection that failed.
func unreachedError(timedOut bool, cause error, requestID string) error {
	if timedOut {
		said := "Alexein did not answer in time: " + cause.Error()
		return &APITimeoutError{&APIConnectionError{&AlexeinError{
			Detail: said, RequestID: requestID, message: said, unreached: true, cause: cause,
		}}}
	}
	said := "Alexein could not be reached: " + cause.Error()
	return &APIConnectionError{&AlexeinError{
		Detail: said, RequestID: requestID, message: said, unreached: true, cause: cause,
	}}
}
