# Route for adding a note Migaku rendered

Migaku core renders a card into an Anki note: every field's HTML, the name of each media file, the note's GUID and its tags. `POST /anki-add-note` writes that note into the collection as given. The add-on maps no fields, converts no audio and renames no files, so a card comes out the same whichever Migaku app sends it. Older add-ons answer this route with 404, which a client reports as "update the add-on".

## Request

```json
{
  "deckId": 1700000000001,
  "noteTypeId": 1700000000100,
  "note": {
    "guid": "c9Hf1x0Q2a",
    "tags": ["Migaku::card::12345"],
    "fields": [
      { "name": "Sentence", "html": "学ぶのが好き<img src=\"img_8f2c.webp\">", "mediaIds": ["r2://u1/SRSMEDIA/img_8f2c.webp"] },
      { "name": "Audio", "html": "[sound:aud_31b0.m4a]", "mediaIds": ["r2://u1/SRSMEDIA/aud_31b0.m4a"] }
    ]
  },
  "media": [
    { "fileName": "img_8f2c.webp", "data": "<base64>" },
    { "fileName": "aud_31b0.m4a", "data": "<base64>" }
  ]
}
```

- `note` is core's `AnkiNote` as it comes from the builder. The add-on reads `guid`, `tags` and each field's `name` and `html`.
- `media` carries every file's bytes. The add-on never downloads a file a request names.
- A file name is letters, digits, `-` and `_`, then an extension, as core names them.

## Answer

```json
{ "noteId": 1700000000999, "created": true, "changed": true, "filledFields": ["Sentence", "Audio"] }
```

- A card's note is the one with its GUID, or else the one tagged `Migaku::card::<cardId>`, since a note AnkiDroid or AnkiMobile added has the tag but a GUID of its own.
- Without one, a new note goes into `deckId` with the note type `noteTypeId`, and gets every non-empty field and the tags.
- With one, the card was sent before. That note keeps its deck, its note type and every field that holds something. It gets the given fields that are empty and exist in its note type, and any of the tags it lacks. `created` is `false`, and `changed` says whether anything was written.
- Only the media files the written fields use are saved. A file already in the media folder under the same name, compared without case as macOS and Windows do, is used only when its bytes are the same.
- Everything is checked before the first file is written. When saving the note still fails, the files the request wrote are removed.
- Anki is told what changed the way its own Add window and editor tell it, so the Browser shows the note as it is now and Edit > Undo undoes the Migaku write. Filling fields redraws a card under review on the side it shows. A new note changes the study queue, so the reviewer shows its next card from the question, as after adding a note in Anki's Add window.

## Errors

Every error answers `{"error": "<code>"}` with the details below, and the client words it for the user.

| Status | Code | Details | When |
|---|---|---|---|
| 400 | `invalid_request` | `part`, and `fileName` for a media file | The request cannot be read: `part` names the piece, such as `deckId`, `note.tags` or `media.data`. |
| 400 | `deck_missing` | | The deck of a new note is gone. |
| 400 | `deck_filtered` | | The deck of a new note is a filtered deck. |
| 400 | `note_type_missing` | | The note type of a new note is gone. |
| 400 | `fields_missing` | `fields` | The note type lacks fields the note names. |
| 400 | `media_missing` | `files` | A field names a file the request does not carry and the media folder does not have. |
| 409 | `media_name_taken` | `fileName` | The media folder has a different file under that name. |
| 413 | `too_large` | `maxBytes` | The request is over 50 MB. With a `Content-Length` it is refused before the body is read. |
| 500 | `write_failed` | | Anki failed to save the note. |
| 503 | `anki_busy` | `Retry-After` header | Anki is syncing, as for the word status routes. |
| 503 | `collection_closed` | `Retry-After` header | No collection is open. |

Nothing is written for any of them.
