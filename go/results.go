package alexein

import "encoding/json"

// What the routes other than search answer. Each result keeps the JSON the API sent as Raw; a
// string the API left out or sent as null is "".

// Value is one value a subject was stated to have, and since when. Negated is true when it was
// stated not to hold.
type Value struct {
	Attribute string
	Value     string
	Since     string
	Negated   bool
	Raw       json.RawMessage
}

func parseValue(raw json.RawMessage) Value {
	f, _ := fieldsOf(raw)
	return Value{
		Attribute: f.text("attribute"), Value: f.text("value"), Since: f.text("since"),
		Negated: f.boolean("negated"), Raw: rawOf(raw),
	}
}

// History is every value a subject was stated to have, by attribute, oldest first. Suggestions
// names subjects close to one memory does not know, and is nil otherwise.
type History struct {
	Subject     string
	Values      []Value
	Suggestions []string
	Raw         json.RawMessage
}

func parseHistory(raw json.RawMessage) *History {
	f, _ := fieldsOf(raw)
	return &History{
		Subject: f.text("subject"), Values: each(f, "values", parseValue),
		Suggestions: f.maybeStrings("suggestions"), Raw: rawOf(raw),
	}
}

// Source is what one connected app delivered through one connection: Items, how many items,
// Ended, how many of them ended, and Newest, when the newest happened.
type Source struct {
	Provider   string
	Source     string
	Connection string
	Items      int
	Ended      int
	Newest     string
	Raw        json.RawMessage
}

func parseSource(raw json.RawMessage) Source {
	f, _ := fieldsOf(raw)
	return Source{
		Provider: f.text("provider"), Source: f.text("source"), Connection: f.text("connection"),
		Items: f.count("items"), Ended: f.count("ended"), Newest: f.text("newest"), Raw: rawOf(raw),
	}
}

// Sources is what each connected app delivered to this memory.
type Sources struct {
	Sources []Source
	Raw     json.RawMessage
}

func parseSources(raw json.RawMessage) *Sources {
	f, _ := fieldsOf(raw)
	return &Sources{Sources: each(f, "sources", parseSource), Raw: rawOf(raw)}
}

// Summary is this memory in brief: how many items, the span they cover, the connected sources,
// and the known lines - what memory takes to be true now.
type Summary struct {
	Items   int
	First   string
	Last    string
	Sources []Source
	Known   []string
	Raw     json.RawMessage
}

func parseSummary(raw json.RawMessage) *Summary {
	f, _ := fieldsOf(raw)
	return &Summary{
		Items: f.count("items"), First: f.text("first"), Last: f.text("last"),
		Sources: each(f, "sources", parseSource), Known: f.strings("known"), Raw: rawOf(raw),
	}
}

// Profile is what is true about this person now, in brief: Text to put in a system prompt as it
// is, and Lines, the known lines it holds, in its order. Updating while memory is still reading
// what was lately added, forgotten or corrected.
type Profile struct {
	Text     string
	Lines    []Known
	Updating bool
	Raw      json.RawMessage
}

func parseProfile(raw json.RawMessage) *Profile {
	f, _ := fieldsOf(raw)
	return &Profile{
		Text: f.text("text"), Lines: each(f, "lines", parseKnown), Updating: f.boolean("updating"),
		Raw: rawOf(raw),
	}
}

// OpenItem is an issue or pull request still open.
type OpenItem struct {
	Ref     string
	Text    string
	Date    string
	AddedAt string
	AgeDays *int
	Raw     json.RawMessage
}

// FollowUp is an open ask nobody answered.
type FollowUp struct {
	Title   string
	Who     string
	Date    string
	AgeDays *int
	Raw     json.RawMessage
}

// OpenItems are the issues and pull requests still open, and the asks nobody answered.
type OpenItems struct {
	Items     []OpenItem
	FollowUps []FollowUp
	Raw       json.RawMessage
}

func parseOpenItems(raw json.RawMessage) *OpenItems {
	f, _ := fieldsOf(raw)
	return &OpenItems{
		Items: each(f, "items", func(raw json.RawMessage) OpenItem {
			i, _ := fieldsOf(raw)
			return OpenItem{
				Ref: i.text("ref"), Text: i.text("text"), Date: i.text("date"),
				AddedAt: i.text("added_at"), AgeDays: i.maybeCount("age_days"), Raw: rawOf(raw),
			}
		}),
		FollowUps: each(f, "follow_ups", func(raw json.RawMessage) FollowUp {
			u, _ := fieldsOf(raw)
			return FollowUp{
				Title: u.text("title"), Who: u.text("who"), Date: u.text("date"),
				AgeDays: u.maybeCount("age_days"), Raw: rawOf(raw),
			}
		}),
		Raw: rawOf(raw),
	}
}

// FactsPage is a page of the facts memory learned, newest first. Next is the cursor of the page
// after, "" on the last.
type FactsPage struct {
	Facts []Fact
	Next  string
	Raw   json.RawMessage
}

func parseFactsPage(raw json.RawMessage) *FactsPage {
	f, _ := fieldsOf(raw)
	return &FactsPage{Facts: each(f, "facts", parseFact), Next: f.text("next"), Raw: rawOf(raw)}
}

// StoredItem is an item as Add was given it, and whether it is searchable yet: Status is
// "queued" while it waits to be stored, then "stored". Author is set when the item's author was
// given as an object, AuthorText when as a string.
type StoredItem struct {
	ID         string
	Kind       string
	Text       string
	Title      string
	At         string
	Author     *Author
	AuthorText string
	Role       string
	Session    string
	// About is nil when the item has none.
	About    []string
	Metadata map[string]any
	Expires  string
	Status   string
	Raw      json.RawMessage
}

func parseStoredItem(raw json.RawMessage) StoredItem {
	f, _ := fieldsOf(raw)
	item := StoredItem{
		ID: f.text("id"), Kind: f.text("kind"), Text: f.text("text"), Title: f.text("title"),
		At: f.text("at"), Role: f.text("role"), Session: f.text("session"),
		About: f.maybeStrings("about"), Expires: f.text("expires"), Status: f.text("status"),
		Raw: rawOf(raw),
	}
	if f.isString("author") {
		item.AuthorText = f.text("author")
	} else if author := f.object("author"); author != nil {
		a, _ := fieldsOf(author)
		item.Author = &Author{
			ID: a.text("id"), Name: a.text("name"), Email: a.text("email"),
			Handle: a.text("handle"), Self: a.boolean("self"),
		}
	}
	if metadata := f.object("metadata"); metadata != nil {
		_ = json.Unmarshal(metadata, &item.Metadata)
	}
	return item
}

// ItemsPage is a page of the items added, newest first.
type ItemsPage struct {
	Items []StoredItem
	Next  string
	Raw   json.RawMessage
}

func parseItemsPage(raw json.RawMessage) *ItemsPage {
	f, _ := fieldsOf(raw)
	return &ItemsPage{Items: each(f, "items", parseStoredItem), Next: f.text("next"), Raw: rawOf(raw)}
}

// AppUser is an app user of the key's project with memory. User is the id client.User takes;
// LastWrite is when memory last took something for them, "" when unknown.
type AppUser struct {
	User      string
	Items     int
	Facts     int
	LastWrite string
	Raw       json.RawMessage
}

// UsersPage is a page of the app users with memory, in id order.
type UsersPage struct {
	Users []AppUser
	Next  string
	Raw   json.RawMessage
}

func parseUsersPage(raw json.RawMessage) *UsersPage {
	f, _ := fieldsOf(raw)
	return &UsersPage{
		Users: each(f, "users", func(raw json.RawMessage) AppUser {
			u, _ := fieldsOf(raw)
			return AppUser{
				User: u.text("user"), Items: u.count("items"), Facts: u.count("facts"),
				LastWrite: u.text("last_write"), Raw: rawOf(raw),
			}
		}),
		Next: f.text("next"),
		Raw:  rawOf(raw),
	}
}

// ExportRecord is one record of an export: Type is "item", "version", "event" or "fact", and the
// rest of its fields, that record's own, are in Raw.
type ExportRecord struct {
	Type string
	Raw  json.RawMessage
}

// ExportPage is a page of everything memory holds for an app user. Withheld names what a read
// key went without ("version"). The API answers the page under "entries" ("records" before
// 2026-11-30); either is read, into Records.
type ExportPage struct {
	User       string
	ExportedAt string
	Records    []ExportRecord
	Next       string
	Withheld   []string
	Raw        json.RawMessage
}

func parseExportPage(raw json.RawMessage) *ExportPage {
	f, _ := fieldsOf(raw)
	key := "records"
	if _, ok := f["entries"]; ok {
		key = "entries"
	}
	return &ExportPage{
		User: f.text("user"), ExportedAt: f.text("exported_at"),
		Records: each(f, key, func(raw json.RawMessage) ExportRecord {
			r, _ := fieldsOf(raw)
			return ExportRecord{Type: r.text("type"), Raw: rawOf(raw)}
		}),
		Next: f.text("next"), Withheld: f.strings("withheld"), Raw: rawOf(raw),
	}
}

// Me is what the API key is. Kind is "key" for an API key; Writes says whether it may add,
// forget and correct, or only read; CreatedBy is who made it, an email, "" when unknown; Space is
// "project" for a project's key, "personal" for a member's personal space.
type Me struct {
	Kind        string
	Org         string
	Project     string
	KeyID       string
	Writes      bool
	Label       string
	CreatedBy   string
	OrgName     string
	ProjectName string
	Space       string
	Raw         json.RawMessage
}

func parseMe(raw json.RawMessage) *Me {
	f, _ := fieldsOf(raw)
	return &Me{
		Kind: f.text("kind"), Org: f.text("org"), Project: f.text("project"),
		KeyID: f.text("key_id"), Writes: f.boolean("writes"), Label: f.text("label"),
		CreatedBy: f.text("created_by"), OrgName: f.text("org_name"),
		ProjectName: f.text("project_name"), Space: f.text("space"), Raw: rawOf(raw),
	}
}

// AddedItem is one item of an add: Status is "stored" (searchable) or "queued" (searchable in a
// moment). With Redact, Redacted is how many of each kind were replaced ({"PHONE": 1}); nil when
// none. Procedure is "waiting" on an item sent with one, until the person answers it; Rule is then
// the id Rules lists it under, for AnswerRule, and Review, only in a person's own memory, a link
// that opens it in the Alexein app for them to answer. All "" otherwise.
type AddedItem struct {
	ID        string
	Status    string
	Redacted  map[string]int
	Procedure string
	Rule      string
	Review    string
	Raw       json.RawMessage
}

// AddResult is an add's answer. Waiting is how many items are not searchable yet; zero once they
// are. Failed is true when a fail-open client could not reach memory, and nothing more was
// saved: Items then holds what the batches before it saved, if any.
type AddResult struct {
	Items   []AddedItem
	Waiting int
	Failed  bool
	Raw     json.RawMessage
}

// IDs is each item's id, in order.
func (r *AddResult) IDs() []string {
	ids := make([]string, len(r.Items))
	for i, item := range r.Items {
		ids[i] = item.ID
	}
	return ids
}

func parseAddResult(raw json.RawMessage) *AddResult {
	f, _ := fieldsOf(raw)
	return &AddResult{
		Items: each(f, "items", func(raw json.RawMessage) AddedItem {
			i, _ := fieldsOf(raw)
			item := AddedItem{ID: i.text("id"), Status: i.text("status"), Procedure: i.text("procedure"),
				Rule: i.text("rule"), Review: i.text("review"), Raw: rawOf(raw)}
			if redacted := i.object("redacted"); redacted != nil {
				r, _ := fieldsOf(redacted)
				item.Redacted = map[string]int{}
				for kind := range r {
					item.Redacted[kind] = r.count(kind)
				}
			}
			return item
		}),
		Waiting: f.count("waiting"),
		Raw:     rawOf(raw),
	}
}

// mergedAdd is the batches' answers as one, in the API's own shape.
func mergedAdd(results []*AddResult, failed bool) *AddResult {
	if len(results) == 1 && !failed {
		return results[0]
	}
	merged := &AddResult{Items: []AddedItem{}, Failed: failed, Raw: emptyObject}
	raws := []json.RawMessage{}
	for _, r := range results {
		merged.Items = append(merged.Items, r.Items...)
		merged.Waiting += r.Waiting
		for _, item := range r.Items {
			raws = append(raws, item.Raw)
		}
	}
	if len(results) > 0 {
		merged.Raw, _ = json.Marshal(map[string]any{"items": raws, "waiting": merged.Waiting})
	}
	return merged
}

// ItemStatus is how far one item has got: "queued", "stored", "processed" or "unknown". Reason
// is "" unless something holds it back; then what does, in words.
type ItemStatus struct {
	ID     string
	Status string
	Reason string
	Raw    json.RawMessage
}

// Statuses is how far each item has got.
type Statuses struct {
	Items []ItemStatus
	Raw   json.RawMessage
}

// ByID is each id's status.
func (s *Statuses) ByID() map[string]string {
	out := make(map[string]string, len(s.Items))
	for _, item := range s.Items {
		out[item.ID] = item.Status
	}
	return out
}

func parseStatuses(raw json.RawMessage) *Statuses {
	f, _ := fieldsOf(raw)
	return &Statuses{
		Items: each(f, "items", func(raw json.RawMessage) ItemStatus {
			i, _ := fieldsOf(raw)
			return ItemStatus{ID: i.text("id"), Status: i.text("status"), Reason: i.text("reason"), Raw: rawOf(raw)}
		}),
		Raw: rawOf(raw),
	}
}

// Erased is what a forget erased: the items, the facts learned from them, the versions an edit
// kept, the copies still on their way in; and Relearning, the facts of other items that stay,
// taken to be learned again from what is left.
type Erased struct {
	Items      int
	Facts      int
	Versions   int
	Waiting    int
	Relearning int
}

// Forgotten is a forget's receipt. Complete is false when some copies on their way in could not
// be checked: ask again.
type Forgotten struct {
	Erased   Erased
	Complete bool
	Raw      json.RawMessage
}

func parseForgotten(raw json.RawMessage) *Forgotten {
	f, _ := fieldsOf(raw)
	e, _ := fieldsOf(f["erased"])
	return &Forgotten{
		Erased: Erased{
			Items: e.count("items"), Facts: e.count("facts"), Versions: e.count("versions"),
			Waiting: e.count("waiting"), Relearning: e.count("relearning"),
		},
		Complete: f.boolean("complete"),
		Raw:      rawOf(raw),
	}
}

// Correction is the fact retracted (its ref), its text, and the id of the note holding what is
// true instead.
type Correction struct {
	Retracted   string
	Text        string
	Replacement string
	Raw         json.RawMessage
}

func parseCorrection(raw json.RawMessage) *Correction {
	f, _ := fieldsOf(raw)
	return &Correction{
		Retracted: f.text("retracted"), Text: f.text("text"), Replacement: f.text("replacement"),
		Raw: rawOf(raw),
	}
}

// VersionEntry is one line of an item's history: a "version" (At, its number and the item as it
// was held) or, once it went, "gone" (At and Why: "forgotten" or "expired").
type VersionEntry struct {
	Event   string
	At      string
	Version *int
	// Item is the item as it was held, or nil.
	Item json.RawMessage
	Why  string
	Raw  json.RawMessage
}

// Versions is every version of one added item, oldest first. State is "live", "expired",
// "forgotten" or "unknown".
type Versions struct {
	ID      string
	State   string
	History []VersionEntry
	Raw     json.RawMessage
}

func parseVersions(raw json.RawMessage) *Versions {
	f, _ := fieldsOf(raw)
	return &Versions{
		ID: f.text("id"), State: f.text("state"),
		History: each(f, "history", func(raw json.RawMessage) VersionEntry {
			h, _ := fieldsOf(raw)
			return VersionEntry{
				Event: h.text("event"), At: h.text("at"), Version: h.maybeCount("version"),
				Item: h.object("item"), Why: h.text("why"), Raw: rawOf(raw),
			}
		}),
		Raw: rawOf(raw),
	}
}

// Deleted is an app user erased whole.
type Deleted struct {
	User    string
	Deleted bool
	Raw     json.RawMessage
}

func parseDeleted(raw json.RawMessage) *Deleted {
	f, _ := fieldsOf(raw)
	return &Deleted{User: f.text("user"), Deleted: f.boolean("deleted"), Raw: rawOf(raw)}
}

// Feedback is feedback on one search, kept as a note of this app user's memory: the search id
// and verdict as sent, and the note's Status, "queued" or "stored" as an add answers it.
type Feedback struct {
	SearchID string
	Verdict  string
	Status   string
	Raw      json.RawMessage
}

func parseFeedback(raw json.RawMessage) *Feedback {
	f, _ := fieldsOf(raw)
	return &Feedback{
		SearchID: f.text("search_id"), Verdict: f.text("verdict"), Status: f.text("status"),
		Raw: rawOf(raw),
	}
}

// Refreshed is a refresh asked for: Status "queued", or "already_queued" when one was already
// waiting or under way.
type Refreshed struct {
	Status string
	Raw    json.RawMessage
}

func parseRefreshed(raw json.RawMessage) *Refreshed {
	f, _ := fieldsOf(raw)
	return &Refreshed{Status: f.text("status"), Raw: rawOf(raw)}
}
