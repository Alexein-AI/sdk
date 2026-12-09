package alexein

import "context"

// Iter walks every entry of a paged list, page after page, following each page's Next until it
// is "":
//
//	it := dana.IterFacts(ctx, 0)
//	for it.Next() {
//		fmt.Println(it.Value().Text)
//	}
//	if err := it.Err(); err != nil {
//		return err
//	}
type Iter[T any] struct {
	ctx     context.Context
	page    func(ctx context.Context, cursor string) ([]T, string, error)
	pending []T
	current T
	cursor  string
	started bool
	err     error
}

func newIter[T any](ctx context.Context, page func(context.Context, string) ([]T, string, error)) *Iter[T] {
	return &Iter[T]{ctx: ctx, page: page}
}

// Next moves to the next entry, asking for the page after when this one is done. False once
// there are no more, or a page failed: then see Err.
func (it *Iter[T]) Next() bool {
	for len(it.pending) == 0 {
		if it.err != nil || (it.started && it.cursor == "") {
			return false
		}
		entries, next, err := it.page(it.ctx, it.cursor)
		it.started = true
		if err != nil {
			it.err = err
			return false
		}
		it.pending, it.cursor = entries, next
	}
	it.current, it.pending = it.pending[0], it.pending[1:]
	return true
}

// Value is the entry Next moved to.
func (it *Iter[T]) Value() T { return it.current }

// Err is the error a page ended in, or nil.
func (it *Iter[T]) Err() error { return it.err }
