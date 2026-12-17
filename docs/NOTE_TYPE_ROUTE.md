# Route for a language's Migaku note type

`POST /anki-note-types` gives a client the Migaku note type for a language, so a new user's first card can go to "Migaku Japanese" without setting it up in Anki first. The add-on installs the note type from its own files when the collection has none of that name. Older add-ons answer the route with 404 or 405, which a client reports as "update the add-on".

## Request

```json
{ "language": "ja" }
```

`language` is one of the add-on's language codes: `ja`, `zh_CN`, `zh_TW`, `yue`, `ko`, `en`, `es`, `pt`, `fr`, `de`, `it` or `vi`.

## Answer

```json
{ "noteTypeId": 1765000000009, "name": "Migaku Japanese", "fieldNames": ["Sentence", "Translation"], "created": true }
```

- The note type is named "Migaku " followed by the language's English name, "Migaku Chinese Simplified" for `zh_CN`.
- With no note type of that name, the add-on installs it under the language's fixed note type id, or a new id when another note type already holds that one, with every field, and answers `created: true`.
- A note type of that name is answered as it is, with its own fields and `created: false`, even one the user made or changed. It is never renamed or rewritten.
- Installing tells Anki's open screens about the new note type. It also clears Anki's undo history, as installing from the setup does.

## Errors

- 400 `{"error": "invalid_request", "part": "body"}` for a body that is not a JSON object.
- 400 `{"error": "invalid_request", "part": "language"}` for a missing language or one the add-on has no note type for.
- 500 without an error code when installing fails, such as when the note type's files cannot be copied.
- 503 `anki_busy` while Anki syncs and 503 `collection_closed` while no collection is open, each with a `Retry-After` header, as on the other collection routes.
