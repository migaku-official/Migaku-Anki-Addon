# Routes for notes the user already has

When the card creator has a word that already has a note in Anki, Migaku tells the user, and can add the new card's fields to that note instead of making a second one. `POST /anki-find-notes` finds the notes, `POST /anki-fill-note` fills one of them, and `POST /anki-open-notes` shows them in Anki.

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
- `decks` lists the decks the note's cards are in, in the order of its cards, each once. A card in a filtered deck counts toward its home deck.
- `fields` holds every field of the note, in its note type's order, as Anki stores it.
- A search Anki cannot read answers 400 `{"error": "invalid_search", "message": "<Anki's reason>"}`. Anything else wrong with the request answers 400 `invalid_request` with `part` naming the piece.
- Any other failure to read the collection answers 500 `read_failed`, and Anki busy or closed answers 503 as for the other routes.

## Filling a note

```json
{
  "noteId": 1700000004000,
  "fields": [{ "name": "Sentence Audio", "html": "[sound:aud_31b0.m4a]" }],
  "media": [{ "fileName": "aud_31b0.m4a", "data": "<base64>" }],
  "overwrite": false
}
```

```json
{ "noteId": 1700000004000, "changed": true, "filledFields": ["Sentence Audio"] }
```

- `fields` takes the fields of core's `AnkiNote`, and `media` follows `/anki-add-note`, with the same rules for file names and for a file already in the media folder.
- A given field is written only where the note's field is empty, checked when the note is written, by the rule for an empty field in [ADD_NOTE_ROUTE.md](ADD_NOTE_ROUTE.md).
- With `overwrite` true, every given field is written. It does not check whether the note changed since it was found, so a client offering it has to. A given field that is empty by the same rule is never written, so it never clears one either way.
- A field the note's type lacks is left out. The note keeps its deck, note type, tags and the schedule of its cards.
- Only the media files the written fields use are saved. Every file is checked before the first is written, and the files written are removed again when saving the note fails.
- The write is one step in Anki's Undo, and Anki's screens update as after its own editor saves.
- When no given field can be written, because the note's fields hold something or the given ones are empty, nothing is written and `changed` is false.

| Status | Code | Details | When |
|---|---|---|---|
| 400 | `invalid_request` | `part`, and `fileName` for a media file | The request cannot be read. |
| 400 | `media_missing` | `files` | A written field names a file the request does not carry and the media folder does not have. |
| 409 | `media_name_taken` | `fileName` | The media folder has a different file under that name. |
| 410 | `note_missing` | | The note was deleted since it was found. |
| 413 | `too_large` | `maxBytes` | The request is over 50 MB. With a `Content-Length` it is refused before the body is read. |
| 500 | `write_failed` | | Anki failed to save the note, or the note was saved but Anki's screens could not be told about it. |
| 503 | `anki_busy`, `collection_closed` | `Retry-After` header | Anki is syncing or has no collection open, as for the other routes. |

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
