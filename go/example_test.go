package alexein_test

import (
	"context"
	"errors"
	"fmt"
	"log"
	"time"

	alexein "github.com/Alexein-AI/sdk/go"
)

func Example() {
	ctx := context.Background()
	client, err := alexein.New() // reads ALEXEIN_API_KEY
	if err != nil {
		log.Fatal(err)
	}
	dana, err := client.User("dana") // your own id for one of your app users
	if err != nil {
		log.Fatal(err)
	}
	_, err = dana.Add(ctx, "I moved to Lisbon for the job at Acme.", &alexein.AddOptions{
		ID:     "move", // sent again, it edits this item, never copies it
		Role:   "user",
		Author: &alexein.Author{Name: "Dana", Self: true}, // Dana's own words, and her name
		Wait:   true,                                      // searchable once it returns
	})
	if err != nil {
		log.Fatal(err)
	}
	result, err := dana.Search(ctx, "Where does Dana live?", nil)
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(result.Context())
}

func ExampleUser_IterFacts() {
	client, _ := alexein.New()
	dana, _ := client.User("dana")
	facts := dana.IterFacts(context.Background(), 0)
	for facts.Next() {
		fmt.Println(facts.Value().Text)
	}
	if err := facts.Err(); err != nil {
		log.Fatal(err)
	}
}

func ExampleNotFoundError() {
	client, _ := alexein.New()
	dana, _ := client.User("dana")
	_, err := dana.History(context.Background(), "Dana", nil)
	var notFound *alexein.NotFoundError
	switch {
	case errors.As(err, &notFound):
		fmt.Println("nothing has been remembered for this user yet")
	case err != nil:
		log.Fatal(err)
	}
}

func ExampleWithFailOpen() {
	client, _ := alexein.New(alexein.WithFailOpen(true), alexein.WithTimeout(5*time.Second))
	dana, _ := client.User("dana")
	result, err := dana.Search(context.Background(), "What does Dana eat?", nil)
	if err != nil {
		log.Fatal(err) // a mistake: a wrong key or request. An outage answers Failed instead.
	}
	if result.Failed {
		fmt.Println("memory is unavailable; carry on without it")
	}
}
