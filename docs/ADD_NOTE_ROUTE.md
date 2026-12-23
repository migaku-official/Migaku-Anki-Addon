# Routes for adding notes Migaku rendered

Migaku core renders a card into an Anki note: every field's HTML, the name of each media file, the note's GUID and its tags. `POST /anki-add-note` writes such notes into the collection. The add-on maps no fields, converts no audio and renames no files. A card made with the browser extension gets the user's [Field Settings](#field-settings) rules, and a deck sent from Migaku is written as given. One request carries one card from the card creator, or a page of a whole deck sent from Migaku, and `POST /anki-decks` finds or creates the deck such a page goes to. Older add-ons answer these routes with 404 or 405, which a client reports as "update the add-on".

## Request

```json
{
  "migakuDay": "2026-12-22",
  "notes": [
    {
      "deckId": 1700000000001,
      "noteTypeId": 1765000000009,
      "note": {
        "guid": "c9Hf1x0Q2a",
        "tags": ["Migaku::card::12345"],
        "fields": [
          { "name": "Sentence", "html": "学ぶのが好き<img src=\"img_8f2c.webp\">", "mediaIds": ["r2://u1/SRSMEDIA/img_8f2c.webp"] },
          { "name": "Sentence Audio", "html": "[sound:aud_31b0.m4a]", "mediaIds": ["r2://u1/SRSMEDIA/aud_31b0.m4a"] }
        ]
      },
      "media": [
        { "fileName": "img_8f2c.webp", "data": "<base64>" },
        { "fileName": "aud_31b0.m4a", "data": "<base64>" }
      ],
      "schedule": {
        "type": 2, "queue": 2, "due": 40, "interval": 40, "ease": 2500, "reviews": 7, "lapses": 1,
        "memoryState": { "stability": 61.5, "difficulty": 5.2 }, "lastReview": -3
      }
    }
  ]
}
```

- `notes` holds at most 100 notes, and the whole request at most 50 MB.
- `note` is core's `AnkiNote` as it comes from the builder. The add-on reads `guid`, `tags` and each field's `name` and `html`.
- `media` carries every file's bytes in base64. The add-on never downloads a file a request names.
- A file name is letters, digits, `-` and `_`, then an extension, as core names them.
- `migakuDay` is optional and is Migaku's date, as `YYYY-MM-DD`, that the days in every `schedule` count from. Without it they count from Migaku's today when the request arrives, so a client that sends a deck in several requests names the day it counted from. Otherwise the pages that arrive after 4am would be a day late.
- `schedule` is optional and is core's `AnkiCardSchedule`. It is used only for the cards of a note the request creates. A client sends it for every card of a deck, a new card too, and leaves it out for a card made with the browser extension, because the Field Settings rules run only on notes without one.

## Answer

```json
{ "results": [{ "noteId": 1700000000999, "created": true, "changed": true, "filledFields": ["Sentence", "Sentence Audio"], "decks": [{ "id": 1700000000001, "name": "Japanese::Mined" }] }] }
```

There is one result for each note, in order: the note's answer, or an error for that note alone.

- A card's note is the one with its GUID, or else the one tagged `Migaku::card::<cardId>`, since a note AnkiDroid or AnkiMobile added has the tag but a GUID of its own. Sending a card again never makes a second note.
- Without one, a new note goes into `deckId` with the note type `noteTypeId`, and gets every given field that is not empty by the rule below, and the tags.
- With one, the card was sent before. That note keeps its deck, its note type and the schedule of its cards. It gets the given fields that are empty and exist in its note type, and any of the tags it lacks, so nothing the user wrote in Anki is overwritten, and a field Migaku fills in later still arrives. `created` is `false`, and `changed` says whether anything was written.
- `decks` lists the decks the note's cards are in now, in the order of its cards, each once, so a note the user moved, or whose deck they renamed, shows where it is. A card in a filtered deck counts toward its home deck, and a deck the collection no longer has is left out.
- A field is empty only when it consists entirely of what an editor leaves in a field the user cleared: ASCII whitespace, U+00A0 and U+3000, the references `&nbsp;`, `&#160;` and `&#xA0;`, with leading zeros and hex digits in either case, and attribute-less `br`, `div`, `p`, `span`, `b`, `i`, `strong`, `em`, `font`, `sub` and `sup` tags. Anything else counts as content, and so does a field over 4,096 characters.
- Only the media files the written fields use are saved. A file already in the media folder under the same name, compared without case as macOS and Windows do, is used only when its bytes are the same.
- Everything about a note is checked before its first file is written. When saving the note still fails, the files written for it are removed.
- Each note is written in a task of its own on Anki's main thread, so Anki stays responsive while a deck arrives, and each note is one step in Anki's Undo.
- Anki is told what changed the way its own Add window and editor tell it, so the Browser shows the note as it is now and Edit > Undo names the Migaku write. Filling fields redraws a card under review on the side it shows. A new note changes the study queue, so the reviewer shows its next card from the question, as after adding a note in Anki's Add window.

## Field Settings

The add-on's Field Settings page has two kinds of rules: replacing line breaks, which are `<br>` or the place where one `<p>` ends and the next starts, in every field with "sentence" in its name except those for examples and audio, and regular expression substitutions in the fields the user names. They run on each note without a `schedule`, before its media and empty fields are checked. `src/field_rules.py` holds them for this route and for `/create`. `/receive` does not apply them.

- The rules change what the request carries and never what is already in Anki, so sending a card again does not run them on its note a second time.
- A rule that cannot run, such as one with a broken pattern, is left out and logged, and the card is written without it.
- A rule is also left out for a field where it would name a file that neither the request nor the media folder has, such as one that removes digits from a file name. Removing a whole image or sound works.
- When the rules leave every field of a new note empty, the note is written without them.
- `/anki-fill-note` does not apply them.

## A new card's schedule

A note created with a `schedule` gives its cards Migaku's scheduling, so a deck studied in Migaku keeps its place in Anki. A schedule outside these rules refuses the whole request with `invalid_request`, before anything is written.

- `type` 0 is a new card, which keeps the position Anki gives it, and `type` 2 is a review card. A new card's `queue` is 0 or -1, and a review card's 2 or -1.
- `queue` -1 suspends the card, whatever its type.
- A review card is due `due` days after `migakuDay`. Migaku's day starts at 4am local time, whatever hour the user's Anki day starts at. `due` is under 1,000,000, the point past which Anki's Check Database moves a card back to today.
- `interval`, `ease`, `reviews` and `lapses` become the card's interval, ease, review count and lapse count, each a whole number Anki can store in 32 bits. A review card's ease is above 0.
- `memoryState` becomes the card's FSRS memory state, and none is written when it is null. Stability is above 0 and difficulty runs from 1 to 10.
- `lastReview`, 0 or less, is the day of the last review in days from `migakuDay`, and sets the card's last review time on Anki versions that keep one. A day after today gives the time the request arrives.

## Errors for one note

| Code | Details | When |
|---|---|---|
| `deck_missing` | | The deck of a new note is gone. |
| `deck_filtered` | | The deck of a new note is a filtered deck. |
| `note_type_missing` | | The note type of a new note is gone. |
| `fields_missing` | `fields` | The note type lacks fields the note names. |
| `note_empty` | | Every field of a new note is empty, by the rule for an empty field above. |
| `media_missing` | `files` | A field names a file the note does not carry and the media folder does not have. |
| `media_name_taken` | `fileName` | The media folder has a different file under that name. |
| `write_failed` | | Anki failed to save the note, or saved it and then failed as described below the table. |
| `anki_busy` | | A sync started during the request. Nothing from this note on was written, so the client sends these notes again after 10 seconds. |
| `collection_closed` | | The collection closed during the request, with the same meaning. |

Nothing is left written for a note with an error, apart from two cases. If Anki stops between adding a new note and saving its schedule, the note stays as a new card, and sending it again only fills its empty fields. If telling Anki's screens about a saved note or reading its decks for the answer fails, the note is written but answers `write_failed`, and sending it again finds it.

## Errors for the whole request

Every error answers `{"error": "<code>"}` with the details below, and the client words it for the user. Nothing is written for any of them.

| Status | Code | Details | When |
|---|---|---|---|
| 400 | `invalid_request` | `part`, and `fileName` for a media file | The request cannot be read: `part` names the piece, such as `notes[3].media.data` or `notes[0].schedule.queue`. |
| 413 | `too_large` | `maxBytes` or `maxNotes` | The request is over 50 MB or 100 notes. With a `Content-Length` it is refused before the body is read. |
| 503 | `anki_busy` | `Retry-After` header | Anki is syncing, as for the word status routes. |
| 503 | `collection_closed` | `Retry-After` header | No collection is open. |

## Finding or creating a deck

`POST /anki-decks` with `{"name": "Japanese::Mined"}` answers `{"deckId": 1700000000001, "name": "Japanese::Mined", "created": true}`.

- The deck is the one Anki matches to the name, in any case and with `::` for subdecks, or else a new normal deck. Sending the same name again answers the same deck.
- `name` in the answer is the name as Anki stores it.
- A name matching a filtered deck, or a new deck under one, answers 400 `deck_filtered`, since a filtered deck holds no notes or decks of its own.
- An empty name, or a part between `::` with nothing but spaces and `:`, as in `Japanese:::`, answers 400 `invalid_request` with `part` `name`, because Anki would call it "blank".
- With `"create": false`, a name Anki has no deck for answers `{"deckId": null}` and nothing is created, also when the deck would be under a filtered one and creating it would be refused. A deck that is there answers as above. `create` is `true` when left out, and anything but `true` or `false` answers 400 `invalid_request` with `part` `create`.
- While Anki syncs or no collection is open, it answers 503 as `/anki-add-note` does.

## Finding the notes cards already have

`POST /anki-card-notes` tells which cards already have a note, and which decks those notes are in, so a client can send new cards of a Migaku deck to the deck its earlier cards are in. It writes nothing.

```json
{ "notes": [{ "guid": "c9Hf1x0Q2a", "tags": ["Migaku::card::12345"] }, { "guid": "d1Kq8z5R7b", "tags": ["Migaku::card::12346"] }] }
```

```json
{ "notes": [{ "noteId": 1700000000999, "decks": [{ "id": 1700000000001, "name": "Japanese::Mined" }] }, null] }
```

- `guid` and `tags` are those of core's `AnkiNote`, and `tags` may be left out. The note is the one `/anki-add-note` would find for them.
- There is one entry for each requested note, in order, and `null` for a card with no note.
- `decks` follows the rule of `/anki-add-note` above. It is empty when none of the note's decks are left in the collection.
- A request holds 1 to 1,000 notes and at most 1 MB. More answers 413 `too_large` with `maxNotes` or `maxBytes`.
- A request that cannot be read answers 400 `invalid_request` with `part` naming the piece, such as `notes[3].guid`. Any other failure to read the collection answers 500 `read_failed`, and Anki busy or closed answers 503 as for the other routes.
