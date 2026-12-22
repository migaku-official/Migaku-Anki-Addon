"""
The picks a request about Anki reviews names, and the cards that belong to them.

A pick is a note type in one deck, or, without a deck, Migaku's own notes of that note type wherever the user keeps
them. It can also name tags its notes must have. The word status and study days routes read picks the same way, so a word
marked from a review and the day of that review always come from the same cards.
"""

import re
from collections import defaultdict

from anki.collection import Collection

from .card_tag import CARD_TAG_PATTERN

MAX_PICKS = 500
MAX_PICK_TAGS = 10
# How many tags the picks of one request can name together, a list several picks share counted once. Each is compared
# with the tags of every card a run looks at, so a request with hundreds of them would hold Anki for many seconds.
MAX_REQUEST_TAGS = 20
MAX_TAG_LENGTH = 200

# Anki stores a note's tags between spaces, and SQLite reads neither a NUL nor half of a surrogate pair as written.
NOT_IN_A_TAG = re.compile(r"[\s\0\ud800-\udfff]")

# A card sitting in a filtered deck belongs to its home deck, because that is the deck the user picked.
HOME_DECK_SQL = "CASE WHEN c.odid != 0 THEN c.odid ELSE c.did END"

# Whether note `n` is one of Migaku's own. REGEXP is Anki's, in the syntax of Rust's regex crate.
MIGAKU_NOTE_SQL = f"n.tags REGEXP '(?i-u) {CARD_TAG_PATTERN} '"

# Stands for every deck among a query's picks. No deck has a negative id.
ANY_DECK = -1


def find_picks(col: Collection, picks):
    """
    Returns the picks whose deck and note type are in the collection, each under its place in `picks`, and what
    identifies each of the others, once.
    A filtered deck cannot be picked, since its cards count toward their home decks.
    """
    found = {}
    missing = []
    for index, pick in enumerate(picks):
        deck_id = pick["deckId"]
        deck = None if deck_id is None else col.decks.get(deck_id, default=False)
        deck_found = deck_id is None or (deck and not deck["dyn"])
        if deck_found and col.models.get(pick["noteTypeId"]) is not None:
            found[index] = pick
            continue
        identity = {name: pick[name] for name in ("deckId", "noteTypeId", "tags") if pick[name] not in (None, [])}
        if identity not in missing:
            missing.append(identity)
    return found, missing


class PickLookup:
    """
    Finds the picks a card belongs to, for the picks `find_picks` found.

    A query starts with `with_sql` and joins `tag_lists` on `JOIN_SQL` after card `c` and its note `n`, which gives one
    row for each list of tags that brings the card into a pick. The picks themselves are looked up by index, so hundreds
    of picks need no more reads of the collection than a few.
    """

    JOIN_SQL = f"""
        (
            ({HOME_DECK_SQL}, n.mid, tag_lists.id) IN picks
            OR (({ANY_DECK}, n.mid, tag_lists.id) IN picks AND {MIGAKU_NOTE_SQL})
        )
        AND NOT EXISTS (
            SELECT 1 FROM list_tags
            WHERE list_tags.list_id = tag_lists.id AND n.tags NOT LIKE list_tags.pattern ESCAPE '\\'
        )
    """

    def __init__(self, found):
        lists = {}
        self._places = defaultdict(list)
        for place, pick in found.items():
            # Picks in one deck and in every deck never share a list, since only the latter need Migaku's own notes.
            list_id = lists.setdefault((_deck_key(pick) == ANY_DECK, _tag_patterns(pick["tags"])), len(lists))
            self._places[_deck_key(pick), pick["noteTypeId"], list_id].append(place)
        tags = [(list_id, pattern) for (_, patterns), list_id in lists.items() for pattern in patterns]
        self.with_sql = f"""
            WITH picks(deck_id, note_type_id, list_id) AS ({_rows_sql(self._places, 3)}),
            tag_lists(id) AS ({_rows_sql(lists, 1)}),
            list_tags(list_id, pattern) AS ({_rows_sql(tags, 2)})
        """
        self.parameters = [
            *(value for key in self._places for value in key),
            *lists.values(),
            *(value for row in tags for value in row),
        ]

    def places(self, deck_id, note_type_id, list_ids):
        """
        The places, in order, of the picks that hold a card of this home deck and note type, whose note has the tags of
        the lists `list_ids`.
        """
        return sorted(
            place
            for list_id in list_ids
            for deck in (deck_id, ANY_DECK)
            for place in self._places.get((deck, note_type_id, list_id), ())
        )


def tagged_sql(tag):
    """
    Whether note `n` is one of Migaku's own and carries `tag`, as SQL with its parameters: the notes a pick without a
    deck that names the tag covers.
    """
    return f"n.tags LIKE ? ESCAPE '\\' AND {MIGAKU_NOTE_SQL}", _tag_patterns([tag])


def _tag_patterns(tags):
    """
    The LIKE pattern of each tag. Anki stores a note's tags between spaces and finds them without case. LIKE does that
    for the letters a to z, the only ones in Migaku's tags.
    """
    return tuple(sorted({f"% {_escape_like(tag)} %" for tag in tags}))


def _deck_key(pick):
    return ANY_DECK if pick["deckId"] is None else pick["deckId"]


def _rows_sql(rows, columns):
    if not rows:
        return f"SELECT {', '.join(['NULL'] * columns)} WHERE 0"
    row = f"({', '.join('?' * columns)})"
    return f"VALUES {', '.join([row] * len(rows))}"


def _escape_like(text):
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def are_pick_tags(tags):
    """
    Whether `tags` is a list a pick can name: whole tags without whitespace, at most MAX_PICK_TAGS of them.
    """
    return (
        isinstance(tags, list)
        and len(tags) <= MAX_PICK_TAGS
        and all(isinstance(tag, str) and _is_pick_tag(tag) for tag in tags)
    )


def _is_pick_tag(tag):
    return 0 < len(tag) <= MAX_TAG_LENGTH and not NOT_IN_A_TAG.search(tag)


def have_too_many_tags(picks):
    return sum(len(tags) for tags in {frozenset(pick["tags"]) for pick in picks}) > MAX_REQUEST_TAGS
