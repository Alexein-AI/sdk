package alexein

import (
	"bytes"
	"encoding/json"
	"strconv"
)

type fields map[string]json.RawMessage

var emptyObject = json.RawMessage("{}")

func fieldsOf(raw []byte) (fields, bool) {
	var f fields
	if json.Unmarshal(raw, &f) != nil || f == nil {
		return fields{}, false
	}
	return f, true
}

func rawOf(raw []byte) json.RawMessage {
	if _, ok := fieldsOf(raw); !ok {
		return emptyObject
	}
	return json.RawMessage(bytes.Clone(raw))
}

func textOf(raw json.RawMessage) string {
	var s string
	if json.Unmarshal(raw, &s) == nil {
		return s
	}
	trimmed := bytes.TrimSpace(raw)
	if len(trimmed) == 0 {
		return ""
	}
	switch c := trimmed[0]; {
	case c == 't' || c == 'f' || c == '-' || (c >= '0' && c <= '9'):
		return string(trimmed)
	}
	return ""
}

func (f fields) present(key string) bool {
	raw, ok := f[key]
	return ok && string(bytes.TrimSpace(raw)) != "null"
}

func (f fields) isString(key string) bool {
	var s string
	return json.Unmarshal(f[key], &s) == nil && f.present(key)
}

func (f fields) text(key string) string { return textOf(f[key]) }

func (f fields) count(key string) int {
	if n := f.maybeCount(key); n != nil {
		return *n
	}
	return 0
}

func (f fields) maybeCount(key string) *int {
	raw, ok := f[key]
	if !ok {
		return nil
	}
	var n float64
	if json.Unmarshal(raw, &n) != nil {
		var s string
		if json.Unmarshal(raw, &s) != nil {
			return nil
		}
		parsed, err := strconv.ParseFloat(s, 64)
		if err != nil {
			return nil
		}
		n = parsed
	}
	whole := int(n)
	return &whole
}

func (f fields) boolean(key string) bool {
	var b bool
	return json.Unmarshal(f[key], &b) == nil && b
}

func (f fields) maybeBool(key string) *bool {
	var b bool
	if !f.present(key) || json.Unmarshal(f[key], &b) != nil {
		return nil
	}
	return &b
}

func (f fields) list(key string) []json.RawMessage {
	var out []json.RawMessage
	if !f.present(key) || json.Unmarshal(f[key], &out) != nil {
		return nil
	}
	if out == nil {
		out = []json.RawMessage{}
	}
	return out
}

func (f fields) strings(key string) []string {
	if out := f.maybeStrings(key); out != nil {
		return out
	}
	return []string{}
}

func (f fields) maybeStrings(key string) []string {
	listed := f.list(key)
	if listed == nil {
		return nil
	}
	out := make([]string, len(listed))
	for i, raw := range listed {
		out[i] = textOf(raw)
	}
	return out
}

func (f fields) object(key string) json.RawMessage {
	if _, ok := fieldsOf(f[key]); !ok {
		return nil
	}
	return f[key]
}

func each[T any](f fields, key string, read func(json.RawMessage) T) []T {
	listed := f.list(key)
	out := make([]T, 0, len(listed))
	for _, raw := range listed {
		out = append(out, read(raw))
	}
	return out
}
