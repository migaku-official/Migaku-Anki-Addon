"""
Where the add-on would put the next Migaku card, so Migaku's card creator can start there before the user chooses.
"""

from anki.collection import Collection

from .note_fields import is_migaku_note_type

DEFAULT_DECK_ID = 1


def default_choice(col: Collection, deck_id, note_type_id):
    """
    Returns defaultDeckId and defaultNoteTypeId: the deck and note type the add-on keeps for its Add window, or both
    None unless the note type is a Migaku one and a note can still be added to the deck.

    The add-on fills them from whatever Anki used last until the user chooses, so only a Migaku note type, under any
    name, shows that the pair is where the user's Migaku cards go. After the user deletes that deck the add-on falls
    back to the Default deck, so an empty Default deck, which Anki hides, counts as no deck.
    """
    deck_id, note_type_id = _as_id(deck_id), _as_id(note_type_id)
    note_type = col.models.get(note_type_id)
    # default=False, or a deleted deck's id would answer with the Default deck
    deck = col.decks.get(deck_id, default=False)
    if not note_type or not is_migaku_note_type(note_type) or not deck or deck["dyn"] or _is_empty_default(col, deck):
        return {"defaultDeckId": None, "defaultNoteTypeId": None}
    return {"defaultDeckId": deck_id, "defaultNoteTypeId": note_type_id}


def _is_empty_default(col: Collection, deck) -> bool:
    return deck["id"] == DEFAULT_DECK_ID and col.decks.card_count(DEFAULT_DECK_ID, include_subdecks=False) == 0


def _as_id(value):
    """
    An id as an int, also when the config holds it as a string, or None for anything that is not one.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
