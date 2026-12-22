package alexein

import (
	"context"
	"encoding/json"
	"errors"
)

// User is one app user's memory: every call sends their id as X-Alexein-User. Make one with
// [Client.User]. Options passed as nil, and fields left at their zero value, are not sent, so the
// API's defaults apply.
type User struct {
	// ID is your id for this app user.
	ID     string
	client *Client
}

func (u *User) send(ctx context.Context, r request) (json.RawMessage, error) {
	return u.client.send(ctx, r, u.ID)
}

// call sends r and reads its answer with parse.
func call[T any](ctx context.Context, u *User, r request, parse func(json.RawMessage) T) (T, error) {
	raw, err := u.send(ctx, r)
	if err != nil {
		var zero T
		return zero, err
	}
	return parse(raw), nil
}

// rideOut is nil when this client fails open and err is an outage: then it logs it, and the
// caller answers empty. Memory being down costs a reply its memory, not the reply. A call the
// caller cancelled is not an outage: its error comes back, so the caller sees its own cancel.
func (u *User) rideOut(err error, what string) error {
	var failure *AlexeinError
	if !u.client.FailOpen || errors.Is(err, context.Canceled) || !errors.As(err, &failure) ||
		!failure.Outage() {
		return err
	}
	u.client.logger.Warn("Alexein is unavailable, so "+what+" for "+u.ID+" was skipped: "+err.Error(),
		"user", u.ID)
	return nil
}

// Add remembers one text. The options fill in its fields; see [User.AddItems].
func (u *User) Add(ctx context.Context, text string, opts *AddOptions) (*AddResult, error) {
	return u.AddItems(ctx, []Item{{Text: text}}, opts)
}

// AddItems remembers items. The options fill in each item's unset fields. More than 500 items go
// as several requests, and a retry never saves an item twice. No items sends nothing and answers
// an empty result.
func (u *User) AddItems(ctx context.Context, items []Item, opts *AddOptions) (*AddResult, error) {
	sending, err := batches(items, opts)
	if err != nil {
		return nil, err
	}
	results := []*AddResult{}
	for _, b := range sending {
		r := post("add", b.body)
		r.headers = map[string]string{"Idempotency-Key": b.key}
		raw, err := u.send(ctx, r)
		if err != nil {
			if err := u.rideOut(err, "add"); err != nil {
				return nil, err
			}
			return mergedAdd(results, true), nil
		}
		results = append(results, parseAddResult(raw))
	}
	return mergedAdd(results, false), nil
}

// Origin narrows a read to what a connected app delivered. Kind takes one kind or several.
type Origin struct {
	Provider string
	Source   string
	Kind     []string
}

// SearchOptions narrow a search.
type SearchOptions struct {
	// Before is an ISO date: the question is answered as of that day.
	Before string
	// After is an ISO date: only memory from this day on; the answer is then the facts and
	// excerpts that match.
	After   string
	Filters Filters
	// Fast answers sooner, a little less precisely.
	Fast bool
	Origin
}

// Search is what memory holds for a question: known lines, facts and excerpts, in order.
func (u *User) Search(ctx context.Context, query string, opts *SearchOptions) (*SearchResult, error) {
	o := orZero(opts)
	result, err := call(ctx, u, post("search", body{
		"query": query, "before": o.Before, "after": o.After, "filters": o.Filters,
		"provider": o.Provider, "source": o.Source, "kind": o.Kind, "fast": o.Fast,
	}), parseSearchResult)
	if err != nil {
		if err := u.rideOut(err, "search"); err != nil {
			return nil, err
		}
		return unavailableSearch(query), nil
	}
	return result, nil
}

// GrepOptions narrow a grep.
type GrepOptions struct {
	Limit int
	Origin
}

// Grep is the excerpts holding an exact phrase, ignoring case.
func (u *User) Grep(ctx context.Context, pattern string, opts *GrepOptions) (*Memories, error) {
	o := orZero(opts)
	return call(ctx, u, post("grep", body{
		"pattern": pattern, "limit": o.Limit, "provider": o.Provider, "source": o.Source, "kind": o.Kind,
	}), parseMemoriesResult)
}

// LatestOptions narrow what Latest answers. Place is a connected app, a channel or a repository.
type LatestOptions struct {
	K       int
	Place   string
	After   string
	Before  string
	Filters Filters
	Origin
}

// Latest is the most recent excerpts, newest first; with After and Before, everything between.
func (u *User) Latest(ctx context.Context, opts *LatestOptions) (*Memories, error) {
	o := orZero(opts)
	return call(ctx, u, post("latest", body{
		"k": o.K, "place": o.Place, "after": o.After, "before": o.Before, "filters": o.Filters,
		"provider": o.Provider, "source": o.Source, "kind": o.Kind,
	}), parseMemoriesResult)
}

// AroundOptions say how many excerpts on each side.
type AroundOptions struct {
	Width int
}

// Around is the excerpts just before and after one, from the same conversation, in order.
func (u *User) Around(ctx context.Context, ref string, opts *AroundOptions) (*Memories, error) {
	return call(ctx, u, post("around", body{"ref": ref, "width": orZero(opts).Width}), parseMemoriesResult)
}

// Open is one memory by its ref, whole: an excerpt, or a fact with the excerpts it came from.
func (u *User) Open(ctx context.Context, ref string) (*Opened, error) {
	return call(ctx, u, post("open", body{"ref": ref}), parseOpened)
}

// SubjectOptions say how many facts at most.
type SubjectOptions struct {
	Limit int
}

// Subject is one person or thing by name, whole: how it went, its values now, its facts in the
// order they were said, the conversations about it, and how it relates to others.
func (u *User) Subject(ctx context.Context, name string, opts *SubjectOptions) (*Subject, error) {
	return call(ctx, u, post("subject", body{"name": name, "limit": orZero(opts).Limit}), parseSubject)
}

// Related is what the people and things one fact or excerpt names link to, by its ref.
func (u *User) Related(ctx context.Context, ref string) (*Related, error) {
	return call(ctx, u, post("related", body{"ref": ref}), parseRelated)
}

// HowTheyWorkOptions say whose ways, and for where. Who is someone in this memory, by name;
// empty, the person. Surface is where the writing is for, such as a channel or a repository;
// empty, where they write most.
type HowTheyWorkOptions struct {
	Who     string
	Surface string
}

// HowTheyWork is how the person writes on each surface, for an agent about to write for them.
func (u *User) HowTheyWork(ctx context.Context, opts *HowTheyWorkOptions) (*Ways, error) {
	o := orZero(opts)
	return call(ctx, u, post("how_they_work", body{"who": o.Who, "surface": o.Surface}), parseWays)
}

// Lessons is what an assistant should know before task: how the person corrected assistants
// and the notes they left on answers, most like it first. Only what they said yes to.
func (u *User) Lessons(ctx context.Context, task string) (*Lessons, error) {
	return call(ctx, u, post("lessons", body{"task": task}), parseLessons)
}

// Procedures is the steps the person wants for a kind of job, by its name, such as "cutting a
// release": the five closest of the procedures they said yes to, nearest first. Most jobs have none,
// so let your model pick the one that is for this job, or none. With job empty, the names of the
// newest 100.
func (u *User) Procedures(ctx context.Context, job string) (*Procedures, error) {
	return call(ctx, u, post("procedures", body{"job": job}), parseProcedures)
}

// Rules is what the person taught their assistants, for a page where they look it over: those they
// said yes to, and those waiting for their answer. Not for a model to act on. Takes a key that
// writes.
func (u *User) Rules(ctx context.Context) (*Rules, error) {
	return call(ctx, u, post("rules", nil), parseRules)
}

// AnswerRuleOptions say more of a yes.
type AnswerRuleOptions struct {
	// Procedure, only with a yes, is the rule as the person reworded it, kept in these words
	// under the id the answer gives.
	Procedure *Procedure
}

// AnswerRule keeps the person's yes or no to one of Rules, by its id: keep, and every assistant is
// given it; not, and none is. A yes ends an earlier one for the same job: the answer's Replaced.
// The options may be left out; only the first is read. Send only what the person chose: on a
// person's own memory a key cannot say yes to words it sent itself. Takes a key that writes. An empty rule is an error matching
// [ErrInvalidArgument], before sending.
func (u *User) AnswerRule(ctx context.Context, rule string, keep bool, opts ...*AnswerRuleOptions) (*RuleAnswer, error) {
	if rule == "" {
		return nil, invalid("AnswerRule needs the id of a rule from Rules")
	}
	answer := body{"rule": rule, "keep": &keep}
	if len(opts) > 0 && opts[0] != nil && opts[0].Procedure != nil {
		answer["procedure"] = opts[0].Procedure
	}
	return call(ctx, u, post("rules/answer", answer), parseRuleAnswer)
}

// HistoryOptions narrow a history to one attribute.
type HistoryOptions struct {
	Attribute string
}

// History is every value a subject was stated to have, by attribute, oldest first.
func (u *User) History(ctx context.Context, subject string, opts *HistoryOptions) (*History, error) {
	return call(ctx, u, post("history", body{"subject": subject, "attribute": orZero(opts).Attribute}), parseHistory)
}

// Summary is this memory in brief: its items, their span, the connected sources and the known
// lines.
func (u *User) Summary(ctx context.Context) (*Summary, error) {
	return call(ctx, u, post("summary", nil), parseSummary)
}

// ProfileOptions say about how many tokens Text takes at most: 400 by default.
type ProfileOptions struct {
	MaxTokens int
}

// Profile is what is true about this person now, as Text for a system prompt, and the lines it
// holds. Free.
func (u *User) Profile(ctx context.Context, opts *ProfileOptions) (*Profile, error) {
	return call(ctx, u, post("profile", body{"max_tokens": orZero(opts).MaxTokens}), parseProfile)
}

// PageOptions ask for one page: Limit entries (0: the API's default), after Cursor (the Next of
// the page before; "" for the first).
type PageOptions struct {
	Limit  int
	Cursor string
}

// Facts is the facts memory learned, newest first, a page at a time.
func (u *User) Facts(ctx context.Context, opts *PageOptions) (*FactsPage, error) {
	o := orZero(opts)
	return call(ctx, u, post("facts", body{"limit": o.Limit, "cursor": o.Cursor}), parseFactsPage)
}

// IterFacts is every fact, across pages, limit to a page (0: the API's default).
func (u *User) IterFacts(ctx context.Context, limit int) *Iter[Fact] {
	return newIter(ctx, func(ctx context.Context, cursor string) ([]Fact, string, error) {
		page, err := u.Facts(ctx, &PageOptions{Limit: limit, Cursor: cursor})
		if err != nil {
			return nil, "", err
		}
		return page.Facts, page.Next, nil
	})
}

// OpenItemsOptions narrow the open items. Mine is the person's own (the API's default, when
// nil), or everyone's: alexein.Bool(false). WithinDays is only those from the last this many
// days; 0 is any age.
type OpenItemsOptions struct {
	Kind       []string
	Provider   string
	Place      string
	Mine       *bool
	WithinDays int
	Limit      int
}

// Bool is a pointer to b, for the options that tell false from unset.
func Bool(b bool) *bool { return &b }

// OpenItems is the issues and pull requests still open, and the asks nobody answered.
func (u *User) OpenItems(ctx context.Context, opts *OpenItemsOptions) (*OpenItems, error) {
	o := orZero(opts)
	return call(ctx, u, post("open_items", body{
		"kind": o.Kind, "provider": o.Provider, "place": o.Place, "mine": o.Mine,
		"within_days": o.WithinDays, "limit": o.Limit,
	}), parseOpenItems)
}

// Sources is what each connected app delivered to this memory.
func (u *User) Sources(ctx context.Context) (*Sources, error) {
	return call(ctx, u, post("sources", nil), parseSources)
}

// ItemsOptions ask for one page of items, the ones that match Filters.
type ItemsOptions struct {
	Limit   int
	Cursor  string
	Filters Filters
}

// Items is the items added, newest first, as they were given, a page at a time.
func (u *User) Items(ctx context.Context, opts *ItemsOptions) (*ItemsPage, error) {
	o := orZero(opts)
	return call(ctx, u, post("items", body{"limit": o.Limit, "cursor": o.Cursor, "filters": o.Filters}), parseItemsPage)
}

// IterItems is every item that matches filters (nil: every item), across pages, limit to a page
// (0: the API's default).
func (u *User) IterItems(ctx context.Context, limit int, filters Filters) *Iter[StoredItem] {
	return newIter(ctx, func(ctx context.Context, cursor string) ([]StoredItem, string, error) {
		page, err := u.Items(ctx, &ItemsOptions{Limit: limit, Cursor: cursor, Filters: filters})
		if err != nil {
			return nil, "", err
		}
		return page.Items, page.Next, nil
	})
}

// Item is one added item by its id, whole; nil, with no error, when memory holds none by that
// id.
func (u *User) Item(ctx context.Context, itemID string) (*StoredItem, error) {
	raw, err := u.send(ctx, post("item", body{"id": itemID}))
	if err != nil {
		return nil, err
	}
	f, _ := fieldsOf(raw)
	if (f.present("found") && !f.boolean("found")) || f.object("item") == nil {
		return nil, nil
	}
	item := parseStoredItem(f["item"])
	return &item, nil
}

// Status is how far each item has got: "queued", "stored", "processed" or "unknown".
func (u *User) Status(ctx context.Context, ids []string) (*Statuses, error) {
	return call(ctx, u, post("status", body{"items": ids}), parseStatuses)
}

// ForgetOptions name what to forget: items by id, sessions, and memories by ref (of facts or
// excerpts).
type ForgetOptions struct {
	Items    []string
	Sessions []string
	Refs     []string
}

// Forget erases these items, sessions and memories, with every copy and all learned from them.
// Naming nothing is an error matching [ErrInvalidArgument], before sending: it would erase
// nothing.
func (u *User) Forget(ctx context.Context, named ForgetOptions) (*Forgotten, error) {
	if len(named.Items) == 0 && len(named.Sessions) == 0 && len(named.Refs) == 0 {
		return nil, invalid("forget needs at least one of Items, Sessions or Refs")
	}
	return call(ctx, u, post("forget", body{
		"items": named.Items, "sessions": named.Sessions, "refs": named.Refs,
	}), parseForgotten)
}

// Correct retracts one fact for good, by its ref; a replacement ("" for none) is kept as a note.
func (u *User) Correct(ctx context.Context, ref, replacement string) (*Correction, error) {
	return call(ctx, u, post("correct", body{"ref": ref, "replacement": replacement}), parseCorrection)
}

// Verdict is how a search went: wrong, the answer missing from it, or fine.
type Verdict string

const (
	VerdictWrong   Verdict = "wrong"
	VerdictMissing Verdict = "missing"
	VerdictOK      Verdict = "ok"
)

// FeedbackOptions carry what was true, or what was missing.
type FeedbackOptions struct {
	Note string
}

// Feedback says how a search went, by its SearchID, and optionally what was true, so memory
// answers questions like it better. Kept as a note of this memory. Takes a key that writes. An
// empty searchID (a search that failed open has none) is an error matching
// [ErrInvalidArgument], before sending.
func (u *User) Feedback(ctx context.Context, searchID string, verdict Verdict, opts *FeedbackOptions) (*Feedback, error) {
	if searchID == "" {
		return nil, invalid("feedback needs the SearchID a search answered with")
	}
	return call(ctx, u, post("feedback", body{
		"search_id": searchID, "verdict": string(verdict), "note": orZero(opts).Note,
	}), parseFeedback)
}

// Refresh asks memory to bring what it has gathered of this app user up to date soon - after a
// large import, say. Once an hour per app user. Takes a key that writes.
func (u *User) Refresh(ctx context.Context) (*Refreshed, error) {
	return call(ctx, u, post("refresh", nil), parseRefreshed)
}

// Versions is every version of one added item, oldest first. Takes a key that writes.
func (u *User) Versions(ctx context.Context, itemID string) (*Versions, error) {
	return call(ctx, u, post("versions", body{"id": itemID}), parseVersions)
}

// Export is everything memory holds for this app user, a page at a time.
func (u *User) Export(ctx context.Context, opts *PageOptions) (*ExportPage, error) {
	o := orZero(opts)
	return call(ctx, u, post("export", body{"limit": o.Limit, "cursor": o.Cursor}), parseExportPage)
}

// IterExport is every export record, across pages, limit to a page (0: the API's default).
func (u *User) IterExport(ctx context.Context, limit int) *Iter[ExportRecord] {
	return newIter(ctx, func(ctx context.Context, cursor string) ([]ExportRecord, string, error) {
		page, err := u.Export(ctx, &PageOptions{Limit: limit, Cursor: cursor})
		if err != nil {
			return nil, "", err
		}
		return page.Records, page.Next, nil
	})
}

// Delete erases this app user whole: every item, fact and version. Not undone.
func (u *User) Delete(ctx context.Context) (*Deleted, error) {
	return call(ctx, u, post("users/delete", nil), parseDeleted)
}
