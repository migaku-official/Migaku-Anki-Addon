"""
Reads what Migaku needs from the collection to set word status from Anki reviews.

Migaku lists the decks, note types and fields so the user can pick where their words are,
then asks for the cards reviewed in those picks since its last run.
"""

import json
from collections import Counter

from anki.collection import Collection
from anki.errors import DBError

from .review_picks import (
    HOME_DECK_SQL,
    MAX_PICK_TAGS,
    MAX_PICKS,
    MAX_REQUEST_TAGS,
    PickLookup,
    are_pick_tags,
    find_picks,
    have_too_many_tags,
    tagged_sql,
)

FIELD_SEPARATOR = "\x1f"

CARD_TYPES = {0: "NEW", 1: "LEARNING", 2: "REVIEW", 3: "RELEARNING"}

# Anki's review log kinds that are answers: learning, review, relearning and filtered, Grade Now in Anki's browser
# included. Manual (4) is Set Due Date and Forget, and rescheduled (5) is FSRS changing intervals, which Anki versions
# before 5 existed log as 4. Nobody studied then.
STUDY_KINDS = (0, 1, 2, 3)

# A review log row `r` that is an answer inside a run's window. Its parameters are since, until, after_usn and until_usn.
#
# Two cursors, because review time alone misses reviews that sync in late.
# A row made here has usn -1 until it syncs, and its id is its review time, so the time window finds it once.
# A row pulled from AnkiWeb can carry any review time, but it keeps the usn of the sync that uploaded it,
# which is at or above this computer's usn at the time, so the usn window finds it once.
# A full sync breaks both: an upload turns -1 rows into 0, and a download replaces the collection.
# It also changes scm, which the client watches to start again.
STUDIED_IN_WINDOW_SQL = f"""
    r.type IN ({", ".join(str(kind) for kind in STUDY_KINDS)})
    AND ((r.usn = -1 AND r.id > ? AND r.id <= ?) OR (r.usn >= ? AND r.usn < ?))
"""

MAX_PAGE_SIZE = 5000
DEFAULT_PAGE_SIZE = 2000
MAX_SQLITE_INTEGER = 2**63 - 1


def list_decks(col: Collection, include_empty=False, tag=None):
    """
    Returns the decks that hold cards, the note types used in each with card counts, and each note type's fields.
    Card counts cover cards directly in a deck, not in its subdecks.

    With include_empty, for choosing where a new card goes, it also returns every other deck a note can be added to,
    with no cards, and every note type. Filtered decks are left out, since they hold no notes of their own.

    With tag, each deck also says how many of its cards are from Migaku's own notes with that tag.
    """
    is_tagged, tag_parameters = ("0", ()) if tag is None else tagged_sql(tag)
    counts = col.db.all(
        f"""
        SELECT {HOME_DECK_SQL} AS home_deck, n.mid, count(), sum({is_tagged})
        FROM cards AS c
        JOIN notes AS n ON n.id = c.nid
        GROUP BY home_deck, n.mid
        """,
        *tag_parameters,
    )
    deck_names = {deck.id: deck.name for deck in col.decks.all_names_and_ids()}

    decks = {}
    note_types = {}
    tagged_counts = Counter()
    for deck_id, note_type_id, card_count, tagged_count in counts:
        note_type = col.models.get(note_type_id)
        if deck_id not in deck_names or note_type is None:
            continue
        deck = decks.setdefault(
            deck_id,
            {"id": deck_id, "name": deck_names[deck_id], "cardCount": 0, "noteTypeCounts": []},
        )
        deck["cardCount"] += card_count
        tagged_counts[deck_id] += tagged_count
        deck["noteTypeCounts"].append({"id": note_type_id, "cardCount": card_count})
        note_types[note_type_id] = {
            "id": note_type_id,
            "name": note_type["name"],
            "fields": [{"ord": field["ord"], "name": field["name"]} for field in note_type["flds"]],
        }

    if include_empty:
        for deck_id, name in deck_names.items():
            if deck_id not in decks and not col.decks.is_filtered(deck_id):
                decks[deck_id] = {"id": deck_id, "name": name, "cardCount": 0, "noteTypeCounts": []}
        for note_type in col.models.all():
            note_types.setdefault(
                note_type["id"],
                {
                    "id": note_type["id"],
                    "name": note_type["name"],
                    "fields": [{"ord": field["ord"], "name": field["name"]} for field in note_type["flds"]],
                },
            )

    for deck in decks.values():
        deck["noteTypeCounts"].sort(key=lambda entry: -entry["cardCount"])
    if tag is not None:
        for deck_id, deck in decks.items():
            deck["taggedCardCount"] = tagged_counts[deck_id]
    return {
        "decks": sorted(decks.values(), key=lambda deck: deck["name"].casefold()),
        "noteTypes": sorted(note_types.values(), key=lambda note_type: note_type["name"].casefold()),
    }


def reviewed_cards(col: Collection, since, until, after_usn, until_usn, picks, after_card_id, limit):
    """
    Returns one page of the cards in the given picks that the user answered within a run's window, each as it is now.
    A card whose schedule only changed, by Set Due Date, Forget or rescheduling, is left out: its interval can be long
    without the user knowing the word.

    since and until bound the review time of rows made on this computer. after_usn and until_usn bound the sync
    that brought rows from other devices. until_usn defaults to the collection's sync number, and the response returns the
    value it used, for the next pages of the run and as the next run's after_usn. schemaModified changes on every
    full sync, and a client that sees it change starts again from since 0 and after_usn 0.

    Pages are ordered by card id: pass the returned nextAfterCardId as after_card_id for the next one.
    Each pick is a dict with deckId, noteTypeId, tags and fieldNames, as review_picks describes. A card that belongs to
    several picks is returned once, with their places in the list and the fields of all of them. Its deckId is its home deck.
    A pick whose deck is gone or filtered, or whose note type is gone, is reported in missingPicks, and a picked field the
    note type no longer has in missingFields.
    """
    if until_usn is None:
        # Collection.usn() answers -1 on every client, so the synced usn is read from the col table.
        until_usn = col.db.scalar("SELECT usn FROM col")

    found, missing_picks = find_picks(col, picks)
    missing_fields = []
    # The place of each picked field in its note type, for each pick found
    field_ords = {}
    for index, pick in found.items():
        ords = {field["name"]: field["ord"] for field in col.models.get(pick["noteTypeId"])["flds"]}
        field_ords[index] = {name: ords[name] for name in pick["fieldNames"] if name in ords}
        for name in pick["fieldNames"]:
            missing = {"noteTypeId": pick["noteTypeId"], "fieldName": name}
            if name not in ords and missing not in missing_fields:
                missing_fields.append(missing)

    result = {
        "cards": [],
        "nextAfterCardId": None,
        "untilUsn": until_usn,
        "schemaModified": col.db.scalar("SELECT scm FROM col"),
        "missingPicks": missing_picks,
        "missingFields": missing_fields,
    }
    if not found:
        return result

    lookup = PickLookup(found)
    # CROSS JOIN keeps SQLite reading the cards in id order, so a page stops at its last card. HAVING looks a card's
    # reviews up only once a pick has the card, since most cards of a collection are in none.
    # INDEXED BY reads only the card's own reviews. With statistics from when the collection was small, SQLite would
    # choose to read every review of the run's window for each card.
    rows = col.db.all(
        f"""
        {lookup.with_sql}
        SELECT c.id, c.nid, {HOME_DECK_SQL}, n.mid, c.type, c.ivl, {stability_sql(col)}, n.flds, group_concat(tag_lists.id)
        FROM cards AS c
        CROSS JOIN notes AS n ON n.id = c.nid
        CROSS JOIN tag_lists ON {lookup.JOIN_SQL}
        WHERE c.id > ?
        GROUP BY c.id
        HAVING EXISTS (
            SELECT 1 FROM revlog AS r INDEXED BY ix_revlog_cid
            WHERE r.cid = c.id AND {STUDIED_IN_WINDOW_SQL}
        )
        ORDER BY c.id
        LIMIT ?
        """,
        *lookup.parameters,
        after_card_id or 0,
        since,
        until,
        after_usn,
        until_usn,
        limit,
    )

    for card_id, note_id, deck_id, note_type_id, card_type, interval, stability, fields, list_ids in rows:
        values = fields.split(FIELD_SEPARATOR)
        card_picks = lookup.places(deck_id, note_type_id, [int(list_id) for list_id in list_ids.split(",")])
        ords = {name: ord for index in card_picks for name, ord in field_ords[index].items()}
        result["cards"].append(
            {
                "cardId": card_id,
                "noteId": note_id,
                "deckId": deck_id,
                "noteTypeId": note_type_id,
                "picks": card_picks,
                "type": CARD_TYPES.get(card_type, "NEW"),
                "intervalDays": interval,
                "stability": stability,
                # A note saved before its note type gained fields stores fewer values.
                "fields": {name: values[ord] for name, ord in ords.items() if ord < len(values)},
            }
        )

    if len(rows) == limit:
        result["nextAfterCardId"] = rows[-1][0]
    return result


def stability_sql(col: Collection):
    """
    Returns the SQL that reads a card's FSRS stability in days, or NULL while FSRS is off.
    A card keeps the memory state FSRS gave it after FSRS is turned off, and that stability no longer describes the card.
    Anki versions without FSRS have no extract_fsrs_variable function.
    """
    if not col.get_config("fsrs", False):
        return "NULL"
    try:
        col.db.scalar("SELECT extract_fsrs_variable('', 's')")
    except DBError:
        return "NULL"
    return "extract_fsrs_variable(c.data, 's')"


def parse_reviewed_cards_request(body):
    """
    Reads and checks the JSON body of a reviewed-cards request, raising ValueError with a message for the caller.
    """
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("The body must be JSON.")
    if not isinstance(data, dict):
        raise ValueError("The body must be a JSON object.")

    since = whole_number(data.get("since"), "since")
    until = whole_number(data.get("until"), "until")
    if since > until:
        raise ValueError("since must not be after until.")

    after_usn = whole_number(data.get("afterUsn"), "afterUsn")
    until_usn = optional(data, "untilUsn")
    if until_usn is not None and after_usn > until_usn:
        raise ValueError("afterUsn must not be after untilUsn.")

    limit = optional(data, "limit")
    if limit is None:
        limit = DEFAULT_PAGE_SIZE
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")

    picks = data.get("picks")
    if not isinstance(picks, list) or not 1 <= len(picks) <= MAX_PICKS:
        raise ValueError(f"picks must be a list of 1 to {MAX_PICKS} picks.")

    picks = [parse_pick(pick) for pick in picks]
    if have_too_many_tags(picks):
        raise ValueError(f"picks must not name more than {MAX_REQUEST_TAGS} tags together.")

    return {
        "since": since,
        "until": until,
        "after_usn": after_usn,
        "until_usn": until_usn,
        "picks": picks,
        "after_card_id": optional(data, "afterCardId"),
        "limit": limit,
    }


def parse_pick(pick):
    if not isinstance(pick, dict):
        raise ValueError("Each pick must be an object.")
    field_names = pick.get("fieldNames")
    if not isinstance(field_names, list) or not all(isinstance(name, str) for name in field_names):
        raise ValueError("fieldNames must be a list of field names.")
    tags = pick.get("tags", [])
    if not are_pick_tags(tags):
        raise ValueError(f"tags must be a list of up to {MAX_PICK_TAGS} whole tags.")
    return {
        "deckId": optional(pick, "deckId"),
        "noteTypeId": whole_number(pick.get("noteTypeId"), "noteTypeId"),
        "tags": tags,
        "fieldNames": field_names,
    }


def optional(data, name):
    value = data.get(name)
    return None if value is None else whole_number(value, name)


def whole_number(value, name):
    # bool is a subclass of int, and true is not an id.
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_SQLITE_INTEGER:
        raise ValueError(f"{name} must be a whole number.")
    return value
