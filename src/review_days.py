"""
Finds when the user studied in Anki, for Migaku's calendar.

A review counts when Anki logged it for a card in one of the user's picks: an answer while learning, reviewing,
relearning or in a filtered deck, Grade Now in Anki's browser included, since it writes ordinary answers. Set Due Date,
Forget and rescheduling are left out, since nobody studied then.
The answer is the quarter hours with a review, not dates, so Migaku turns them into its own days in one place.
"""

from anki.collection import Collection

from .request_error import invalid, json_object
from .review_data import MAX_SQLITE_INTEGER, STUDIED_IN_WINDOW_SQL
from .review_picks import MAX_PICKS, PickLookup, are_pick_tags, find_picks, have_too_many_tags

# UTC offsets are whole quarter hours, so a quarter hour of real time falls on one local date in any time zone. Since
# 2000 the only exceptions in the time zone database are a few past clock changes at one minute after midnight.
QUARTER_HOUR_MS = 15 * 60 * 1000


def review_days(col: Collection, since, until, after_usn, until_usn, picks):
    """
    The start of each quarter hour, in milliseconds and oldest first, with a review of a card in one of `picks`, as
    review_picks describes them, found the way the reviewed-cards route finds reviews: one made on this computer by its
    review time, `since < time <= until` in milliseconds, and one synced in from another device by the sync that brought
    it, `after_usn <= usn < until_usn`. `until_usn` defaults to the collection's sync number, and the answer returns the
    value used, for the next run's `after_usn`. A pick whose deck is gone or filtered, or whose note type is gone, is
    reported in missingPicks.
    """
    if until_usn is None:
        # Collection.usn() answers -1 on every client, so the synced usn is read from the col table.
        until_usn = col.db.scalar("SELECT usn FROM col")

    found, missing_picks = find_picks(col, picks)
    result = {
        "quarterHours": [],
        "untilUsn": until_usn,
        "schemaModified": col.db.scalar("SELECT scm FROM col"),
        "missingPicks": missing_picks,
    }
    if not found:
        return result

    lookup = PickLookup(found)
    window = [since, until, after_usn, until_usn]
    # CROSS JOIN keeps SQLite starting from the cards in the window, which the review log's usn index finds, so a later
    # run reads only those. Each card is looked up once rather than once per review, which a first run would feel.
    quarter_hours = col.db.list(
        f"""
        {lookup.with_sql},
        studied(card_id) AS (SELECT DISTINCT r.cid FROM revlog AS r WHERE {STUDIED_IN_WINDOW_SQL})
        SELECT DISTINCT r.id / {QUARTER_HOUR_MS}
        FROM revlog AS r
        WHERE {STUDIED_IN_WINDOW_SQL}
          AND r.cid IN (
            SELECT c.id
            FROM studied
            CROSS JOIN cards AS c ON c.id = studied.card_id
            CROSS JOIN notes AS n ON n.id = c.nid
            CROSS JOIN tag_lists ON {lookup.JOIN_SQL}
          )
        """,
        *lookup.parameters,
        *window,
        *window,
    )
    result["quarterHours"] = sorted(quarter * QUARTER_HOUR_MS for quarter in quarter_hours)
    return result


def parse_review_days_request(body):
    """
    Reads and checks the JSON body of a review-days request, raising RequestError naming the part that is wrong.
    """
    data = json_object(body)
    since = whole_number(data.get("since"), "since")
    until = whole_number(data.get("until"), "until")
    if since > until:
        raise invalid("until")
    after_usn = whole_number(data.get("afterUsn", 0), "afterUsn")
    until_usn = data.get("untilUsn")
    if until_usn is not None:
        until_usn = whole_number(until_usn, "untilUsn")
        if after_usn > until_usn:
            raise invalid("untilUsn")

    picks = data.get("picks")
    if not isinstance(picks, list) or not 1 <= len(picks) <= MAX_PICKS:
        raise invalid("picks")
    for index, pick in enumerate(picks):
        if not isinstance(pick, dict):
            raise invalid(f"picks[{index}]")
        if not are_pick_tags(pick.get("tags", [])):
            raise invalid(f"picks[{index}].tags")

    picks = [
        {
            "deckId": None if pick.get("deckId") is None else whole_number(pick["deckId"], f"picks[{index}].deckId"),
            "noteTypeId": whole_number(pick.get("noteTypeId"), f"picks[{index}].noteTypeId"),
            "tags": pick.get("tags", []),
        }
        for index, pick in enumerate(picks)
    ]
    if have_too_many_tags(picks):
        raise invalid("picks")

    return {
        "since": since,
        "until": until,
        "after_usn": after_usn,
        "until_usn": until_usn,
        "picks": picks,
    }


def whole_number(value, part):
    # bool is a subclass of int, and true is not an id.
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_SQLITE_INTEGER:
        raise invalid(part)
    return value
