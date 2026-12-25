# Routes for notes the user already has

When the card creator has a word that already has a note in Anki, Migaku tells the user. `POST /anki-find-notes` finds the notes, and `POST /anki-open-notes` shows them in Anki.

Migaku's core decides which notes match a word: it sends an Anki search and checks the fields of the notes it finds, so the rule can change without an add-on update. Add-ons without a route answer it with 404 or 405. For `/anki-find-notes`, a client treats that as "no notes to show".

## Finding notes

```json
{ "search": "mid:1765000000009 \"Target Word:re:(?i)^...$\"", "limit": 20 }
```

- `search` is any search Anki's own search bar takes. An empty one would find every note, so it is refused.
- `limit` runs from 1 to 100, and is 20 when left out.
- A request over 64 KB answers 413 `too_large` with `maxBytes`. With a `Content-Length` it is refused before the body is read.

```json
{
  "notes": [
    {
      "noteId": 1700000004000,
      "noteTypeId": 1765000000009,
      "modified": 1765000000000,
      "decks": [{ "id": 1700000000001, "name": "Japanese::Mined" }],
      "fields": [{ "name": "Sentence", "html": "学ぶのが好き" }, { "name": "Target Word", "html": "<b>学ぶ</b>" }]
    }
  ]
}
```

- Notes come most recently changed first, at most `limit` of them. `modified` is the note's change time in milliseconds.
- `decks` lists the decks the note's cards are in, in the order of its cards, each once. A card in a filtered deck counts toward its home deck, and a deck the collection no longer has is left out.
- `fields` holds every field of the note, in its note type's order, as Anki stores it.
- A search Anki cannot read answers 400 `{"error": "invalid_search", "message": "<Anki's reason>"}`. Anything else wrong with the request answers 400 `invalid_request` with `part` naming the piece.
- Any other failure to read the collection answers 500 `read_failed`, and Anki busy or closed answers 503 as for the other routes.

## Opening notes

```json
{ "noteIds": [1700000004000, 1700000005000] }
```

```json
{ "missing": [1700000005000] }
```

- Anki's Browse window opens, or comes to the front, searched to the notes of `noteIds`, so the user can read and edit them there.
- `noteIds` takes 1 to 100 whole ids, as many as `/anki-find-notes` answers at most. Any other `noteIds` answers 400 `invalid_request`, and a request over 50 MB answers 413 `too_large`.
- `missing` lists the notes deleted since they were found, which the search leaves out. When none is left, the route answers 410 `note_missing` and opens nothing.
- Any other failure answers 500 `open_failed`. The window may be open already then, for example when another add-on fails as it opens. Anki busy or closed answers 503 as for the other routes.
- Add-ons before 1.0.0 answer 404 or 405, so a client shows the action only for 1.0.0 and later.
