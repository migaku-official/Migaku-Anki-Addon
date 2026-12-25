"""
Reads and checks what the word status and study days requests have in common, the time to look at and the user's picks,
and raises RequestError naming the part that is wrong.
"""

from .request_error import invalid

MAX_PICKS = 500
MAX_SQLITE_INTEGER = 2**63 - 1


def parse_window_and_picks(data: dict) -> dict:
    """
    The window of a run and its picks, by the argument names `reviewed_cards` and `review_days` take them under.
    """
    since = whole_number(data.get("since"), "since")
    until = whole_number(data.get("until"), "until")
    if since > until:
        raise invalid("until")
    after_usn = whole_number(data.get("afterUsn", 0), "afterUsn")
    until_usn = optional_number(data.get("untilUsn"), "untilUsn")
    if until_usn is not None and after_usn > until_usn:
        raise invalid("untilUsn")

    picks = data.get("picks")
    if not isinstance(picks, list) or not 1 <= len(picks) <= MAX_PICKS:
        raise invalid("picks")
    return {
        "since": since,
        "until": until,
        "after_usn": after_usn,
        "until_usn": until_usn,
        "picks": [_parse_pick(pick, f"picks[{index}]") for index, pick in enumerate(picks)],
    }


def _parse_pick(pick, part):
    if not isinstance(pick, dict):
        raise invalid(part)
    return {
        "deckId": optional_number(pick.get("deckId"), f"{part}.deckId"),
        "noteTypeId": whole_number(pick.get("noteTypeId"), f"{part}.noteTypeId"),
        "tags": list_of_text(pick.get("tags", []), f"{part}.tags"),
    }


def optional_number(value, part):
    return None if value is None else whole_number(value, part)


def whole_number(value, part):
    # bool is a subclass of int, and true is not an id.
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_SQLITE_INTEGER:
        raise invalid(part)
    return value


def list_of_text(value, part):
    if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
        raise invalid(part)
    return value
