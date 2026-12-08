# Fill Deck messages

Fill Deck fills the empty audio, definition and AI note fields of a deck made outside Migaku. The add-on has no Migaku login, so it asks the browser extension for the content over the `/anki-connect` WebSocket, and the extension decides who may use it and how many notes one run may fill. Every message is one JSON text frame with a `msg` name.

## What a run guarantees

- Nothing paid for is thrown away, with one exception: audio whose conversion takes longer than 30 seconds is left out of its note and asked for again on the next run. When storing one note's audio fails, that note's text is still written and only its audio is left out, to be asked for again.
- No note is asked about twice at once. Only one run goes at a time, from either menu. Cancel shows "Stopping after the current batch…" and the run's window stays until that batch is answered, or until the request gives up after 180 seconds, and then while its audio converts, at most 30 seconds a file.
- Nothing is written for a word that changed. A note whose word or sentence changed while its batch was out is skipped, and nothing is remembered against the new text.
- Every failure ends the run with a message the user can read.
- Anki's own events cannot reach a run: its window is application-modal and cannot be closed, so while it goes the user cannot close Browse, switch profile, sync or quit. The extension's own routes can still write notes meanwhile, which the checks at write time cover. Should the profile close anyway, as when Anki is stopped by the system, Windows shuts down while Anki syncs, or another add-on closes it, the run ends at once, sends nothing more and writes nothing more.
- A file whose conversion takes longer than 30 seconds is left out of its note, to be asked for again on the next run, so a hung ffmpeg never holds Anki. That conversion is left running, and may later write its file, unused, into whichever profile is open then, where Anki's Check Media removes it.
- No cleanup raises: a file that cannot be deleted is logged, and every way out ends the run.
- A field that holds anything is never written.

## Who may fill decks

```json
{ "msg": "Migaku-Fill-Deck", "data": { "maxNotes": 50 } }
```

- The extension sends it when the add-on connects and whenever the answer changes. `data` null, or a `maxNotes` that is not a positive whole number, means this user may not fill decks.
- Until a positive `maxNotes` arrives, and again once the extension disconnects, both Fill Deck menu items are hidden and an open dialog closes. An extension that never sends it never shows Fill Deck.
- The add-on stops each run at `maxNotes` notes. It keeps no number of its own, so the cap changes with an extension release. The extension also limits each request to `maxNotes` notes as a client guard, since no Migaku endpoint limits a user's AI or speech calls.

## Asking for content

```json
{
  "msg": "Migaku-Fill-Notes",
  "id": 12,
  "data": {
    "languageCode": "ja",
    "notes": [{ "noteId": "1700000004000", "text": "猫", "kinds": ["audio", "definitions", "aiNotes"] }]
  }
}
```

- `text` is the note's word or sentence field without HTML, sound tags or the language's Migaku syntax, such as readings and the spaces between Japanese words.
- `kinds` lists only the kinds whose target field is still empty and that Migaku has not already found nothing for in this language with this text.
- `languageCode` is the add-on's language code without its region, so Simplified and Traditional Chinese both send `zh`.
- A request holds at most 5 notes, and the add-on gives up on it after 180 seconds.
- A batch that the extension has started generating still finishes after the add-on disconnects or gives up on it, and its answer is dropped. The calls for those notes, at most 5, are still billed, and the next run requests the notes again.

## The answer

```json
{
  "msg": "Migaku-Deliver-Fill-Notes",
  "id": 12,
  "data": {
    "results": [
      {
        "noteId": "1700000004000",
        "audio": { "fileName": "migaku-1f0c.mp3", "data": "<base64>" },
        "definitions": "<b>ねこ - 猫</b><br>cat<br>",
        "aiNotes": null
      }
    ]
  }
}
```

- A kind set to `null` means nothing was found. The add-on remembers that for the note with the language and text it asked in, and asks for that kind again only in another language or once the text changes.
- A kind left out, for example after a failed call, is asked for again on the next run.
- `fileName` is `migaku-` and up to 53 letters, digits, `-` and `_`, then `.mp3`, `.m4a`, `.ogg` or `.wav`, and `data` is strict base64. Anything else counts as no audio found. A name already in the media folder is never written over; that audio is left out. The file is stored the same way as other audio Migaku delivers, so the user's settings to convert to mp3 and level the volume apply.
- Only the notes and kinds the request asked for are written, each only into a field that is still empty when the answer arrives. A field is empty by the same rule as `/anki-fill-note` in `docs/EXISTING_NOTE_ROUTES.md`.
- Each answer is written as its own Undo step, named "Fill Deck with Migaku".
- Instead of `data`, an answer can carry `"error": "<code>"`. `not_allowed` tells the user Fill Deck is not available for their account; any other code ends the run with "Try again."
- Any other reply to the request's `id`, or an answer without a `results` list, ends the run as an error.

## Size

The add-on's WebSocket refuses a frame over Tornado's default of 10 MiB and closes the connection. Audio travels as base64, a third larger than the file, so the extension keeps each answer well under that size and leaves out audio that would not fit, which the next run asks for again.
