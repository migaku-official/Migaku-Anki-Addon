"""
Finds or creates the deck a Migaku deck is sent to, for the /anki-decks route.
"""

import json

from anki.collection import Collection
from anki.errors import FilteredDeckError

from .request_error import RequestError, invalid


def parse_deck_request(body: bytes) -> dict:
    """
    The deck name of a request and whether to create a missing deck, or raises RequestError.

    Anki accepts any name and calls an empty one, or an empty part between `::`, "blank", so those are refused here.
    """
    try:
        request = json.loads(body)
    except ValueError:
        raise invalid("body")
    name = request.get("name") if isinstance(request, dict) else None
    if not isinstance(name, str) or any(_is_blank(part) for part in name.split("::")):
        raise invalid("name")
    create = request.get("create", True)
    if not isinstance(create, bool):
        raise invalid("create")
    return {"name": name, "create": create}


def _is_blank(part: str) -> bool:
    """
    Whether a part of a deck name has nothing but spaces and `:`, which Anki trims from its ends.
    """
    return not part.replace(":", "").strip()


def deck_for_name(col: Collection, name, create=True):
    """
    The deck Anki matches to `name`, in any case and with `::` for subdecks, or a new normal deck with that name.
    Without `create`, a name Anki has no deck for answers None as the deck and changes nothing.
    Returns the answer and Anki's record of what changed, which is None when the deck was there.

    A filtered deck holds no notes or decks of its own, so a name matching one is refused, and so is creating a deck
    under one.
    """
    existing = col.decks.id_for_name(name)
    if existing is not None:
        deck = col.decks.get(existing)
        if deck.get("dyn"):
            raise RequestError(400, "deck_filtered")
        return {"deckId": existing, "name": deck["name"], "created": False}, None
    if not create:
        return {"deckId": None}, None
    try:
        added = col.decks.add_normal_deck_with_name(name)
    except FilteredDeckError:
        raise RequestError(400, "deck_filtered")
    return {"deckId": added.id, "name": col.decks.get(added.id)["name"], "created": True}, added
