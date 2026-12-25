"""
Finds the note a Migaku card already has in the collection, so a card sent to Anki again reaches that note.
"""

import re

from anki.collection import Collection

from .card_tag import CARD_TAG_PATTERN

# The card's tag finds the note when another app added it with a GUID of its own.
CARD_TAG = re.compile(CARD_TAG_PATTERN)
STORED_CARD_TAG = re.compile(rf"(?<= )(?ai:{CARD_TAG_PATTERN})(?= )")


def existing_note_id(col: Collection, guid, tags):
    """
    The id of the note a card with this GUID and these tags already has, or None when the collection has none.

    It is the note with its GUID, or else the one with its card tag, and the oldest when several match.
    """
    by_guid = col.db.scalar("SELECT min(id) FROM notes WHERE guid = ?", guid)
    if by_guid is not None:
        return by_guid
    card_tag = next((tag.lower() for tag in tags if CARD_TAG.fullmatch(tag)), None)
    if card_tag is None:
        return None
    # LIKE also finds a longer tag or one with a letter from another alphabet, so each stored tag is compared again.
    candidates = col.db.execute("SELECT id, tags FROM notes WHERE tags LIKE ? ORDER BY id", f"% {card_tag} %")
    for note_id, stored in candidates:
        if card_tag in (tag.lower() for tag in STORED_CARD_TAG.findall(stored)):
            return note_id
    return None
