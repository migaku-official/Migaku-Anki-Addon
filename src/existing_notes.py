"""
Finds the notes the user already has for a word, for the /anki-find-notes route, and reads the requests of
/anki-open-notes, which shows them.

Migaku's core decides which notes match: it sends an Anki search, and checks the fields of the notes the search finds,
so the rule can change without an add-on update.

Errors are answered as codes, which the client turns into text in the user's language.
"""

from anki.collection import Collection
from anki.errors import InvalidInput, SearchError

from . import add_note
from .card_notes import home_decks
from .request_error import RequestError, invalid, json_object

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
    decks = home_decks(col, note_ids)
    return {"notes": [_found(col.get_note(note_id), decks[note_id]) for note_id in note_ids]}


def _found(note, decks):
    return {
        "noteId": note.id,
        "noteTypeId": note.mid,
        "modified": note.mod * 1000,
        "decks": decks,
        "fields": [{"name": name, "html": html} for name, html in note.items()],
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
