"""
Checks the collection queries behind word status from Anki reviews against a real collection.
Needs Anki's Python package: run it with a Python that has `anki` installed, for example
`pip install anki==26.9.4`, then `python tests/anki/review_data_test.py`.
"""

import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

from anki.collection import Collection
from anki.errors import DBError

addon = types.ModuleType("addon")
addon.__path__ = [str(Path(__file__).parents[2] / "src")]
sys.modules["addon"] = addon
review_data = importlib.import_module("addon.review_data")
review_picks = importlib.import_module("addon.review_picks")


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


def pick_of(deck_id, note_type, *field_names, tags=()):
    return {"deckId": deck_id, "noteTypeId": note_type["id"], "tags": list(tags), "fieldNames": list(field_names)}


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

pick = pick_of(words, basic, "Front", "Gone")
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
assert cards[learning]["picks"] == [0]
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
cloze_pick = pick_of(words, cloze, "Text")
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
        pick_of(1, {"id": 12345}),
        pick_of(999, basic),
        pick_of(filtered_deck_id, basic),
        pick_of(999, basic),
        pick_of(None, {"id": 12345}, tags=["Migaku::ja"]),
        pick_of(None, {"id": 12345}),
    ],
)
assert gone["cards"] == []
assert gone["missingPicks"] == [
    {"deckId": 1, "noteTypeId": 12345},
    {"deckId": 999, "noteTypeId": basic["id"]},
    {"deckId": filtered_deck_id, "noteTypeId": basic["id"]},
    {"noteTypeId": 12345, "tags": ["Migaku::ja"]},
    {"noteTypeId": 12345},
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


# A pick without a deck covers Migaku's own notes of its note type in every deck, a filtered one included, and no others.
def add_tagged(model, deck_id, tags, review_time, **fields):
    card_id = add(model, deck_id, **fields)
    note = col.get_card(card_id).note()
    note.tags = tags
    col.update_note(note)
    answer(card_id, 4, review_time)
    return card_id


japanese = add_tagged(basic, words, ["leech", "core_2k", "a\\b", "Migaku::card::1", "Migaku::ja"], 50001, Front="猫", Back="cat")
elsewhere = add_tagged(basic, other, ["Migaku::card::2", "Migaku::ja"], 50002, Front="犬", Back="dog")
spanish = add_tagged(basic, words_sub, ["migaku::CARD::3", "Migaku::es"], 50003, Front="gato", Back="cat")
crammed = add_tagged(basic, other, ["Migaku::card::4"], 50004, Front="鳥", Back="bird")
col.db.execute("UPDATE cards SET odid = did, did = ? WHERE id = ?", filtered_deck_id, crammed)
add_tagged(cloze, words, ["Migaku::card::5", "Migaku::ja"], 50005, Text="{{c1::魚}}")
language_only = add_tagged(basic, words, ["Migaku::ja"], 50006, Front="馬", Back="horse")
# Only a whole tag that ends in the card's id makes a note Migaku's own.
no_card_tags = ("my::Migaku::card::7", "Migaku::card::7x", "Migaku::card::7::x", "Migaku::card::", "Migaku::card::\u0667")
for review_time, tag in enumerate(no_card_tags, start=50007):
    add_tagged(basic, other, [tag, "Migaku::ja"], review_time, Front="牛", Back="cow")


def read_tagged(picks, **page):
    return read(50000, 50020, picks, until_usn=SYNCED_USN, **page)


anywhere = pick_of(None, basic, "Front")
own = read_tagged([anywhere])
assert card_ids(own) == [japanese, elsewhere, spanish, crammed], own
assert [card["deckId"] for card in own["cards"]] == [words, other, words_sub, other], own

# The deck list counts the cards that pick covers, in their home decks, and says nothing about tags unless asked.
def tagged_counts(tag, **options):
    return {deck["id"]: deck["taggedCardCount"] for deck in review_data.list_decks(col, tag=tag, **options)["decks"]}


assert tagged_counts("migaku::JA") == {words: 2, words_sub: 0, other: 1}, tagged_counts("migaku::JA")
assert tagged_counts("Migaku::es") == {words: 0, words_sub: 1, other: 0}
assert set(tagged_counts("Migaku::_a").values()) == {0}
assert tagged_counts("Migaku::ja", include_empty=True)[empty] == 0
assert tagged_counts("core_2k")[words] == 1 and tagged_counts("a\\b")[words] == 1
assert all("taggedCardCount" not in deck for deck in review_data.list_decks(col)["decks"])
# A card whose note type is gone is in no pick, and not among the deck's cards either.
col.db.execute("UPDATE notes SET mid = 12345 WHERE id = (SELECT nid FROM cards WHERE id = ?)", elsewhere)
assert tagged_counts("Migaku::ja")[other] == 0
col.db.execute("UPDATE notes SET mid = ? WHERE id = (SELECT nid FROM cards WHERE id = ?)", basic["id"], elsewhere)

# A pick's tags are whole tags, all of them needed, compared without case, in one deck or in every deck.
assert card_ids(read_tagged([pick_of(None, basic, tags=["migaku::JA"])])) == [japanese, elsewhere]
assert card_ids(read_tagged([pick_of(None, basic, tags=["Migaku::ja", "leech"])])) == [japanese]
assert card_ids(read_tagged([pick_of(None, basic, tags=["core_2k"])])) == [japanese]
assert card_ids(read_tagged([pick_of(None, basic, tags=["a\\b"])])) == [japanese]
for part in ("Migaku::j", "ja", "gaku::ja"):
    assert card_ids(read_tagged([pick_of(None, basic, tags=[part])])) == [], part
    assert tagged_counts(part)[words] == 0, part
assert card_ids(read_tagged([pick_of(None, basic, tags=["Migaku::_a"])])) == []
assert card_ids(read_tagged([pick_of(None, basic, tags=["Migaku::%"])])) == []
assert card_ids(read_tagged([pick_of(words, basic, tags=["Migaku::ja"])])) == [japanese, language_only]

# A card in several picks comes back once, with the fields of those it belongs to only, on every page.
overlapping = [
    pick_of(999, basic),
    pick_of(words, basic, "Back"),
    anywhere,
    pick_of(words, basic, tags=["Migaku::es"]),
    pick_of(words, basic, "Back"),
]
together = read_tagged(overlapping)
assert {card["cardId"]: (card["picks"], card["fields"]) for card in together["cards"]} == {
    japanese: ([1, 2, 4], {"Front": "猫", "Back": "cat"}),
    elsewhere: ([2], {"Front": "犬"}),
    spanish: ([2], {"Front": "gato"}),
    crammed: ([2], {"Front": "鳥"}),
    language_only: ([1, 4], {"Back": "horse"}),
}, together
paged = []
after = None
while True:
    page = read_tagged(overlapping, after_card_id=after, limit=1)
    paged += page["cards"]
    after = page["nextAfterCardId"]
    if after is None:
        break
assert paged == together["cards"], paged

# The largest request SQLite has to take.
full = [
    pick_of(None, basic, tags=["x" * (review_picks.MAX_TAG_LENGTH - 2) + f"{index:02}"])
    for index in range(review_picks.MAX_REQUEST_TAGS)
]
full += [pick_of(col.decks.id(f"Many::{index}"), basic) for index in range(review_picks.MAX_PICKS - len(full) - 1)]
assert not review_picks.have_too_many_tags([*full, anywhere])
together = read_tagged([*full, anywhere])
assert card_ids(together) == [japanese, elsewhere, spanish, crammed] and not together["missingPicks"], together
assert {tuple(card["picks"]) for card in together["cards"]} == {(review_picks.MAX_PICKS - 1,)}, together


# Request parsing

valid = {"since": 0, "until": 10, "afterUsn": 0, "picks": [{"deckId": 1, "noteTypeId": 2, "fieldNames": ["Front"]}]}
assert review_data.parse_reviewed_cards_request(json.dumps(valid)) == {
    "since": 0,
    "until": 10,
    "after_usn": 0,
    "until_usn": None,
    "picks": [{"deckId": 1, "noteTypeId": 2, "tags": [], "fieldNames": ["Front"]}],
    "after_card_id": None,
    "limit": review_data.DEFAULT_PAGE_SIZE,
}
assert review_data.parse_reviewed_cards_request(json.dumps({**valid, "limit": None}))["limit"] == review_data.DEFAULT_PAGE_SIZE
assert review_data.parse_reviewed_cards_request(json.dumps({**valid, "untilUsn": 3}))["until_usn"] == 3


for deckless in ({}, {"deckId": None}):
    [parsed] = review_data.parse_reviewed_cards_request(
        json.dumps({**valid, "picks": [{**deckless, "noteTypeId": 2, "tags": ["Migaku::ja"], "fieldNames": []}]})
    )["picks"]
    assert parsed == {"deckId": None, "noteTypeId": 2, "tags": ["Migaku::ja"], "fieldNames": []}, parsed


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
assert not refused(picks=[{**valid["picks"][0], "tags": ["a" * review_picks.MAX_TAG_LENGTH] * review_picks.MAX_PICK_TAGS}])
for tags in (None, "Migaku::ja", [1], [""], ["two words"], [" ja"], ["ja"] * (review_picks.MAX_PICK_TAGS + 1)):
    assert refused(picks=[{**valid["picks"][0], "tags": tags}]), tags
# SQLite ends a pattern at a NUL, cannot take half of a character pair, and refuses a very long pattern.
for tag in ("\0", "\ud800", "a" * (review_picks.MAX_TAG_LENGTH + 1)):
    assert refused(picks=[{**valid["picks"][0], "tags": [tag]}]), ascii(tag[:10])
different = [{**valid["picks"][0], "tags": [str(index)]} for index in range(review_picks.MAX_REQUEST_TAGS + 1)]
assert refused(picks=different) and not refused(picks=different[1:] * 2)
# Picks that share a list of tags count it once, in a deck or without one, and in any order.
shared = [{**pick, "deckId": deck, "tags": tags} for pick in different[1:3] for deck in (1, None) for tags in (list("abcdefghij"), list("jihgfedcba"))]
assert not refused(picks=[*shared, {**pick, "tags": list("klmnopqrst")}])

# A card a damaged collection keeps in deck 0 is in a pick without a deck once.
home = col.db.scalar("SELECT did FROM cards WHERE id = ?", japanese)
col.db.execute("UPDATE cards SET did = 0 WHERE id = ?", japanese)
in_deck_0 = {card["cardId"]: card["picks"] for card in read_tagged([pick_of(None, basic, tags=["Migaku::ja"])])["cards"]}
assert in_deck_0[japanese] == [0], in_deck_0
col.db.execute("UPDATE cards SET did = ? WHERE id = ?", home, japanese)

# Statistics Anki gathered while the collection was small must not make SQLite read a run's whole window for each card.
queries = []
db_all = col.db.all
col.db.all = lambda sql, *args: queries.append((sql, args)) or db_all(sql, *args)
try:
    read_tagged([pick_of(None, basic, tags=["Migaku::ja"])])
finally:
    del col.db.all
(query,) = [(sql, args) for sql, args in queries if "revlog" in sql]
col.db.execute("ANALYZE")
col.db.execute("UPDATE sqlite_stat1 SET stat = '1000 1000' WHERE idx = 'ix_revlog_cid'")
col.db.execute("UPDATE sqlite_stat1 SET stat = '1000 1' WHERE idx = 'ix_revlog_usn'")
col.db.execute("ANALYZE sqlite_schema")
plan = [row[-1] for row in col.db.all(f"EXPLAIN QUERY PLAN {query[0]}", *query[1])]
review_steps = [step for step in plan if " r " in step]
assert review_steps and all("ix_revlog_cid" in step for step in review_steps), plan
assert refused(picks=[{"fieldNames": []}])
assert refused(picks=[1])
assert refused(picks=[valid["picks"][0]] * (review_picks.MAX_PICKS + 1))
for body in ("not json", "[]", "[" * 100_000):
    try:
        review_data.parse_reviewed_cards_request(body)
        raise AssertionError(body)
    except ValueError:
        pass

col.close()
print("review_data_test passed")
