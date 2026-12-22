package alexein

import "strconv"

// What Add takes - one text, or items - shaped into the requests it sends: at most 500 items
// each, every one with an Idempotency-Key its retries send again.

// batchSize is the most items the API takes in one add; more go in batches of this many.
const batchSize = 500

// Filters narrows a read to the items that match: author, mentions ("kind:name", or
// "session:<id>") and metadata keys, as {field: value} or {field: {op: value}}, in AND, OR and
// NOT.
type Filters = map[string]any

// Author is who said it. ID is your stable id for the person; Email and Handle join them up.
// Self is true when it is the app user themself.
type Author struct {
	ID     string `json:"id,omitempty"`
	Name   string `json:"name,omitempty"`
	Email  string `json:"email,omitempty"`
	Handle string `json:"handle,omitempty"`
	Self   bool   `json:"self,omitempty"`
}

// Procedure is how the person wants a repeated job done: When it applies and its Steps, in order.
type Procedure struct {
	When  string   `json:"when"`
	Steps []string `json:"steps"`
}

// Item is one thing to remember. Only Text is required; fields left empty are filled from the
// [AddOptions], or not sent. The same ID again is an edit of the item.
type Item struct {
	Text string
	// Kind is "message" (the API's default), "document" or "note".
	Kind    string
	ID      string
	Session string
	Role    string
	Author  *Author
	Title   string
	// About is what it is about, as "kind:name": "project:atlas".
	About []string
	// At is when it happened: an ISO date or timestamp.
	At string
	// Expires is the ISO date it stops being true.
	Expires string
	// LiftExpiry sends "expires": null, lifting the expiry an earlier version of this item set.
	LiftExpiry bool
	// Procedure, on the app user's own words (an Author with Self), is how they want a job done
	// from now on. It waits in Rules for their yes.
	Procedure *Procedure
	// DropProcedure sends "procedure": null, taking back the one an earlier version carried, while it
	// waits: one the person said yes to stands until they stop it, or say yes to another for the
	// same job.
	DropProcedure bool
	Metadata      map[string]any
}

// AddOptions are what Add takes besides the items: the item fields it fills in for every item
// that does not set its own, and how to send them.
type AddOptions struct {
	// ID is the id of the one item added, so the same id again edits it. With several items,
	// give each its own ID: here it is an error matching [ErrInvalidArgument], since one id
	// would make them edits of one another.
	ID      string
	Kind    string
	Session string
	Role    string
	Author  *Author
	Title   string
	About   []string
	Expires string
	At      string
	// Metadata fills the metadata of each item that has none.
	Metadata map[string]any
	// Wait answers once the items are searchable (briefly waited for).
	Wait bool
	// Redact replaces phone numbers, cards, keys and the like with their kind before memory
	// keeps any copy.
	Redact bool
}

// batch is one request of an add: its body and its idempotency key.
type batch struct {
	body body
	key  string
}

func firstOf(own, fallback string) string {
	if own != "" {
		return own
	}
	return fallback
}

// shape is an item as the API takes it: its own fields, else the defaults, else unsent.
func shape(item Item, o AddOptions) (map[string]any, error) {
	if item.Text == "" {
		return nil, invalid("an item needs text")
	}
	about, author, metadata := item.About, item.Author, item.Metadata
	if about == nil {
		about = o.About
	}
	if author == nil {
		author = o.Author
	}
	if metadata == nil {
		metadata = o.Metadata
	}
	out := compact(body{
		"text":     item.Text,
		"kind":     firstOf(item.Kind, o.Kind),
		"id":       firstOf(item.ID, o.ID),
		"session":  firstOf(item.Session, o.Session),
		"role":     firstOf(item.Role, o.Role),
		"title":    firstOf(item.Title, o.Title),
		"about":    about,
		"at":       firstOf(item.At, o.At),
		"expires":  firstOf(item.Expires, o.Expires),
		"metadata": metadata,
	})
	if author != nil {
		out["author"] = author
	}
	if item.LiftExpiry {
		out["expires"] = nil
	}
	if item.Procedure != nil {
		out["procedure"] = item.Procedure
	}
	if item.DropProcedure {
		out["procedure"] = nil
	}
	return out, nil
}

// batches are the requests an add is: one per 500 items, each keyed
// "<one uuid for the call>-<index>", so a retried batch is the same items again, never a second
// copy. None for no items.
func batches(items []Item, opts *AddOptions) ([]batch, error) {
	o := orZero(opts)
	if o.ID != "" && len(items) > 1 {
		return nil, invalid("ID names one item, and this add has several: give each item its own ID instead")
	}
	shaped := make([]map[string]any, 0, len(items))
	for _, item := range items {
		s, err := shape(item, o)
		if err != nil {
			return nil, err
		}
		shaped = append(shaped, s)
	}
	if len(shaped) == 0 {
		return nil, nil
	}
	call := newUUID()
	var out []batch
	for at := 0; at < len(shaped); at += batchSize {
		end := min(at+batchSize, len(shaped))
		out = append(out, batch{
			body: body{"items": shaped[at:end], "wait": o.Wait, "redact": o.Redact},
			key:  call + "-" + strconv.Itoa(at/batchSize),
		})
	}
	return out, nil
}
