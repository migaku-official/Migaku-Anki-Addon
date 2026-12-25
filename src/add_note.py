"""
Writes notes Migaku rendered into the collection, for the /anki-add-note route.

Migaku's core renders every field, picks each media file's name and the note's GUID, so the add-on maps no fields,
converts no audio and picks no names. A deck sent from Migaku is written as given, and a card made with the browser
extension gets the user's Field Settings rules first.

Sending a card again finds its note instead of adding a second one, and only fills the fields that are still empty, so
nothing the user wrote in Anki is overwritten. That note keeps its deck, note type and the schedule of its cards.

Errors are answered as codes, which the client turns into text in the user's language.
"""

import base64
import logging
import math
import os
import re
from datetime import date

from anki.cards import FSRSMemoryState
from anki.collection import Collection
from anki.notes import Note

from .card_notes import existing_note_id
from .empty_field import is_empty_field
from .field_rules import apply_field_rules
from .migaku_day import due_in_anki, time_on_migaku_day
from .request_error import RequestError, invalid, json_object

logger = logging.getLogger("migaku.add_note")

# Each note is written in a task of its own on Anki's main thread, and this keeps one request to a few seconds.
MAX_NOTES = 100

# Core names a file after the last part of its Migaku media id: letters, digits, "-" and "_", then the extension.
MEDIA_FILE_NAME = re.compile(r"[\w-]{1,60}\.[a-z0-9]{2,5}")

# The largest id Anki stores.
MAX_ID = 2**63 - 1

# The queues a card of each type may be in: new or review, and suspended in either.
QUEUES_BY_TYPE = {0: {0, -1}, 2: {2, -1}}
REVIEW = 2

# Anki stores a card's numbers as 32-bit integers.
INT32_MAX = 2**31 - 1

# Anki's Check Database moves a review card due this far out back to today.
REVIEW_DUE_LIMIT = 1_000_000


def parse_request(body: bytes) -> dict:
    """
    Reads an /anki-add-note request, or raises RequestError naming the part that is wrong.
    """
    request = json_object(body)
    notes = request.get("notes")
    if not isinstance(notes, list) or not notes:
        raise invalid("notes")
    if len(notes) > MAX_NOTES:
        raise RequestError(413, "too_large", maxNotes=MAX_NOTES)
    counted_from = _parse_migaku_day(request)
    return [
        {**_parse_note(note, f"notes[{index}]."), "counted_from": counted_from} for index, note in enumerate(notes)
    ]


def _parse_migaku_day(request):
    """
    Migaku's date the days of every schedule in the request count from, or None when the request names none.
    """
    if "migakuDay" not in request:
        return None
    day = request["migakuDay"]
    # Newer Python also reads other ISO forms, such as a week date.
    if not isinstance(day, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day):
        raise invalid("migakuDay")
    try:
        return date.fromisoformat(day)
    except ValueError:
        raise invalid("migakuDay")


def _parse_note(entry, prefix) -> dict:
    if not isinstance(entry, dict):
        raise invalid(prefix.rstrip("."))
    deck_id = _id(entry, "deckId", prefix)
    note_type_id = _id(entry, "noteTypeId", prefix)
    note = entry.get("note")
    if not isinstance(note, dict):
        raise invalid(prefix + "note")
    guid, tags = _parse_guid_and_tags(note, prefix + "note.")
    return {
        "deck_id": deck_id,
        "note_type_id": note_type_id,
        "guid": guid,
        "tags": tags,
        "fields": parse_fields(note.get("fields"), prefix + "note.fields"),
        "media": parse_media(entry.get("media", []), prefix),
        "schedule": _parse_schedule(entry.get("schedule"), prefix),
    }


def _parse_guid_and_tags(note: dict, prefix):
    """
    The GUID and the tags of a note in a request, or raises RequestError naming the part that is wrong.
    """
    guid = note.get("guid")
    if not isinstance(guid, str) or not guid:
        raise invalid(prefix + "guid")
    tags = note.get("tags", [])
    if not isinstance(tags, list) or not all(
        isinstance(tag, str) and tag and not re.search(r"\s", tag) for tag in tags
    ):
        raise invalid(prefix + "tags")
    return guid, tags


def parse_fields(fields, part) -> dict:
    """
    The field values of a request by field name, or raises RequestError naming `part`.
    """
    if not isinstance(fields, list) or not fields:
        raise invalid(part)
    values = {}
    for field in fields:
        if not isinstance(field, dict) or not isinstance(field.get("name"), str) or not isinstance(field.get("html"), str):
            raise invalid(part)
        values[field["name"]] = field["html"]
    return values


def parse_media(files, prefix) -> dict:
    """
    The files of a request by name, with their bytes, or raises RequestError naming the part that is wrong.
    """
    if not isinstance(files, list):
        raise invalid(prefix + "media")
    media = {}
    for file in files:
        name = file.get("fileName") if isinstance(file, dict) else None
        if not isinstance(name, str) or not MEDIA_FILE_NAME.fullmatch(name):
            raise invalid(prefix + "media.fileName", fileName=name)
        if name.lower() in (other.lower() for other in media):
            # The media folder tells names apart without case on macOS and Windows, so these would be one file.
            raise invalid(prefix + "media.fileName", fileName=name)
        try:
            media[name] = base64.b64decode(file.get("data", ""), validate=True)
        except (ValueError, TypeError):
            raise invalid(prefix + "media.data", fileName=name)
    return media


def _parse_schedule(schedule, prefix):
    """
    A card's scheduling as Migaku exports it, or None when the request has none.
    """
    if schedule is None:
        return None
    prefix += "schedule."
    if not isinstance(schedule, dict):
        raise invalid(prefix.rstrip("."))
    card_type = schedule.get("type")
    if card_type not in QUEUES_BY_TYPE:
        raise invalid(prefix + "type")
    if schedule.get("queue") not in QUEUES_BY_TYPE[card_type]:
        raise invalid(prefix + "queue")
    for key in ("interval", "ease", "reviews", "lapses"):
        value = schedule.get(key)
        if not is_whole(value) or not 0 <= value <= INT32_MAX:
            raise invalid(prefix + key)
    if card_type == REVIEW and schedule["ease"] == 0:
        raise invalid(prefix + "ease")

    due = schedule.get("due")
    if due is not None and (not is_whole(due) or not -INT32_MAX - 1 <= due <= INT32_MAX):
        raise invalid(prefix + "due")
    if card_type == REVIEW and (due is None or due >= REVIEW_DUE_LIMIT):
        raise invalid(prefix + "due")
    last_review = schedule.get("lastReview")
    if last_review is not None and (not is_whole(last_review) or last_review > 0):
        raise invalid(prefix + "lastReview")

    memory = schedule.get("memoryState")
    if memory is not None:
        stability = memory.get("stability") if isinstance(memory, dict) else None
        difficulty = memory.get("difficulty") if isinstance(memory, dict) else None
        # FSRS difficulty runs from 1 to 10.
        if not (_is_finite(stability) and stability > 0 and _is_finite(difficulty) and 1 <= difficulty <= 10):
            raise invalid(prefix + "memoryState")
    return schedule


def add_note(col: Collection, deck_id, note_type_id, guid, tags, fields, media, schedule, counted_from=None):
    """
    Adds the note, or fills the note the card already has, and writes the media files the written fields use.
    Returns the answer and Anki's record of what changed, which is None when nothing did.

    A card's existing note keeps its deck, note type and the schedule of its cards, gets the given fields that are
    empty, and gains any tags it lacks.

    A new note's cards take `schedule` when there is one, with its days counted from Migaku's date `counted_from`, or
    from Migaku's today when that is None. Adding the note and its schedule is one step in Anki's Undo.

    Everything is checked before anything is written. A written field never points at a file that is not in the
    media folder, and a file already there under the same name, in any case, is used only when it has the same bytes,
    so a card never shows a file that is not its own. When saving the note fails, the files this request wrote are
    removed again, and so is a new note whose schedule failed to save.
    """
    from_browser = is_from_browser_extension(schedule)
    note = _existing_note(col, guid, tags)
    if note is not None:
        if from_browser:
            fields = _with_field_rules(col, note.mid, fields, media)
        filled, changes = fill_note(col, note, fields, media, tags)
        return _answer(note, created=False, changed=changes is not None, filled=filled), changes

    note = _new_note(col, deck_id, note_type_id, guid, fields)
    if from_browser:
        changed_fields = _with_field_rules(col, note.mid, fields, media)
        if is_blank(changed_fields.values()):
            logger.warning("Added a card without the Field Settings rules, which left all its fields empty")
        else:
            fields = changed_fields
    written_fields = [name for name, html in fields.items() if not is_empty_field(html)]

    def save():
        _set_fields_and_tags(note, fields, written_fields, tags)
        if schedule is None:
            return col.add_note(note, deck_id)
        return _add_with_schedule(col, note, deck_id, schedule, counted_from)

    changes = _save_with_media(col, note, fields, written_fields, media, save)
    return _answer(note, created=True, changed=True, filled=written_fields), changes


def is_from_browser_extension(schedule) -> bool:
    """
    Whether a note was made with the browser extension's card creator, by the `schedule` of its request.

    Migaku sends every card of a deck with its schedule, a new card too, and the card creator has none to send.
    """
    return schedule is None


def _with_field_rules(col: Collection, note_type_id, fields, media) -> dict:
    """
    The fields with the user's Field Settings rules applied to those with content.

    A rule is left out for a field where it would name a file that neither the request nor the media folder has, such
    as one that removes digits from a file name, since the note would be refused for it.
    """

    def names_only_files_there(html):
        try:
            _media_to_write(col, col.media.files_in_str(note_type_id, html), media)
        except RequestError:
            return False
        return True

    return {
        name: html if is_empty_field(html) else apply_field_rules(html, name, names_only_files_there)
        for name, html in fields.items()
    }


def fill_note(col: Collection, note: Note, fields, media, tags):
    """
    Writes the given fields into a note the user already has, with the media files they use, and adds the given tags
    it lacks.
    Returns the names of the fields written and Anki's record of what changed, which is None when nothing did.

    Only fields the note's type has are written, and only those that are empty there (see `is_empty_field`), so
    nothing the user wrote in Anki is overwritten.

    Media is checked and written as for a new note, and saving the note is one step in Anki's Undo.
    """
    written_fields = [
        name
        for name, html in fields.items()
        if name in note and not is_empty_field(html) and is_empty_field(note[name])
    ]
    if not written_fields and all(note.has_tag(tag) for tag in tags):
        return written_fields, None

    def save():
        _set_fields_and_tags(note, fields, written_fields, tags)
        return col.update_note(note)

    return written_fields, _save_with_media(col, note, fields, written_fields, media, save)


def _set_fields_and_tags(note: Note, fields, written_fields, tags):
    for name in written_fields:
        note[name] = fields[name]
    for tag in tags:
        if not note.has_tag(tag):
            note.add_tag(tag)


def _save_with_media(col: Collection, note: Note, fields, written_fields, media, save):
    """
    Writes the media files the written fields use, then runs `save` and returns what it returns.

    Every file is checked before the first one is written, and when anything fails, the files written here are removed.
    """
    used = []
    for name in written_fields:
        used += [file for file in col.media.files_in_str(note.mid, fields[name]) if file not in used]
    to_write = _media_to_write(col, used, media)

    written = []
    try:
        for name in to_write:
            _write_file(col, name, media[name])
            written.append(name)
        return save()
    except BaseException:
        for name in written:
            os.remove(os.path.join(col.media.dir(), name))
        raise


def _add_with_schedule(col: Collection, note, deck_id, schedule, counted_from):
    undo_entry = col.add_custom_undo_entry(col.tr.actions_add_note())
    col.add_note(note, deck_id)
    try:
        for card in note.cards():
            _schedule_card(col, card, schedule, counted_from)
            col.update_card(card)
    except BaseException:
        # Taking the note away in the same Undo step, so Undo cannot bring it back without its schedule and media.
        col.remove_notes([note.id])
        col.merge_undo_entries(undo_entry)
        raise
    return col.merge_undo_entries(undo_entry)


def _schedule_card(col: Collection, card, schedule, counted_from):
    """
    Gives a new card the scheduling Migaku exported.

    Migaku counts days from its own day `counted_from`, which starts at 4am, or from its today when that is None, so a
    review card lands on the day Migaku meant, whatever hour the user's Anki day starts at. A new card keeps the
    position Anki gave it.
    """
    card.type = schedule["type"]
    card.queue = schedule["queue"]
    if schedule["type"] == REVIEW:
        card.due = due_in_anki(col, schedule["due"], counted_from)
    card.ivl = schedule["interval"]
    card.factor = schedule["ease"]
    card.reps = schedule["reviews"]
    card.lapses = schedule["lapses"]
    memory = schedule.get("memoryState")
    if memory is not None:
        card.memory_state = FSRSMemoryState(stability=memory["stability"], difficulty=memory["difficulty"])
    # Newer Anki keeps a card's last review time on the card, and older Anki has no such field.
    if schedule.get("lastReview") is not None and hasattr(card, "last_review_time"):
        card.last_review_time = time_on_migaku_day(schedule["lastReview"], counted_from)


def _answer(note, created, changed, filled):
    return {"noteId": note.id, "created": created, "changed": changed, "filledFields": filled}


def _existing_note(col: Collection, guid, tags):
    note_id = existing_note_id(col, guid, tags)
    return None if note_id is None else col.get_note(note_id)


def _new_note(col: Collection, deck_id, note_type_id, guid, fields) -> Note:
    deck = col.decks.get(deck_id, default=False)
    if not deck:
        raise RequestError(400, "deck_missing")
    if deck.get("dyn"):
        raise RequestError(400, "deck_filtered")
    note_type = col.models.get(note_type_id)
    if note_type is None:
        raise RequestError(400, "note_type_missing")
    field_names = {field["name"] for field in note_type["flds"]}
    missing_fields = [name for name in fields if name not in field_names]
    if missing_fields:
        raise RequestError(400, "fields_missing", fields=missing_fields)
    if is_blank(fields.values()):
        raise RequestError(400, "note_empty")
    note = Note(col, note_type)
    note.guid = guid
    return note


def is_blank(fields) -> bool:
    """
    Whether every field is empty by `is_empty_field`, which Anki would still add as a note that shows nothing.
    """
    return all(is_empty_field(html) for html in fields)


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
            raise RequestError(409, "media_name_taken", fileName=existing)
    if missing:
        raise RequestError(400, "media_missing", files=missing)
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


def _id(entry, key, prefix):
    value = entry.get(key)
    if not is_count(value):
        raise invalid(prefix + key)
    return value


def is_whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_count(value):
    """
    Whether `value` can be an id Anki stores.
    """
    return is_whole(value) and 0 < value <= MAX_ID


def _is_finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
