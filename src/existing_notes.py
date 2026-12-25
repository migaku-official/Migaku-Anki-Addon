"""
Finds the notes the user already has for a word, for the /anki-find-notes route, and reads the requests of
/anki-open-notes, which shows them.

Migaku's core decides which notes match: it sends an Anki search, and checks the fields of the notes the search finds,
so the rule can change without an add-on update.

Errors are answered as codes, which the client turns into text in the user's language.
"""

from anki.collection import Collection
from anki.errors import InvalidInput, SearchError
from anki.utils import ids2str

from . import add_note
from .request_error import RequestError, invalid, json_object
from .review_picks import HOME_DECK_SQL

DEFAULT_FOUND = 20
MAX_FOUND = 100


def parse_find_request(body: bytes) -> dict:
    """
    Reads an /anki-find-notes request, or raises RequestError naming the part that is wrong.

    An empty search would find every note, so it is refused.
    """
    request = json_object(body)
    search = request.get("search")
    if not isinstance(search, str) or not search.strip():
        raise invalid("search")
    limit = request.get("limit", DEFAULT_FOUND)
    if not add_note.is_whole(limit) or not 1 <= limit <= MAX_FOUND:
        raise invalid("limit")
    return {"search": search, "limit": limit}


def find_notes(col: Collection, search, limit):
    """
    The notes Anki's search finds, most recently changed first, at most `limit` of them, each with every field as
    stored and the decks its cards are in. A card in a filtered deck counts toward its home deck.
    """
    try:
        note_ids = col.find_notes(search, order="n.mod desc, n.id desc")
    except (InvalidInput, SearchError) as error:
        raise RequestError(400, "invalid_search", message=str(error))
    note_ids = note_ids[:limit]
    decks = _home_decks(col, note_ids)
    return {"notes": [_found(col.get_note(note_id), decks[note_id]) for note_id in note_ids]}


def _found(note, decks):
    return {
        "noteId": note.id,
        "noteTypeId": note.mid,
        "modified": note.mod * 1000,
        "decks": decks,
        "fields": [{"name": name, "html": html} for name, html in note.items()],
    }


def _home_decks(col: Collection, note_ids):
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


def parse_open_request(body: bytes) -> list:
    """
    The note ids of an /anki-open-notes request, or raises RequestError naming the part that is wrong.
    """
    note_ids = json_object(body).get("noteIds")
    if not isinstance(note_ids, list) or not 1 <= len(note_ids) <= MAX_FOUND:
        raise invalid("noteIds")
    if not all(add_note.is_count(note_id) for note_id in note_ids):
        raise invalid("noteIds")
    return note_ids
