# Routes for word status from Anki reviews

Migaku marks words as learning or known from the user's Anki reviews. The add-on returns the data, and the rule that sets word status lives in migaku-core. These routes are what the browser extension and Migaku Memory call on desktop. They read the collection on Anki's main thread, and older add-ons answer them with 404, which a client reports as "update the add-on". Every add-on response carries the add-on's version in the `X-Migaku-Addon-Version` header, exposed to browser clients through `Access-Control-Expose-Headers`, so a client can tell which add-on it is talking to. Beside it, `X-Migaku-Anki-Version` carries the version of Anki, `X-Migaku-Anki-Tested` whether the add-on is tested with that version, and `X-Migaku-Anki-Tested-From` and `X-Migaku-Anki-Tested-Until` the first and last versions it is tested with, as Anki names its releases, such as `26.09.5`, so a client can name the range in the user's language. The version is a header rather than a body key because older clients decode the bodies of the existing routes strictly and fail on a key they do not know.

## Listing decks, note types and fields

`GET /anki-decks` answers:

```json
{
  "decks": [
    {
      "id": 1700000000001,
      "name": "Japanese::Core 2k",
      "cardCount": 2000,
      "noteTypeCounts": [{ "id": 1700000000100, "cardCount": 2000 }]
    }
  ],
  "noteTypes": [
    {
      "id": 1700000000100,
      "name": "Migaku Japanese",
      "fields": [{ "ord": 0, "name": "Sentence" }, { "ord": 1, "name": "Target Word" }]
    }
  ],
  "defaultDeckId": 1700000000001,
  "defaultNoteTypeId": 1700000000100
}
```

- Only decks that hold cards are listed, sorted by name.
- `cardCount` counts cards directly in the deck, not in its subdecks.
- A card sitting in a filtered deck counts toward its home deck.
- Each note type appears once at the top level, with its fields in Anki's order. `noteTypeCounts` is largest first.
- `defaultDeckId` and `defaultNoteTypeId` are where the add-on would put the next Migaku card: the deck and note type its Add window keeps. The add-on fills them from whatever Anki used last until the user chooses, so it answers both as `null` unless they point at the user's Migaku cards:
  - the note type is a Migaku one, whose name starts with `Migaku` or which has the fields only Migaku's layout uses, so a renamed copy counts;
  - a note can still be added to the deck, which a deleted or filtered deck cannot;
  - the deck is not the Default deck while that holds no cards. After the user deletes their Migaku deck, the add-on falls back to Default at the next start, and most collections keep it empty.
- Both ids name a deck and a note type in the `?all=true` listing, the one a card creator asks for. Without it the listing can leave out the deck, if it holds no cards, or the note type, if it has no notes.
- An id in the add-on's config beyond Anki's 64-bit range, which only editing the config by hand can put there, fails the whole listing.
- With `?all=true`, for choosing where a new card goes, the listing also has every other deck a note can be added to, with `cardCount` 0 and no `noteTypeCounts`, and every note type. Filtered decks are never listed, since they hold no notes of their own.
- With `?tag=Migaku::language::ja`, each deck also has `taggedCardCount`: how many of its cards are from Migaku's own notes that carry this tag, 0 included. They are the cards a [pick without a `deckId`](#reading-reviewed-cards) naming the tag covers, for every note type together, a card in a filtered deck counted in its home deck. An add-on that does not know the parameter leaves `taggedCardCount` out.

## Reading reviewed cards

`POST /anki-reviewed-cards`, first page of a first run:

```json
{
  "since": 0,
  "until": 1764720000000,
  "afterUsn": 0,
  "picks": [{ "deckId": 1700000000001, "noteTypeId": 1700000000100, "fieldNames": ["Target Word"] }],
  "limit": 2000
}
```

`afterUsn`, `untilUsn`, `afterCardId` and `limit` are optional. `afterUsn` defaults to 0. `limit` defaults to 2000 and goes up to 5000; a request takes 1 to 500 picks.

```json
{
  "cards": [
    {
      "cardId": 1700000005000,
      "noteId": 1700000004000,
      "deckId": 1700000000001,
      "noteTypeId": 1700000000100,
      "picks": [0],
      "type": "REVIEW",
      "intervalDays": 21,
      "stability": 18.4,
      "lastReviewedAt": 1765936923000,
      "fields": { "Target Word": "<b>食べる</b>" }
    }
  ],
  "nextAfterCardId": null,
  "untilUsn": 412,
  "schemaModified": 1760000000000,
  "missingPicks": [],
  "missingFields": []
}
```

- A pick with a `deckId` matches cards by deck (or home deck) and note type. Subdecks are not included.
- A pick without a `deckId` matches Migaku's own notes of its note type in every deck, those with a `Migaku::card::<cardId>` tag whose id is all digits. Notes made by add-ons before 1.0, and notes the user already had that Migaku only filled, carry no such tag.
- A pick can name `tags`, such as `"tags": ["Migaku::language::ja"]`, and then matches only notes that carry all of them. They are whole tags. The letters a to z match in either case, and every other character has to be the same.
- A card that belongs to several picks is returned once, with the picked fields of all of them. `picks` holds the places of those picks in the request's list, counted from 0.
- `deckId` is the card's deck, or its home deck while it sits in a filtered one.
- `type` is the card's own type: `NEW`, `LEARNING`, `REVIEW` or `RELEARNING`. A card reset to new comes back as `NEW`.
- `intervalDays` is the interval as Anki stores it: 0 while learning, days in review and relearning.
- `stability` is FSRS stability in days while FSRS is on in the collection. It is null when FSRS is off, even if the card still holds old FSRS data, and on Anki versions without FSRS.
- `lastReviewedAt` is when the user last answered the card on any device, in milliseconds. It can be later than the run's window, since the card is returned as it is now. Set Due Date, Forget and FSRS rescheduling don't change it.
- `fields` holds the raw field HTML for the picked field names; Migaku does the parsing.
- A pick whose deck is gone or filtered, or whose note type is gone, is listed in `missingPicks` with the `deckId`, `noteTypeId` and `tags` from the request. A picked field the note type no longer has is listed in `missingFields`. Each is listed once.
- Pages are ordered by card id. `nextAfterCardId` is the last card id when the page is full, otherwise null; send it as `afterCardId` for the next page.
- A request that cannot be read answers 400 with `{"error": "invalid_request", "part": "<the part>"}`, such as `limit` or `picks[0].fieldNames`.
- None of these routes waits on Anki. While Anki syncs with AnkiWeb, each answers at once with 503, `{"error": "anki_busy"}` and `Retry-After: 10`, because a read during a sync would freeze Anki until the sync ends. With no collection open, or its database closed during a full sync, they answer 503 with `{"error": "collection_closed"}` and the same header. The client words the code for the user if it lasts, and tries again after the given seconds.

## How the window works

A card is returned when the user answered it inside the run's window: Anki's review log has a learning, review, relearning or filtered entry for it. Set Due Date, Forget and FSRS rescheduling also write to that log, and a card with only those entries in the window is left out, because its new interval can be long without the user having studied the word. A card answered in the window is returned as it is now, so an interval the user set after the answer counts.

Review time alone is not enough: a phone review made at 10:00 that syncs into the desktop at 12:00 would be missed by a run at 11:00 and by every run after it. So the window has two cursors:

- **Reviews made on this computer** are found by review time: `since < review time <= until`, in milliseconds. Until they sync they carry a sync number of -1.
- **Reviews from other devices** arrive through AnkiWeb with any review time, but keep the sync number (usn) of the sync that uploaded them, which is at or above this computer's at that point. They are found by `afterUsn <= usn < untilUsn`.

A run uses them like this:

1. First run: `since` 0, `afterUsn` 0, `until` now, no `untilUsn`.
2. `untilUsn` defaults to the collection's current sync number, and every response returns the value it used. Send it back unchanged on the run's later pages.
3. When the run finishes, store `until` as the next run's `since` and `untilUsn` as the next run's `afterUsn`.
4. A pick the user adds is read once on its own from the beginning, with `since` 0 and `afterUsn` 0, before it joins the stored cursors. Otherwise every review made before it was picked is never read.
5. `schemaModified` is the collection's schema time. A full sync changes it: an upload renumbers unsynced reviews to 0, and a download replaces the collection. When it changes, start again from `since` 0 and `afterUsn` 0. Cards are then read a second time, with the same `lastReviewedAt` unless they were answered since, so the client can tell a new answer from one it knows.

The restart relies on a full upload setting a new schema time, which current Anki does. For Anki 2.1.49 and older this was not confirmed.

## Days studied in Anki

`POST /anki-review-days` answers when the user studied the cards in their picks, for Migaku's calendar. It finds reviews with the same two cursors as the reviewed-cards route. A client keeps a set of cursors for each route, so a run of one that fails or meets a newer sync never moves the other's:

```json
{
  "since": 1765000000000,
  "until": 1766000000000,
  "afterUsn": 120,
  "picks": [{ "deckId": 1700000000001, "noteTypeId": 1700000000100 }]
}
```

```json
{ "quarterHours": [1765936800000, 1765937700000], "untilUsn": 131, "schemaModified": 1764000000000, "missingPicks": [] }
```

- A review counts when Anki logged it for a card in one of the picks, which work as in the reviewed-cards route: one made on this computer with `since < review time <= until`, in milliseconds, or one synced in from another device with `afterUsn <= usn < untilUsn`. `afterUsn` defaults to 0, and `untilUsn` to the collection's sync number, which the answer returns. A run uses the cursors as described under [How the window works](#how-the-window-works), and starts again when `schemaModified` changes. A pick's `fieldNames`, if sent, is ignored.
- Answers while learning, reviewing, relearning and in filtered decks count, and so does Grade Now in Anki's browser, which writes ordinary answers. Set Due Date, Forget and rescheduling do not.
- `quarterHours` holds, oldest first, the start of each quarter hour of real time with at least one such review, in milliseconds. The add-on answers times rather than dates so Migaku turns them into its own days with its own time zone rules, in one place. Every UTC offset in use since 2000 is a whole number of quarter hours, so a quarter hour falls on one date in any time zone, apart from a few past clock changes at one minute after midnight.
- A card counts under the deck and note type it has now. Anki keeps the reviews of a deleted card, but the route no longer counts them, so a later answer leaves out the quarter hours whose only reviews were of cards since deleted. A client keeps the days it already recorded.
- A pick whose deck is gone or filtered, or whose note type is gone, is listed in `missingPicks` as in the reviewed-cards route.
- A request that cannot be read answers 400 with `{"error": "invalid_request", "part": "<the part>"}`, such as `picks` or `picks[0].deckId`. While Anki syncs or has no collection open, it answers 503 like the other routes here.
- Reading every review of a large collection, `since` 0 on years of reviews, holds Anki for about a second when the picks name decks and one tag, measured with 60,000 cards and 800,000 reviews. Later runs read only the reviews in their window.
- Reviews an import brings in on this computer, as Anki's "Import any learning progress" does, keep their old review times and are found once they sync.
