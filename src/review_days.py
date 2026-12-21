"""
Finds the days the user studied in Anki, for Migaku's calendar.

A day counts when Anki logged a review of a card in one of the user's picks: an answer while learning, reviewing,
relearning or in a filtered deck, Grade Now in Anki's browser included, since it writes ordinary answers. Set Due Date,
Forget and rescheduling are left out, since nobody studied then.
Days are Migaku's dates, which start 4 hours after midnight, so a review just after midnight belongs to the day before.
"""

from datetime import datetime, timezone

from anki.collection import Collection

from .migaku_day import migaku_day
from .request_error import invalid, json_object
from .review_data import HOME_DECK_SQL, MAX_PICKS, MAX_SQLITE_INTEGER

# UTC offsets are whole quarter hours, so a quarter hour of real time falls on one Migaku date. Since 2000 the only
# exceptions in the time zone database are a few past clock changes at one minute after midnight.
QUARTER_HOUR_MS = 15 * 60 * 1000

# Anki's review log kinds: learning, review, relearning and filtered. Manual (4) and rescheduled (5) are not studying.
STUDY_KINDS = (0, 1, 2, 3)


def review_days(col: Collection, since, until, after_usn, until_usn, picks):
    """
    The Migaku dates, oldest first as "YYYY-MM-DD", with a review of a card whose home deck and note type are one of
    `picks`, found the way the reviewed-cards route finds reviews: one made on this computer by its review time,
    `since < time <= until` in milliseconds, and one synced in from another device by the sync that brought it,
    `after_usn <= usn < until_usn`. `until_usn` defaults to the collection's sync number, and the answer returns the
    value used, for the next run's `after_usn`. A pick whose deck is gone or filtered, or whose note type is gone, is
    reported in missingPicks.
    """
    if until_usn is None:
        # Collection.usn() answers -1 on every client, so the synced usn is read from the col table.
        until_usn = col.db.scalar("SELECT usn FROM col")

    missing_picks = []
    keys = []
    for pick in picks:
        key = (pick["deckId"], pick["noteTypeId"])
        deck = col.decks.get(key[0], default=False)
        if not deck or deck["dyn"] or col.models.get(key[1]) is None:
            missing = {"deckId": key[0], "noteTypeId": key[1]}
            if missing not in missing_picks:
                missing_picks.append(missing)
        else:
            keys.append(key)

    result = {
        "days": [],
        "untilUsn": until_usn,
        "schemaModified": col.db.scalar("SELECT scm FROM col"),
        "missingPicks": missing_picks,
    }
    if not keys:
        return result

    pick_values = ", ".join("(?, ?)" for _ in keys)
    kinds = ", ".join(str(kind) for kind in STUDY_KINDS)
    # CROSS JOIN keeps SQLite reading the review log first, through its usn index for the two windows, so a run reads
    # only the reviews in its window rather than every review of every picked card.
    quarter_hours = col.db.list(
        f"""
        WITH picks(deck_id, note_type_id) AS (VALUES {pick_values})
        SELECT DISTINCT r.id / {QUARTER_HOUR_MS}
        FROM revlog AS r
        CROSS JOIN cards AS c ON c.id = r.cid
        CROSS JOIN notes AS n ON n.id = c.nid
        JOIN picks ON picks.deck_id = {HOME_DECK_SQL} AND picks.note_type_id = n.mid
        WHERE r.type IN ({kinds})
          AND ((r.usn = -1 AND r.id > ? AND r.id <= ?) OR (r.usn >= ? AND r.usn < ?))
        """,
        *[value for key in keys for value in key],
        since,
        until,
        after_usn,
        until_usn,
    )
    days = {
        migaku_day(datetime.fromtimestamp(quarter * QUARTER_HOUR_MS / 1000, timezone.utc)) for quarter in quarter_hours
    }
    result["days"] = [day.isoformat() for day in sorted(days)]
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

    return {
        "since": since,
        "until": until,
        "after_usn": after_usn,
        "until_usn": until_usn,
        "picks": [
            {
                "deckId": whole_number(pick.get("deckId"), f"picks[{index}].deckId"),
                "noteTypeId": whole_number(pick.get("noteTypeId"), f"picks[{index}].noteTypeId"),
            }
            for index, pick in enumerate(picks)
        ],
    }


def whole_number(value, part):
    # bool is a subclass of int, and true is not an id.
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_SQLITE_INTEGER:
        raise invalid(part)
    return value
