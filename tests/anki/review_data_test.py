"""
Checks the collection queries behind word status from Anki reviews against a real collection.
Needs Anki's Python package: run it with a Python that has `anki` installed, for example
`pip install anki==26.9.4`, then `python tests/anki/review_data_test.py`.
"""

import importlib.util
import json
import os
import tempfile
from pathlib import Path

from anki.collection import Collection
from anki.errors import DBError

module_path = Path(__file__).parents[2] / "src" / "review_data.py"
spec = importlib.util.spec_from_file_location("review_data", module_path)
review_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review_data)


col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
cloze = col.models.by_name("Cloze")
words = col.decks.id("Words")
words_sub = col.decks.id("Words::Sub")
other = col.decks.id("Other")
col.decks.id("Empty")
# Every row a test makes here is a local review, usn -1; this collection last synced at usn 7.
SYNCED_USN = 7
col.db.execute("UPDATE col SET usn = ?", SYNCED_USN)


def add(model, deck_id, **fields):
    note = col.new_note(model)
    for name, value in fields.items():
        note[name] = value
    col.add_note(note, deck_id)
    return note.cards()[0].id


def answer(card_id, ease, review_time):
    card = col.get_card(card_id)
    card.start_timer()
    col.sched.answerCard(card, ease)
    # Review log ids are review times in milliseconds; pin them so the time window is exact.
    last = col.db.scalar("SELECT max(id) FROM revlog WHERE cid = ?", card_id)
    col.db.execute("UPDATE revlog SET id = ? WHERE id = ?", review_time, last)


learning = add(basic, words, Front="学ぶ", Back="to learn")
answer(learning, 3, 1000)

relearning = add(basic, words, Front="忘れる", Back="to forget")
answer(relearning, 4, 1001)
answer(relearning, 1, 1002)

reset = add(basic, words, Front="戻る", Back="to return")
answer(reset, 4, 1003)
col.sched.schedule_cards_as_new([reset], restore_position=True, reset_counts=False)
col.db.execute("UPDATE revlog SET id = 1004 WHERE cid = ? AND id > 1003", reset)

before_window = add(basic, words, Front="前", Back="before")
answer(before_window, 4, 500)

after_window = add(basic, words, Front="後", Back="after")
answer(after_window, 4, 3000)

never_reviewed = add(basic, words, Front="新", Back="new")

in_subdeck = add(basic, words_sub, Front="下", Back="sub")
answer(in_subdeck, 4, 1005)

in_other_deck = add(basic, other, Front="他", Back="other")
answer(in_other_deck, 4, 1006)

cloze_card = add(cloze, words, Text="{{c1::雲}}")
answer(cloze_card, 4, 1007)

in_filtered = add(basic, words, Front="濾", Back="filtered")
answer(in_filtered, 4, 1008)
filtered_deck = col.sched.get_or_create_filtered_deck(0)
filtered_deck.name = "Filtered"
filtered_deck.config.search_terms[0].search = f"cid:{in_filtered}"
col.sched.add_or_update_filtered_deck(filtered_deck)
filtered_deck_id = col.decks.id_for_name("Filtered")
assert col.db.scalar("SELECT odid FROM cards WHERE id = ?", in_filtered) == words

# Reviews another device made long ago, brought in by syncs: their review time is outside every time window.
synced_last_time = add(basic, words, Front="同", Back="synced at the stored usn")
answer(synced_last_time, 4, 100)
col.db.execute("UPDATE revlog SET usn = ? WHERE cid = ?", SYNCED_USN, synced_last_time)
synced_before = add(basic, words, Front="古", Back="synced before the stored usn")
answer(synced_before, 4, 101)
col.db.execute("UPDATE revlog SET usn = ? WHERE cid = ?", SYNCED_USN - 1, synced_before)
synced_after_snapshot = add(basic, words, Front="次", Back="synced after the snapshot")
answer(synced_after_snapshot, 4, 102)
col.db.execute("UPDATE revlog SET usn = ? WHERE cid = ?", SYNCED_USN + 2, synced_after_snapshot)

# A card from a deck that was removed without its cards, and a note saved before its note type gained a field.
orphan = add(basic, other, Front="孤", Back="orphan")
col.db.execute("UPDATE cards SET did = 999999 WHERE id = ?", orphan)
short_note = add(basic, words, Front="短", Back="short")
answer(short_note, 4, 1009)
col.db.execute("UPDATE notes SET flds = ? WHERE id = ?", "短", col.get_card(short_note).nid)


def read(since, until, picks, after_usn=SYNCED_USN, until_usn=SYNCED_USN + 1, after_card_id=None, limit=100):
    return review_data.reviewed_cards(col, since, until, after_usn, until_usn, picks, after_card_id, limit)


def card_ids(result):
    return [card["cardId"] for card in result["cards"]]


# Decks, note types and fields

listing = review_data.list_decks(col)
decks = {deck["name"]: deck for deck in listing["decks"]}

assert list(decks) == ["Other", "Words", "Words::Sub"], list(decks)
assert decks["Words"]["id"] == words
assert decks["Words"]["cardCount"] == 12, decks["Words"]
assert decks["Words"]["noteTypeCounts"] == [
    {"id": basic["id"], "cardCount": 11},
    {"id": cloze["id"], "cardCount": 1},
], decks["Words"]["noteTypeCounts"]
assert decks["Words::Sub"]["cardCount"] == 1
assert decks["Other"]["cardCount"] == 1

note_types = {note_type["id"]: note_type for note_type in listing["noteTypes"]}
assert set(note_types) == {basic["id"], cloze["id"]}
assert note_types[basic["id"]]["name"] == "Basic"
assert note_types[basic["id"]]["fields"] == [
    {"ord": 0, "name": "Front"},
    {"ord": 1, "name": "Back"},
], note_types[basic["id"]]["fields"]
json.dumps(listing)

# For choosing where a new card goes, every deck a note can be added to and every note type, with or without cards.
empty = col.decks.id("Mining")
unused = col.models.copy(basic)
listing = review_data.list_decks(col, include_empty=True)
decks = {deck["name"]: deck for deck in listing["decks"]}
assert list(decks) == ["Default", "Empty", "Mining", "Other", "Words", "Words::Sub"], list(decks)
assert decks["Mining"] == {"id": empty, "name": "Mining", "cardCount": 0, "noteTypeCounts": []}, decks["Mining"]
assert decks["Words"]["cardCount"] == 12, decks["Words"]
assert all(not col.decks.is_filtered(deck["id"]) for deck in listing["decks"])
assert any(col.decks.is_filtered(deck.id) for deck in col.decks.all_names_and_ids())
assert {note_type["id"] for note_type in listing["noteTypes"]} == {model["id"] for model in col.models.all()}
assert unused["id"] in {note_type["id"] for note_type in listing["noteTypes"]}
# Without it, the listing is the word status one, of decks that hold cards.
assert [deck["name"] for deck in review_data.list_decks(col)["decks"]] == ["Other", "Words", "Words::Sub"]


# Reviewed cards

pick = {"deckId": words, "noteTypeId": basic["id"], "fieldNames": ["Front", "Gone"]}
result = read(999, 2000, [pick])
cards = {card["cardId"]: card for card in result["cards"]}

assert set(cards) == {learning, relearning, reset, in_filtered, short_note, synced_last_time}, set(cards)
assert card_ids(result) == sorted(cards)
assert result["nextAfterCardId"] is None
assert result["missingFields"] == [{"noteTypeId": basic["id"], "fieldName": "Gone"}]
assert result["missingPicks"] == []
assert result["untilUsn"] == SYNCED_USN + 1
assert result["schemaModified"] == col.db.scalar("SELECT scm FROM col")

assert cards[learning]["type"] == "LEARNING"
assert cards[learning]["intervalDays"] == 0
assert cards[learning]["fields"] == {"Front": "学ぶ"}
assert cards[learning]["deckId"] == words
assert cards[learning]["noteTypeId"] == basic["id"]
assert cards[learning]["noteId"] == col.get_card(learning).nid

assert cards[relearning]["type"] == "RELEARNING"
assert cards[relearning]["intervalDays"] >= 1

assert cards[reset]["type"] == "NEW"
assert cards[reset]["intervalDays"] == 0

assert cards[in_filtered]["deckId"] == words
assert cards[short_note]["fields"] == {"Front": "短"}
assert all(card["stability"] is None for card in cards.values())
json.dumps(result)

# Local rows: since is exclusive and until inclusive.
assert card_ids(read(1000, 1001, [pick], until_usn=SYNCED_USN)) == [relearning]

# Synced rows: after_usn is inclusive and until_usn exclusive, whatever their review time.
assert card_ids(read(0, 0, [pick], after_usn=SYNCED_USN, until_usn=SYNCED_USN + 1)) == [synced_last_time]
assert card_ids(read(0, 0, [pick], after_usn=SYNCED_USN - 1, until_usn=SYNCED_USN)) == [synced_before]
assert card_ids(read(0, 0, [pick], after_usn=SYNCED_USN + 1, until_usn=SYNCED_USN + 3)) == [synced_after_snapshot]

# Without until_usn, the snapshot is the collection's sync number, returned for the next pages and the next run.
snapshot = review_data.reviewed_cards(col, 0, 0, SYNCED_USN, None, [pick], None, 100)
assert snapshot["untilUsn"] == SYNCED_USN, snapshot["untilUsn"]
assert card_ids(snapshot) == [], snapshot

# A first run reads every reviewed card.
first_run = read(0, 5000, [pick], after_usn=0, until_usn=SYNCED_USN + 3)
assert set(card_ids(first_run)) == set(cards) | {before_window, after_window, synced_before, synced_after_snapshot}

# A pick covers its own note type in its own deck only.
cloze_pick = {"deckId": words, "noteTypeId": cloze["id"], "fieldNames": ["Text"]}
assert card_ids(read(0, 5000, [cloze_pick])) == [cloze_card]
both = read(0, 5000, [pick, cloze_pick])
assert set(card_ids(both)) == {
    learning, relearning, reset, before_window, after_window, in_filtered, short_note, cloze_card, synced_last_time
}

# Pages follow card ids.
first = read(999, 2000, [pick], limit=2)
assert card_ids(first) == sorted(cards)[:2]
assert first["nextAfterCardId"] == sorted(cards)[1]
rest = read(999, 2000, [pick], after_card_id=first["nextAfterCardId"], limit=100)
assert card_ids(rest) == sorted(cards)[2:]

# Picks whose deck or note type is gone, or whose deck is filtered, each reported once.
gone = read(
    0,
    5000,
    [
        {"deckId": 1, "noteTypeId": 12345, "fieldNames": []},
        {"deckId": 999, "noteTypeId": basic["id"], "fieldNames": []},
        {"deckId": filtered_deck_id, "noteTypeId": basic["id"], "fieldNames": []},
        {"deckId": 999, "noteTypeId": basic["id"], "fieldNames": []},
    ],
)
assert gone["cards"] == []
assert gone["missingPicks"] == [
    {"deckId": 1, "noteTypeId": 12345},
    {"deckId": 999, "noteTypeId": basic["id"]},
    {"deckId": filtered_deck_id, "noteTypeId": basic["id"]},
], gone["missingPicks"]

# A field gone from a note type is reported once, however many picks name it.
twice = read(999, 2000, [pick, {**pick, "fieldNames": ["Gone", "Back"]}])
assert twice["missingFields"] == [{"noteTypeId": basic["id"], "fieldName": "Gone"}], twice["missingFields"]
assert {card["cardId"]: card["fields"] for card in twice["cards"]}[learning] == {"Front": "学ぶ", "Back": "to learn"}

# FSRS stability, only while FSRS is on, on the Anki versions that have FSRS.
try:
    col.db.scalar("SELECT extract_fsrs_variable('', 's')")
    has_fsrs = True
except DBError:
    has_fsrs = False
col.set_config("fsrs", True)
fsrs_card = add(basic, words, Front="記", Back="memory")
answer(fsrs_card, 3, 1500)
answer(fsrs_card, 3, 1501)
[fsrs] = read(1499, 1501, [pick], until_usn=SYNCED_USN)["cards"]
if has_fsrs:
    assert fsrs["stability"] > 0, fsrs
else:
    assert fsrs["stability"] is None, fsrs
col.set_config("fsrs", False)
[fsrs_off] = read(1499, 1501, [pick], until_usn=SYNCED_USN)["cards"]
assert fsrs_off["stability"] is None, fsrs_off


# Only studying counts: a card whose schedule was changed without an answer is not returned, however long its interval is
# now, in either window.
def log(card_id, review_time, kind, usn=-1):
    ease = 0 if kind in (4, 5) else 3
    col.db.execute(
        "INSERT INTO revlog (id, cid, usn, ease, ivl, lastIvl, factor, time, type) VALUES (?, ?, ?, ?, 30, 0, 2500, 5000, ?)",
        review_time,
        card_id,
        usn,
        ease,
        kind,
    )


def newest_log():
    return col.db.scalar("SELECT max(id) FROM revlog")


due_date_set = add(basic, words, Front="決", Back="due date set, never studied")
before_change = newest_log()
col.sched.set_due_date([due_date_set], "30")
assert col.get_card(due_date_set).ivl == 30
assert card_ids(read(before_change, newest_log(), [pick], until_usn=SYNCED_USN)) == []

NOT_STUDYING = {"manual": 4, "rescheduled": 5}
STUDYING = {"learning": 0, "review": 1, "relearning": 2, "filtered": 3}
for index, (name, kind) in enumerate({**NOT_STUDYING, **STUDYING}.items()):
    local = add(basic, words, Front=f"{name} here", Back="")
    log(local, 20000 + index, kind)
    synced = add(basic, words, Front=f"{name} synced", Back="")
    log(synced, 30000 + index, kind, usn=SYNCED_USN + 10 + index)
    expected = kind in STUDYING.values()
    in_time = read(20000 + index - 1, 20000 + index, [pick], until_usn=SYNCED_USN)
    assert card_ids(in_time) == ([local] if expected else []), name
    in_sync = read(0, 0, [pick], after_usn=SYNCED_USN + 10 + index, until_usn=SYNCED_USN + 11 + index)
    assert card_ids(in_sync) == ([synced] if expected else []), name

# A studied card whose due date is set later is returned by the run that finds the answer, with its interval as it is
# now, and not again by the run that finds only the change.
studied = add(basic, words, Front="両", Back="studied, then due date set")
answer(studied, 4, 40000)
before_change = newest_log()
col.sched.set_due_date([studied], "30!")
after_change = newest_log()
assert card_ids(read(before_change, after_change, [pick], until_usn=SYNCED_USN)) == []
[both_changes] = read(39999, 40000, [pick], until_usn=SYNCED_USN)["cards"]
assert (both_changes["cardId"], both_changes["intervalDays"]) == (studied, 30)

# Forgetting a card is no answer either: only the run that finds its earlier answers returns it.
assert card_ids(read(1003, 1004, [pick], until_usn=SYNCED_USN)) == []


# Request parsing

valid = {"since": 0, "until": 10, "afterUsn": 0, "picks": [{"deckId": 1, "noteTypeId": 2, "fieldNames": ["Front"]}]}
assert review_data.parse_reviewed_cards_request(json.dumps(valid)) == {
    "since": 0,
    "until": 10,
    "after_usn": 0,
    "until_usn": None,
    "picks": [{"deckId": 1, "noteTypeId": 2, "fieldNames": ["Front"]}],
    "after_card_id": None,
    "limit": review_data.DEFAULT_PAGE_SIZE,
}
assert review_data.parse_reviewed_cards_request(json.dumps({**valid, "limit": None}))["limit"] == review_data.DEFAULT_PAGE_SIZE
assert review_data.parse_reviewed_cards_request(json.dumps({**valid, "untilUsn": 3}))["until_usn"] == 3


def refused(**changes):
    body = {**valid, **changes}
    try:
        review_data.parse_reviewed_cards_request(json.dumps(body))
    except ValueError:
        return True
    return False


assert refused(since="0")
assert refused(since=-1)
assert refused(since=True)
assert refused(since=11)
assert refused(until=None)
assert refused(afterUsn=None)
assert refused(afterUsn=4, untilUsn=3)
assert refused(afterCardId="1")
assert refused(afterCardId=2**63)
assert refused(limit=0)
assert refused(limit=review_data.MAX_PAGE_SIZE + 1)
assert refused(picks=[])
assert refused(picks=[{"deckId": 1, "noteTypeId": 2}])
assert refused(picks=[{"deckId": 1, "noteTypeId": 2, "fieldNames": [3]}])
assert refused(picks=[{"deckId": "1", "noteTypeId": 2, "fieldNames": []}])
assert refused(picks=[{"deckId": 2**63, "noteTypeId": 2, "fieldNames": []}])
assert refused(picks=[1])
assert refused(picks=[valid["picks"][0]] * (review_data.MAX_PICKS + 1))
for body in ("not json", "[]"):
    try:
        review_data.parse_reviewed_cards_request(body)
        raise AssertionError(body)
    except ValueError:
        pass

col.close()
print("review_data_test passed")
