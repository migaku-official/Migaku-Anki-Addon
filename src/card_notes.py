"""
Finds the notes Migaku cards already have in the collection, and the decks those notes are in.

A card sent to Anki again has to reach the note it already has, so every route that asks for a card's note uses the
lookup here.
"""

import re

from anki.collection import Collection
from anki.utils import ids2str

from .card_tag import CARD_TAG_PATTERN, CARD_TAG_PREFIX
from .request_error import RequestError, invalid, json_object
from .review_picks import HOME_DECK_SQL

# A client asks about a whole Migaku deck in pages of this size, and each page is one task on Anki's main thread.
MAX_CARD_NOTES = 1000

# The card's tag finds the note when another app added it with a GUID of its own.
CARD_TAG = re.compile(CARD_TAG_PATTERN)
STORED_CARD_TAG = re.compile(rf"(?<= )(?ai:{CARD_TAG_PATTERN})(?= )")


def parse_card_notes_request(body: bytes) -> list:
    """
    Reads an /anki-card-notes request, or raises RequestError naming the part that is wrong.
    """
    notes = json_object(body).get("notes")
    if not isinstance(notes, list) or not notes:
        raise invalid("notes")
    if len(notes) > MAX_CARD_NOTES:
        raise RequestError(413, "too_large", maxNotes=MAX_CARD_NOTES)
    return [_parse_entry(entry, f"notes[{index}]") for index, entry in enumerate(notes)]


def _parse_entry(entry, part):
    if not isinstance(entry, dict):
        raise invalid(part)
    return parse_guid_and_tags(entry, part + ".")


def parse_guid_and_tags(note: dict, prefix):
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


def find_card_notes(col: Collection, notes):
    """
    The note and its decks for each GUID and tags in `notes`, in order, with None for a card that has no note.
    """
    note_ids = existing_note_ids(col, notes)
    decks = home_decks(col, {note_id for note_id in note_ids if note_id is not None})
    return {
        "notes": [None if note_id is None else {"noteId": note_id, "decks": decks[note_id]} for note_id in note_ids]
    }


def existing_note_ids(col: Collection, notes):
    """
    The id of the note each GUID and tags in `notes` already has, in order, or None where the collection has none.

    A card's note is the one with its GUID, or else the one with its card tag, and the oldest when several match.
    The notes table is read at most twice, however many notes are asked for.
    """
    guids = list({guid for guid, _ in notes})
    marks = ",".join("?" * len(guids))
    by_guid = dict(col.db.all(f"SELECT guid, min(id) FROM notes WHERE guid IN ({marks}) GROUP BY guid", *guids))
    card_tags = [None if guid in by_guid else _card_tag(tags) for guid, tags in notes]
    by_tag = _oldest_note_by_tag(col, {tag.lower() for tag in card_tags if tag is not None})
    return [by_guid.get(guid) or (tag and by_tag.get(tag.lower())) for (guid, _), tag in zip(notes, card_tags)]


def _card_tag(tags):
    return next((tag for tag in tags if CARD_TAG.fullmatch(tag)), None)


def _oldest_note_by_tag(col: Collection, wanted):
    if not wanted:
        return {}
    # A single tag is matched in the database, so adding one note does not fetch the tags of every Migaku note.
    pattern = next(iter(wanted)) if len(wanted) == 1 else f"{CARD_TAG_PREFIX}%"
    found = {}
    for note_id, tags in col.db.execute("SELECT id, tags FROM notes WHERE tags LIKE ? ORDER BY id", f"% {pattern} %"):
        for tag in STORED_CARD_TAG.findall(tags):
            if tag.lower() in wanted:
                found.setdefault(tag.lower(), note_id)
    return found


def home_decks(col: Collection, note_ids):
    """
    The decks the cards of each note are in, by note id: each deck once, in the order of the note's cards.

    A card in a filtered deck counts toward its home deck, and a deck the collection no longer has is left out.
    """
    deck_ids = {note_id: [] for note_id in note_ids}
    cards = col.db.execute(
        f"SELECT c.nid, {HOME_DECK_SQL} FROM cards AS c WHERE c.nid IN {ids2str(note_ids)} ORDER BY c.nid, c.ord"
    )
    for note_id, deck_id in cards:
        if deck_id not in deck_ids[note_id]:
            deck_ids[note_id].append(deck_id)
    decks = {deck_id: col.decks.get(deck_id, default=False) for ids in deck_ids.values() for deck_id in ids}
    return {
        note_id: [{"id": deck_id, "name": decks[deck_id]["name"]} for deck_id in ids if decks[deck_id]]
        for note_id, ids in deck_ids.items()
    }
