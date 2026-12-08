"""
Writes a note Migaku rendered into the collection as given, for the /anki-add-note route.

Migaku's core renders every field, picks each media file's name and the note's GUID, so the add-on only writes them:
no field mapping, no audio conversion, no new names. Sending the same card again finds its note and only fills the
fields that are still empty, so nothing the user edited in Anki is overwritten.

Errors are answered as codes, which the client turns into text in the user's language.
"""

import base64
import binascii
import json
import os
import re

from anki.collection import Collection
from anki.notes import Note

# A request carries its media as base64, so this bounds a card to a few large images and recordings.
MAX_REQUEST_BYTES = 50 * 1024 * 1024

# Core names a file after the last part of its Migaku media id: letters, digits, "-" and "_", then the extension.
MEDIA_FILE_NAME = re.compile(r"[\w-]{1,60}\.[a-z0-9]{2,5}")

# Every Migaku note carries the card's tag, which finds the note when another app added it with a GUID of its own.
CARD_TAG = re.compile(r"Migaku::card::\d+")


class AddNoteError(Exception):
    """
    A request the add-on does not write, answered with an HTTP status, an error code and the details the client needs.
    """

    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details

    def answer(self):
        return {"error": self.code, **self.details}


def invalid(part, **details):
    return AddNoteError(400, "invalid_request", part=part, **details)


def parse_request(body: bytes) -> dict:
    """
    Reads an /anki-add-note request, or raises AddNoteError naming the part that is wrong.
    """
    try:
        request = json.loads(body)
    except ValueError:
        raise invalid("body")
    if not isinstance(request, dict):
        raise invalid("body")

    deck_id = _id(request, "deckId")
    note_type_id = _id(request, "noteTypeId")
    note = request.get("note")
    if not isinstance(note, dict):
        raise invalid("note")
    guid = note.get("guid")
    if not isinstance(guid, str) or not guid:
        raise invalid("note.guid")
    tags = note.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(tag, str) and tag and not re.search(r"\s", tag) for tag in tags):
        raise invalid("note.tags")
    fields = note.get("fields")
    if not isinstance(fields, list) or not fields:
        raise invalid("note.fields")
    field_values = {}
    for field in fields:
        if not isinstance(field, dict) or not isinstance(field.get("name"), str) or not isinstance(field.get("html"), str):
            raise invalid("note.fields")
        field_values[field["name"]] = field["html"]

    files = request.get("media", [])
    if not isinstance(files, list):
        raise invalid("media")
    media = {}
    for file in files:
        name = file.get("fileName") if isinstance(file, dict) else None
        if not isinstance(name, str) or not MEDIA_FILE_NAME.fullmatch(name):
            raise invalid("media.fileName", fileName=name)
        if name.lower() in (other.lower() for other in media):
            # The media folder tells names apart without case on macOS and Windows, so these would be one file.
            raise invalid("media.fileName", fileName=name)
        try:
            media[name] = base64.b64decode(file.get("data", ""), validate=True)
        except (binascii.Error, TypeError):
            raise invalid("media.data", fileName=name)

    return {
        "deck_id": deck_id,
        "note_type_id": note_type_id,
        "guid": guid,
        "tags": tags,
        "fields": field_values,
        "media": media,
    }


def add_note(col: Collection, deck_id, note_type_id, guid, tags, fields, media):
    """
    Adds the note, or fills the note the card already has, and writes the media files the written fields use.
    Returns the answer and Anki's record of what changed, which is None when nothing did.

    A card's note is the one with its GUID, or else the one with its card tag. That note keeps its deck, note type
    and every field that holds something, gets the given fields that are empty, and gains any tags it lacks.

    Everything is checked before anything is written. A written field never points at a file that is not in the
    media folder, and a file already there under the same name, in any case, is used only when it has the same bytes,
    so a card never shows a file that is not its own. When saving the note fails, the files this request wrote are
    removed again.
    """
    note = _existing_note(col, guid, tags)
    created = note is None
    if created:
        note = _new_note(col, deck_id, note_type_id, guid, fields)
        filled = [name for name, html in fields.items() if html]
    else:
        note_fields = set(note.keys())
        filled = [name for name, html in fields.items() if html and name in note_fields and not note[name].strip()]
    missing_tags = [tag for tag in tags if not note.has_tag(tag)]
    if not created and not filled and not missing_tags:
        return _answer(note, created=False, changed=False, filled=filled), None

    used = []
    for name in filled:
        used += [file for file in col.media.files_in_str(note.mid, fields[name]) if file not in used]
    to_write = _media_to_write(col, used, media)

    written = []
    try:
        for name in to_write:
            _write_file(col, name, media[name])
            written.append(name)
        for name in filled:
            note[name] = fields[name]
        for tag in missing_tags:
            note.add_tag(tag)
        changes = col.add_note(note, deck_id) if created else col.update_note(note)
    except BaseException:
        for name in written:
            os.remove(os.path.join(col.media.dir(), name))
        raise
    return _answer(note, created=created, changed=True, filled=filled), changes


def _answer(note, created, changed, filled):
    return {"noteId": note.id, "created": created, "changed": changed, "filledFields": filled}


def _existing_note(col: Collection, guid, tags):
    note_id = col.db.scalar("SELECT id FROM notes WHERE guid = ?", guid)
    if note_id is None:
        card_tag = next((tag for tag in tags if CARD_TAG.fullmatch(tag)), None)
        if card_tag is not None:
            # Anki stores a note's tags between spaces and compares tags without case, as LIKE does.
            note_id = col.db.scalar("SELECT id FROM notes WHERE tags LIKE ? ORDER BY id LIMIT 1", f"% {card_tag} %")
    return None if note_id is None else col.get_note(note_id)


def _new_note(col: Collection, deck_id, note_type_id, guid, fields) -> Note:
    deck = col.decks.get(deck_id, default=False)
    if not deck:
        raise AddNoteError(400, "deck_missing")
    if deck.get("dyn"):
        raise AddNoteError(400, "deck_filtered")
    note_type = col.models.get(note_type_id)
    if note_type is None:
        raise AddNoteError(400, "note_type_missing")
    field_names = {field["name"] for field in note_type["flds"]}
    missing_fields = [name for name in fields if name not in field_names]
    if missing_fields:
        raise AddNoteError(400, "fields_missing", fields=missing_fields)
    note = Note(col, note_type)
    note.guid = guid
    return note


def _media_to_write(col: Collection, used, media):
    """
    The files in `used` this request has to write, or raises when one is missing or its name is taken.

    Names are compared without case, as the media folder does on macOS and Windows.
    """
    if not used:
        return []
    folder = col.media.dir()
    in_folder = {name.lower(): name for name in os.listdir(folder)}
    missing = []
    to_write = []
    for name in used:
        existing = in_folder.get(name.lower())
        if name not in media:
            if existing is None:
                missing.append(name)
        elif existing is None:
            to_write.append(name)
        elif _read(os.path.join(folder, existing)) != media[name]:
            raise AddNoteError(409, "media_name_taken", fileName=existing)
    if missing:
        raise AddNoteError(400, "media_missing", files=missing)
    return to_write


def _write_file(col: Collection, name, data):
    path = os.path.join(col.media.dir(), name)
    # A file only ever appears under its final name whole, so a write cut short never passes for the real file.
    partial = path + ".partial"
    try:
        with open(partial, "wb") as file:
            file.write(data)
        os.replace(partial, path)
    finally:
        if os.path.exists(partial):
            os.remove(partial)


def _read(path):
    with open(path, "rb") as file:
        return file.read()


def _id(request, key):
    value = request.get(key)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise invalid(key)
    return value
