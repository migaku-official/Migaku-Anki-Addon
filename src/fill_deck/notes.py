"""
Picks the notes of a deck that have empty fields to fill, and writes what Migaku generated for them into those fields.

A field is written only while it is empty when the answer arrives, and only while the note's word or sentence is still
the text Migaku was asked about, so an edit made while a run waits is never overwritten or answered with old content.
When Migaku found nothing for a kind, that is remembered with the text it was asked about, so the next run does not
pay for the same empty answer, and the note is asked about again once its text changes.
"""

import base64
import html
import logging
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from anki.collection import Collection, OpChanges, SearchNode
from anki.errors import NotFoundError

from ..empty_field import is_empty_field

# The kinds of content Migaku fills, as the extension names them.
AUDIO = "audio"
DEFINITIONS = "definitions"
AI_NOTES = "aiNotes"
KINDS = (AUDIO, DEFINITIONS, AI_NOTES)

# Collection config key holding, per kind, the notes Migaku found nothing for, as note id to the [language, text] it was
# asked about, so another language or text asks again. It lives in the collection because note ids belong to it.
NOTHING_FOUND_KEY = "migakuFillDeckNothingFound"

logger = logging.getLogger("migaku.fill_deck")

AUDIO_FILE_NAME = re.compile(r"migaku-[\w-]{1,53}\.(mp3|m4a|ogg|wav)")

_SOUND = re.compile(r"\[sound:[^\]]*\]")
_TAG = re.compile(r"<[^>]*>")
_BREAK = re.compile(r"<br\s*/?>|<div>|</div>", re.IGNORECASE)
_SPACE = re.compile(r"\s+")


@dataclass
class Targets:
    """
    The note type field that receives each kind of content, or None for a kind the user does not fill.
    """

    audio: Optional[str] = None
    definitions: Optional[str] = None
    ai_notes: Optional[str] = None

    def by_kind(self) -> Dict[str, str]:
        fields = {AUDIO: self.audio, DEFINITIONS: self.definitions, AI_NOTES: self.ai_notes}
        return {kind: field for kind, field in fields.items() if field}


@dataclass
class Plan:
    """
    The notes one run fills, in the order they were added, and how many notes had something to fill in all.
    """

    note_ids: List[int]
    total: int


@dataclass
class Source:
    """
    The field holding each note's word or sentence, the language Migaku is asked in, and the language's own rule for
    taking Migaku's syntax, such as readings and the spaces between Japanese words, out of it.
    """

    field: str
    language: str
    remove_syntax: Callable[[str], str]

    def text(self, note) -> str:
        """
        The note's word or sentence as Migaku looks it up and reads it out, or "" when the note has no such field.
        """
        return plain_text(note[self.field], self.remove_syntax) if self.field in note else ""


def plain_text(field_html: str, remove_syntax: Callable[[str], str]) -> str:
    """
    The words of a field without sound tags, the language's syntax or HTML.
    """
    text = remove_syntax(_SOUND.sub("", field_html))
    text = _BREAK.sub(" ", text)
    text = _TAG.sub("", text)
    return _SPACE.sub(" ", html.unescape(text)).strip()


def plan(col: Collection, deck_id: int, note_type_id: int, source: Source, targets: Targets, max_notes: int) -> Plan:
    """
    The first `max_notes` notes of the deck and its subdecks, of the note type, whose source field has text and that
    have at least one target field empty that Migaku has not already found nothing for.
    """
    query = col.build_search_string(SearchNode(deck=col.decks.name(deck_id)), f"mid:{note_type_id}")
    nothing_found = _nothing_found(col)
    wanted = []
    for note_id in sorted(col.find_notes(query)):
        note = col.get_note(note_id)
        if _kinds_to_fill(note, note_id, source, targets, nothing_found):
            wanted.append(note_id)
    return Plan(note_ids=wanted[:max_notes], total=len(wanted))


def request_items(col: Collection, note_ids: List[int], source: Source, targets: Targets) -> List[dict]:
    """
    What Migaku is asked for each note: its source text and the kinds whose fields are still empty.
    Notes deleted or filled since the plan are left out.
    """
    nothing_found = _nothing_found(col)
    items = []
    for note_id in note_ids:
        try:
            note = col.get_note(note_id)
        except NotFoundError:
            continue
        kinds = _kinds_to_fill(note, note_id, source, targets, nothing_found)
        if kinds:
            items.append({"noteId": str(note_id), "text": source.text(note), "kinds": kinds})
    return items


def store_audio(results: List[dict], store: Callable[[str, bytes], Optional[str]]) -> None:
    """
    Hands each result's audio file to `store`, which converts it the way every audio file Migaku delivers is converted
    and returns the stored file's name, or None when it could not store it, and puts that name in the result in place
    of the file. Converting takes a while, so this runs away from Anki's main thread, before write_results.

    An audio file that cannot be read becomes None, the same as no audio found. One that could not be stored is left
    out of its result, so the rest of the result is still written and the next run asks for the audio again.
    """
    for result in results:
        if not isinstance(result, dict) or result.get(AUDIO) is None:
            continue
        audio = _audio_file(result[AUDIO])
        if audio is None:
            result[AUDIO] = None
            continue
        try:
            stored = store(*audio)
        except Exception:
            logger.exception("Fill Deck could not store an audio file")
            stored = None
        if stored:
            result[AUDIO] = stored
        else:
            del result[AUDIO]


@dataclass
class Written:
    filled: int
    nothing_found: int
    # None when nothing was written, so no Undo step was added.
    changes: Optional[OpChanges]
    # Audio files store_audio stored that no field took, to be deleted.
    unused_audio: List[str]


def write_results(
    col: Collection, results: List[dict], targets: Targets, requested: List[dict], source: Source, undo_name: str
) -> Written:
    """
    Writes each result into the fields of its note that are still empty, as one Undo step named `undo_name`.
    Only the notes and kinds in `requested`, the items the extension was asked for, are written, so an answer can never
    reach another note or fill more notes than were asked for. A kind Migaku answered with nothing is remembered for
    that note and its source text. Audio must have been through store_audio.

    Run it on Anki's main thread, so nothing else changes these notes between reading and writing them, and the Undo
    step holds only this write.
    """
    asked = {item["noteId"]: (set(item["kinds"]), item["text"]) for item in requested}
    fields = targets.by_kind()
    nothing_found = _nothing_found(col)
    notes = []
    filled = 0
    empty_answers = 0
    used_audio = set()
    for result in results:
        note_id = _note_id(result)
        if note_id is None or str(note_id) not in asked:
            continue
        kinds, text = asked.pop(str(note_id))
        try:
            note = col.get_note(note_id)
        except NotFoundError:
            continue
        if source.text(note) != text:
            continue
        wrote = False
        answered_nothing = False
        for kind, field in fields.items():
            if kind not in kinds or kind not in result or field not in note or not is_empty_field(note[field]):
                continue
            value = _field_value(kind, result[kind])
            if value:
                note[field] = value
                wrote = True
                if kind == AUDIO:
                    used_audio.add(result[kind])
            else:
                nothing_found.setdefault(kind, {})[str(note_id)] = [source.language, text]
                answered_nothing = True
        if wrote:
            notes.append(note)
            filled += 1
        elif answered_nothing:
            empty_answers += 1
    remembered = _existing_notes_only(col, nothing_found)
    # The collection config syncs to AnkiWeb, so it is written only when it changed.
    if remembered != _nothing_found(col):
        col.set_config(NOTHING_FOUND_KEY, remembered)
    changes = None
    if notes:
        undo_entry = col.add_custom_undo_entry(undo_name)
        col.update_notes(notes)
        changes = col.merge_undo_entries(undo_entry)
    return Written(
        filled=filled,
        nothing_found=empty_answers,
        changes=changes,
        unused_audio=sorted(set(stored_audio(results)) - used_audio),
    )


def stored_audio(results: List[dict]) -> List[str]:
    """
    The audio files store_audio stored for these results, which a batch that is not written has to delete.
    """
    return [result[AUDIO] for result in results if isinstance(result, dict) and isinstance(result.get(AUDIO), str)]


def _kinds_to_fill(note, note_id, source, targets, nothing_found) -> List[str]:
    text = source.text(note)
    if not text:
        return []
    return [
        kind
        for kind, field in targets.by_kind().items()
        if field in note
        and is_empty_field(note[field])
        and nothing_found.get(kind, {}).get(str(note_id)) != [source.language, text]
    ]


def _field_value(kind: str, value) -> Optional[str]:
    if kind == AUDIO:
        return f"[sound:{value}]" if isinstance(value, str) and value else None
    if isinstance(value, str) and not is_empty_field(value):
        return value
    return None


def _audio_file(audio) -> Optional[Tuple[str, bytes]]:
    if not isinstance(audio, dict):
        return None
    name = audio.get("fileName")
    if not isinstance(name, str) or not AUDIO_FILE_NAME.fullmatch(name):
        return None
    try:
        data = base64.b64decode(audio.get("data", ""), validate=True)
    # binascii.Error is a ValueError, and a non-ASCII character raises a plain ValueError.
    except (ValueError, TypeError):
        return None
    return (name, data) if data else None


def _existing_notes_only(col: Collection, nothing_found: Dict[str, Dict[str, list]]) -> Dict[str, Dict[str, list]]:
    """
    Drops the notes that no longer exist, since the collection config syncs to AnkiWeb and would otherwise only grow.
    """
    ids = {note_id for notes in nothing_found.values() for note_id in notes}
    existing = {str(note_id) for note_id in col.find_notes(f"nid:{','.join(sorted(ids))}")} if ids else set()
    return {kind: {k: v for k, v in notes.items() if k in existing} for kind, notes in nothing_found.items()}


def _note_id(result) -> Optional[int]:
    if not isinstance(result, dict):
        return None
    try:
        return int(result.get("noteId"))
    except (TypeError, ValueError):
        return None


def _nothing_found(col: Collection) -> Dict[str, Dict[str, list]]:
    stored = col.get_config(NOTHING_FOUND_KEY, {})
    if not isinstance(stored, dict):
        return {}
    return {kind: dict(notes) for kind, notes in stored.items() if kind in KINDS and isinstance(notes, dict)}
