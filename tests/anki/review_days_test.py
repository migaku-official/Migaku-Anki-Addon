"""
Checks which reviews count as studying in Anki, and the quarter hours they are answered as, against a real collection.
Needs Anki's Python package: run it with a Python that has `anki` installed, for example
`pip install anki==26.9.5`, then `python tests/anki/review_days_test.py`.
"""

import importlib
import json
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

from anki.collection import Collection

addon = types.ModuleType("addon")
addon.__path__ = [str(Path(__file__).parents[2] / "src")]
sys.modules["addon"] = addon
review_days = importlib.import_module("addon.review_days")
RequestError = importlib.import_module("addon.request_error").RequestError

TOKYO = timezone(timedelta(hours=9))


def ms(year, month, day, hour, minute=0):
    return int(datetime(year, month, day, hour, minute, tzinfo=TOKYO).timestamp() * 1000)


col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
cloze = col.models.by_name("Cloze")
words = col.decks.id("Words")
other = col.decks.id("Other")


def add(model, deck_id, **fields):
    note = col.new_note(model)
    for name, value in fields.items():
        note[name] = value
    col.add_note(note, deck_id)
    return note.cards()[0].id


def log(card_id, review_time, kind=1, usn=-1):
    """
    A review log row as Anki writes one: its id is the review time in milliseconds, `kind` is learning (0), review
    (1), relearning (2), filtered (3), manual (4) or rescheduled (5), and `usn` is -1 until it syncs.
    """
    col.db.execute(
        "INSERT INTO revlog (id, cid, usn, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, ?, 3, 1, 0, 2500, 5000, ?)",
        review_time,
        card_id,
        usn,
        kind,
    )


# This collection last synced at usn 7.
col.db.execute("UPDATE col SET usn = 7")

word = add(basic, words, Front="学ぶ", Back="to learn")
log(word, ms(2026, 12, 20, 10))
log(word, ms(2026, 12, 21, 1))
log(word, ms(2026, 12, 21, 5), kind=0)
# A review seven minutes into a quarter hour is answered as the quarter hour's start, and two reviews in one quarter
# hour as one.
log(word, ms(2026, 12, 22, 10, 7))
log(word, ms(2026, 12, 22, 10, 14))
log(word, ms(2026, 12, 22, 10, 20))
log(add(basic, words, Front="夜", Back="night"), ms(2026, 12, 13, 1))
# Changed by hand and rescheduled: nobody studied.
log(word, ms(2026, 12, 18, 10), kind=4)
log(word, ms(2026, 12, 17, 10), kind=5)

log(add(basic, other, Front="他", Back="other"), ms(2026, 12, 16, 10))
log(add(cloze, words, Text="{{c1::雲}}"), ms(2026, 12, 14, 10))

# A card studied in a filtered deck counts toward its home deck.
in_filtered = add(basic, words, Front="濾", Back="filtered")
col.decks.new_filtered("Cram")
col.db.execute("UPDATE cards SET odid = did, did = ? WHERE id = ?", col.decks.id_for_name("Cram"), in_filtered)
log(in_filtered, ms(2026, 12, 15, 10), kind=3)

# This computer's reviews are found by time, since < time <= until: not at since, but at until.
log(word, ms(2026, 12, 11, 4))
log(word, ms(2026, 12, 23, 10))
log(word, ms(2026, 12, 10, 10))

# A phone's review synced in long after it was made is found by the sync that brought it, at or after afterUsn and
# before untilUsn, whatever its review time.
log(word, ms(2026, 11, 2, 10), usn=5)
log(word, ms(2026, 11, 3, 10), usn=4)
log(word, ms(2026, 11, 4, 10), usn=7)
# A synced review is found only by its usn, never by its review time, even when that falls inside the time window.
log(word, ms(2026, 12, 19, 10), usn=8)



def pick_of(deck_id, *tags):
    return {"deckId": deck_id, "noteTypeId": basic["id"], "tags": list(tags)}


def identity(pick):
    return {"deckId": pick["deckId"], "noteTypeId": pick["noteTypeId"]}


pick = pick_of(words)
gone = pick_of(999)
# A filtered deck cannot be picked: its cards count toward their home decks.
filtered = pick_of(col.decks.id_for_name("Cram"))
answer = review_days.review_days(col, ms(2026, 12, 11, 4), ms(2026, 12, 23, 10), 5, None, [pick, gone, filtered, gone])
assert answer["quarterHours"] == [
    ms(2026, 11, 2, 10),
    ms(2026, 12, 13, 1),
    ms(2026, 12, 15, 10),
    ms(2026, 12, 20, 10),
    ms(2026, 12, 21, 1),
    ms(2026, 12, 21, 5),
    ms(2026, 12, 22, 10),
    ms(2026, 12, 22, 10, 15),
    ms(2026, 12, 23, 10),
], answer
assert answer["missingPicks"] == [identity(gone), identity(filtered)], answer
assert answer["untilUsn"] == 7 and answer["schemaModified"] == col.db.scalar("SELECT scm FROM col"), answer

# No pick left to read answers nothing, without querying.
assert review_days.review_days(col, 0, ms(2027, 1, 1, 0), 0, None, [gone])["quarterHours"] == []

# A pick without a deck finds the days of Migaku's own notes in every deck, and tags narrow a pick.
for hour, deck_id, tags in (
    (1, words, ["Migaku::card::1", "Migaku::ja"]),
    (2, other, ["Migaku::card::2", "Migaku::es"]),
    (3, other, ["Migaku::ja"]),
):
    card_id = add(basic, deck_id, Front=str(hour), Back="")
    note = col.get_card(card_id).note()
    note.tags = tags
    col.update_note(note)
    log(card_id, ms(2027, 1, 5, hour))


def hours(*picks):
    times = review_days.review_days(col, ms(2027, 1, 5, 0), ms(2027, 1, 6, 0), 100, 100, list(picks))["quarterHours"]
    return [datetime.fromtimestamp(time / 1000, TOKYO).hour for time in times]


assert hours(pick_of(None)) == [1, 2]
assert hours(pick_of(None, "Migaku::ja")) == [1]
assert hours(pick_of(other, "Migaku::ja")) == [3]
assert hours(pick, pick_of(None)) == [1, 2]


def refused(body):
    try:
        review_days.parse_review_days_request(body)
    except RequestError as error:
        return error.status, error.answer()
    raise AssertionError(f"{body!r} was not refused")


request = review_days.parse_review_days_request(
    b'{"since": 1, "until": 2, "picks": [{"deckId": 3, "noteTypeId": 4, "fieldNames": ["Front"]}]}'
)
assert request == {"since": 1, "until": 2, "after_usn": 0, "until_usn": None, "picks": [{"deckId": 3, "noteTypeId": 4, "tags": []}]}, request
request = review_days.parse_review_days_request(b'{"since": 1, "until": 2, "picks": [{"noteTypeId": 4, "tags": ["Migaku::ja"]}]}')
assert request["picks"] == [{"deckId": None, "noteTypeId": 4, "tags": ["Migaku::ja"]}], request
for body, part in (
    (b"no", "body"),
    (b'{"since": 2, "until": 1, "picks": [{"deckId": 3, "noteTypeId": 4}]}', "until"),
    (b'{"since": 1, "until": 2, "afterUsn": 5, "untilUsn": 4, "picks": [{"deckId": 3, "noteTypeId": 4}]}', "untilUsn"),
    (b'{"since": 1, "until": 2, "picks": []}', "picks"),
    (b'{"since": 1, "until": 2, "picks": [3]}', "picks[0]"),
    (b'{"since": 1, "until": 2, "picks": [{"deckId": true, "noteTypeId": 4}]}', "picks[0].deckId"),
    (b'{"since": 1, "until": 2, "picks": [{"deckId": 3}]}', "picks[0].noteTypeId"),
    (b'{"since": 1, "until": 2, "picks": [{"noteTypeId": 4, "tags": ["two words"]}]}', "picks[0].tags"),
    (json.dumps({"since": 1, "until": 2, "picks": [{"noteTypeId": 4, "tags": [str(tag)]} for tag in range(21)]}).encode(), "picks"),
):
    assert refused(body) == (400, {"error": "invalid_request", "part": part}), (body, refused(body))

col.close()
print("review_days_test passed")
