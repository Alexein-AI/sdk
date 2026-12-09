// Package alexein is the Go client for Alexein: long-term memory for your app users, behind one
// API key.
//
//	client, err := alexein.New() // ALEXEIN_API_KEY from the environment
//	if err != nil {
//		return err
//	}
//	dana, err := client.User("dana") // your own id for one of your app users
//	if err != nil {
//		return err
//	}
//	_, err = dana.Add(ctx, "I moved to Lisbon for the job at Acme.", &alexein.AddOptions{
//		ID:     "move",
//		Author: &alexein.Author{Name: "Dana", Self: true},
//		Wait:   true,
//	})
//	result, err := dana.Search(ctx, "Where does Dana live?", nil)
//	fmt.Println(result.Context())
//
// It is the same client as the Python (alexein) and TypeScript (@alexein/sdk) ones: the same
// methods, the same results, the same errors, in Go's terms. Every call takes a
// [context.Context] first; options left at their zero value are not sent, so the API's defaults
// apply. Every result keeps the JSON the API sent as Raw, so a field the API adds later is never
// out of reach.
//
// The errors are types to match with [errors.As]: every error from a request is an
// [*AlexeinError] (or a type that unwraps to one, such as [*NotFoundError]); a mistake in the
// arguments, caught before any request, matches [ErrInvalidArgument] with [errors.Is].
package alexein

// Version is this package's version. Its major and minor are the API's it speaks.
const Version = "0.3.0"
