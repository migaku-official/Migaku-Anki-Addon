"""
Finds the notes the user already has for a word, and fills one of them, for the /anki-find-notes and /anki-fill-note
routes.

Migaku's core decides which notes match: it sends an Anki search, and checks the fields of the notes the search finds,
so the rule can change without an add-on update. Filling a note writes the fields Migaku rendered through the same
code that fills a card's own note when the card is sent again.

Errors are answered as codes, which the client turns into text in the user's language.
"""

from anki.collection import Collection
from anki.errors import InvalidInput, NotFoundError, SearchError

from . import add_note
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
    return {"notes": [_found(col, col.get_note(note_id)) for note_id in note_ids[:limit]]}


def _found(col: Collection, note):
    deck_ids = []
    for card in sorted(note.cards(), key=lambda card: card.ord):
        deck_id = card.odid or card.did
        if deck_id not in deck_ids:
            deck_ids.append(deck_id)
    decks = [(deck_id, col.decks.get(deck_id, default=False)) for deck_id in deck_ids]
    return {
        "noteId": note.id,
        "noteTypeId": note.mid,
        "modified": note.mod * 1000,
        "decks": [{"id": deck_id, "name": deck["name"]} for deck_id, deck in decks if deck],
        "fields": [{"name": name, "html": html} for name, html in note.items()],
    }


def parse_fill_request(body: bytes) -> dict:
    """
    Reads an /anki-fill-note request, or raises RequestError naming the part that is wrong.
    """
    request = json_object(body)
    note_id = request.get("noteId")
    if not add_note.is_count(note_id):
        raise invalid("noteId")
    overwrite = request.get("overwrite", False)
    if not isinstance(overwrite, bool):
        raise invalid("overwrite")
    return {
        "note_id": note_id,
        "fields": add_note.parse_fields(request.get("fields"), "fields"),
        "media": add_note.parse_media(request.get("media", []), ""),
        "overwrite": overwrite,
    }


def parse_open_request(body: bytes) -> int:
    """
    The note id of an /anki-open-note request, or raises RequestError naming the part that is wrong.
    """
    note_id = json_object(body).get("noteId")
    if not add_note.is_count(note_id):
        raise invalid("noteId")
    return note_id


def fill_note_by_id(col: Collection, note_id, fields, media, overwrite):
    """
    Writes the given fields into the note with `note_id`, and only those that are empty there unless `overwrite`.
    Returns the answer and Anki's record of what changed, which is None when nothing did.

    The note keeps its deck, note type, tags and the schedule of its cards. A field its note type lacks is left out.
    `overwrite` does not check whether the note changed since the client found it, so a client offering it has to.
    """
    try:
        note = col.get_note(note_id)
    except NotFoundError:
        raise RequestError(410, "note_missing")
    filled, changes = add_note.fill_note(col, note, fields, media, overwrite=overwrite)
    return {"noteId": note.id, "changed": changes is not None, "filledFields": filled}, changes

