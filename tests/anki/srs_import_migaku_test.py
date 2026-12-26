"""
Checks that Memory's Anki import still recognises Migaku note types once they have the new fields, and maps their
cards without the user's help. Runs the add-on's real import code against real collections, with Qt offscreen.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/srs_import_migaku_test.py`.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import tornado.httpclient
import tornado.web
from anki.collection import Collection
from aqt.qt import QApplication, QWidget

app = QApplication([])

# Load the import code without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})

aqt.mw = QWidget()
note_type_mgr = importlib.import_module("addon.note_type_mgr")
note_fields = importlib.import_module("addon.note_fields")
srs_util = importlib.import_module("addon.migaku_connection.srs_util")
srs_import = importlib.import_module("addon.migaku_connection.srs_import")
Languages = importlib.import_module("addon.languages").Languages

japanese = Languages["ja"]

# Memory's Japanese sentence card type, as the import sends it.
SENTENCE_CARD = {
    "id": 0x10,
    "lang": "ja",
    "fields": [
        {"name": "Sentence", "type": "SYNTAX"},
        {"name": "Translated Sentence", "type": "TEXT"},
        {"name": "Word", "type": "SYNTAX"},
        {"name": "Definitions", "type": "TEXT"},
    ],
}


def new_collection():
    col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    aqt.mw.col = col
    return col


def add_card(col):
    note = col.new_note(col.models.by_name("Migaku Japanese"))
    note["Sentence"] = "猫が好き"
    note["Translation"] = "I like cats"
    note["Target Word"] = "猫"
    col.add_note(note, col.decks.id("Japanese"))
    return note.cards()[0].id


def check_imported(col, case):
    note_type = col.models.by_name("Migaku Japanese")
    assert srs_util.nt_migaku_lang(note_type) is japanese, f"{case}: not recognised as Migaku"
    card_id = add_card(col)
    imported = asyncio.run(
        srs_util.handle_card(card_id, lang="ja", card_types=[SENTENCE_CARD], preview=True, srs_today=0)
    )
    assert imported is not None, f"{case}: the card was not mapped"
    assert imported["typeId"] == SENTENCE_CARD["id"], (case, imported)
    fields = imported["fields"]
    assert fields[0] == "猫が好き" and fields[1] == "I like cats" and fields[2] == "猫", (case, fields)
    assert import_info_says_migaku(case), f"{case}: /srs-import-info calls it not Migaku"


def ask_import(path, request=None):
    """
    Sends a request to one of the routes Memory's import uses, and returns the answer.
    """

    async def ask():
        application = tornado.web.Application(
            [
                ("/srs-import-info", srs_import.SrsImportInfoHandler),
                ("/srs-sample-card", srs_import.SrsSampleCardHandler),
                ("/srs-import", srs_import.SrsImportHandler),
            ],
            connection=None,
        )
        server = application.listen(0, address="127.0.0.1")
        (sock,) = server._sockets.values()
        try:
            response = await tornado.httpclient.AsyncHTTPClient().fetch(
                f"http://127.0.0.1:{sock.getsockname()[1]}{path}",
                method="GET" if request is None else "POST",
                body=None if request is None else json.dumps(request),
            )
        finally:
            server.stop()
        return json.loads(response.body)

    return asyncio.run(ask())


def import_info_says_migaku(case):
    """
    Returns whether /srs-import-info marks the card type Migaku.
    """
    decks = {deck["name"]: deck for deck in ask_import("/srs-import-info")["decks"]}
    [card_type] = decks["Japanese"]["cardTypes"]
    assert card_type["name"].startswith("Migaku Japanese"), (case, card_type)
    return card_type["isMigaku"]


def field_names(col):
    return [field["name"] for field in col.models.by_name("Migaku Japanese")["flds"]]


# A note type installed now has the new fields from the start.
col = new_collection()
note_type_mgr.install(japanese)
assert field_names(col) == japanese.fields + note_fields.ADDED_FIELDS
check_imported(col, "fresh install")
col.close()

# A note type from before, without them, as today.
col = new_collection()
note_type_mgr.install(japanese)
older = col.models.by_name("Migaku Japanese")
for field in [field for field in older["flds"] if field["name"] in note_fields.ADDED_FIELDS]:
    col.models.remove_field(older, field)
col.models.update_dict(older)
check_imported(col, "without the new fields")

# The same note type after the user agreed to the new fields.
note_type_mgr.add_fields(col, note_type_mgr.missing_fields(col, True))
assert field_names(col) == japanese.fields + note_fields.ADDED_FIELDS
check_imported(col, "after Add Fields")

# A review card comes into Migaku due on the date Anki has it, here with Migaku's day a day ahead of Anki's.
migaku_day = importlib.import_module("addon.migaku_day")
# Anki's day ends about 12 hours from now, so that a relearning step of minutes always ends on the same day
preferences = col.get_preferences()
preferences.scheduling.rollover = (datetime.now().hour + 12) % 24
col.set_preferences(preferences)
review_id = add_card(col)
review = col.get_card(review_id)
review.type, review.queue, review.ivl, review.due = 2, 2, 10, col.sched.today + 10
col.update_card(review)
anki_today = migaku_day.anki_day(col.sched.day_cutoff, datetime.now(timezone.utc))
real_now = migaku_day._now
migaku_day._now = lambda: datetime.combine(anki_today + timedelta(days=1), datetime.min.time()).replace(hour=12).astimezone()
try:
    imported = asyncio.run(srs_util.handle_card(review_id, lang="ja", card_types=[SENTENCE_CARD], srs_today=1000))
    # Due today in Anki is yesterday on Migaku's day, which Migaku takes as due now
    review.due = col.sched.today
    col.update_card(review)
    due_now = asyncio.run(srs_util.handle_card(review_id, lang="ja", card_types=[SENTENCE_CARD], srs_today=1000))
finally:
    migaku_day._now = real_now
assert imported is not None and imported["second"]["due"] == 1009, imported
assert due_now is not None and due_now["second"]["due"] == 1000, due_now


# Anki keeps a card's day in other places while it is relearned, sits in a filtered deck or is buried.
def answer(card_id, ease):
    card = col.get_card(card_id)
    card.start_timer()
    col.sched.answerCard(card, ease)


def filter_card(card_id, reschedule):
    deck = col.sched.get_or_create_filtered_deck(0)
    deck.name = f"Filtered {card_id}"
    deck.config.reschedule = reschedule
    deck.config.search_terms[0].search = f"cid:{card_id}"
    # Older Anki versions have only the first of these.
    deck.config.preview_delay = 10
    if hasattr(deck.config, "preview_again_secs"):
        deck.config.preview_again_secs = 600
    col.sched.add_or_update_filtered_deck(deck)


def days_until_due(due_in, steps, relearning_steps=(10,)):
    """
    The day the import gives a studied card that was due in `due_in` days, after `steps`, and Anki's queue for it.
    """
    config = col.decks.config_dict_for_deck_id(col.decks.id("Japanese"))
    config["lapse"]["delays"] = list(relearning_steps)
    col.decks.update_config(config)
    card_id = add_card(col)
    card = col.get_card(card_id)
    card.type, card.queue, card.ivl, card.due, card.factor, card.reps = 2, 2, 40, col.sched.today + due_in, 2500, 9
    col.update_card(card)
    for step in steps:
        step(card_id)
    result = asyncio.run(srs_util.handle_card(card_id, lang="ja", card_types=[SENTENCE_CARD], srs_today=1000))
    return result and result["second"]["due"] - 1000, col.get_card(card_id).queue


def again(card_id):
    answer(card_id, 1)


def bury(card_id):
    col.sched.bury_cards([card_id])


def rescheduling(card_id):
    filter_card(card_id, True)


def preview(card_id):
    filter_card(card_id, False)


# Midday, so Migaku's and Anki's days are the same date
migaku_day._now = lambda: datetime.combine(anki_today, datetime.min.time()).replace(hour=12).astimezone()
two_days = (2880,)
for due_in, steps, relearning_steps, expected in (
    (12, [], (10,), (12, 2)),
    (-30, [], (10,), (0, 2)),
    (12, [bury], (10,), (12, -3)),
    # Failed: due at a time today, or on a later day when the relearning step is that long
    (0, [again], (10,), (0, 1)),
    (0, [again, bury], (10,), (0, -3)),
    (0, [again], two_days, (2, 3)),
    (0, [again, bury], two_days, (2, -3)),
    # In a filtered deck, where `due` is the card's place in the deck
    (12, [rescheduling], (10,), (12, 2)),
    (12, [preview], (10,), (12, 2)),
    (0, [again, rescheduling], (10,), (0, 1)),
    (0, [again, preview], (10,), (0, 2)),
    (0, [again, rescheduling], two_days, (2, 3)),
    (0, [again, preview], two_days, (2, 2)),
    # Answered in the filtered deck
    (12, [rescheduling, again], (10,), (0, 1)),
    (12, [rescheduling, again, bury], (10,), (0, -3)),
    (12, [rescheduling, again], two_days, (2, 3)),
    (12, [preview, again], (10,), (12, 4)),
    (0, [again, preview, again], (10,), (0, 4)),
):
    names = [step.__name__ for step in steps]
    assert days_until_due(due_in, steps, relearning_steps) == expected, (due_in, names, relearning_steps, expected)
migaku_day._now = real_now


# A deck is offered and imported with all its cards, also those a filtered deck holds at the moment.
def import_deck(deck, offset=0, limit=100, **trial):
    request = {
        "deckId": deck["id"],
        "offset": offset,
        "limit": limit,
        "lang": "ja",
        "mappings": [],
        "cardTypes": [SENTENCE_CARD],
        "userToken": "",
        "srsToday": 1000,
        **trial,
    }
    return ask_import("/srs-import", request)


# Nothing is uploaded or parsed here
aqt.mw.migaku_connection = types.SimpleNamespace(is_connected=lambda: False)
[offered] = ask_import("/srs-import-info")["decks"]
assert (offered["name"], offered["cardCount"]) == ("Japanese", col.card_count()), offered
assert [card_type["isMigaku"] for card_type in offered["cardTypes"]] == [True], offered
whole = import_deck(offered)
assert whole["count"] == len(whole["cards"]) == col.card_count(), whole["count"]
in_parts = import_deck(offered, 0, 7)["cards"] + import_deck(offered, 7)["cards"]
assert in_parts == whole["cards"], "a deck imported in parts has every card once"

# It is offered the same way when a filtered deck holds all its cards
for deck in col.decks.all_names_and_ids():
    if col.decks.is_filtered(deck.id):
        col.sched.empty_filtered_deck(deck.id)
# Unburied first, since Anki would leave the buried cards out of the new filtered deck
col.sched.unbury_deck(offered["id"])
everything = col.sched.get_or_create_filtered_deck(0)
everything.name = "Everything"
everything.config.search_terms[0].search = "deck:Japanese"
everything.config.search_terms[0].limit = 1000
col.sched.add_or_update_filtered_deck(everything)
assert col.db.scalar("SELECT count() FROM cards WHERE did = ?", offered["id"]) == 0
assert ask_import("/srs-import-info")["decks"] == [offered]

# Anki takes the Default deck for empty then. Without any card it is not offered, as above.
col.sched.empty_filtered_deck(col.decks.id_for_name("Everything"))
col.set_deck(col.find_cards("deck:Japanese")[:2], 1)
everything = col.sched.get_or_create_filtered_deck(col.decks.id_for_name("Everything"))
everything.config.search_terms[0].search = "deck:Default"
col.sched.add_or_update_filtered_deck(everything)
assert col.db.scalar("SELECT count() FROM cards WHERE did = 1") == 0
assert {deck["name"]: deck["cardCount"] for deck in ask_import("/srs-import-info")["decks"]} == {
    "Default": 2,
    "Japanese": offered["cardCount"] - 2,
}

# Suspended cards are left out of an import, and a client that asks is told how many each deck has.
col.sched.suspend_cards(col.find_cards("deck:Default"))
counts = {
    deck["name"]: (deck["cardCount"], deck["suspendedCardCount"])
    for deck in ask_import("/srs-import-info?withSuspendedCounts=1")["decks"]
}
assert counts == {"Default": (2, 2), "Japanese": (offered["cardCount"] - 2, 0)}, counts
# Versions of Migaku that do not ask refuse an answer with a field they do not know
assert all("suspendedCardCount" not in deck for deck in ask_import("/srs-import-info")["decks"])

# A free trial spends its cards on cards that can be imported, not on suspended ones.
def import_in_trial(deck_id, remaining, offset=0):
    batch = import_deck({"id": deck_id}, offset, 20, isFreeTrial=True, freeTrialRemainingCards=remaining)
    # Migaku takes `count` as what the batch moved on by, so no card it counts is missing
    assert batch["count"] == len(batch["cards"]), (deck_id, remaining, offset, batch["count"])
    # Migaku makes the deck and adds the cards only when it gets a name, and a trial fails on adding none
    assert (batch["deckName"] is None) == (not batch["cards"]), (deck_id, remaining, offset, batch["deckName"])
    return batch["count"]


for name, active, remaining, expected in (
    ("More than 50 cards, few active", 40, 50, [40]),
    ("More than 50 active", 60, 50, [50]),
    ("More than 50 active, few left", 60, 10, [10]),
    ("Fewer left than active", 40, 10, [10]),
    # Used up, or used beyond its end by the last batch
    ("More than 50 active, none left", 60, 0, [0]),
    ("More than 50 active, below none", 60, -5, [0]),
    ("Fewer active, none left", 40, 0, [0]),
    ("Fewer active, below none", 40, -5, [0]),
    # As many as Migaku asked for, so it asks again
    ("More than 50 active, one batch left", 60, 20, [20, 0]),
    ("Exactly one batch", 20, 50, [20, 0]),
    ("All suspended", 0, 50, [0]),
):
    trial_deck = col.decks.id(name)
    cards = [add_card(col) for _ in range(70 + active)]
    col.set_deck(cards, trial_deck)
    col.sched.suspend_cards(cards[:70])
    batches = []
    while not batches or batches[-1] == 20:
        batches.append(import_in_trial(trial_deck, remaining - sum(batches), sum(batches)))
    assert batches == expected, (name, batches)
    # Without a trial, a batch is a part of the whole deck
    without_trial = import_deck({"id": trial_deck}, 60, 20)
    assert (without_trial["count"], len(without_trial["cards"])) == (min(20, 10 + active), min(10, active)), name
    # A batch of only suspended cards still counts them all, so Migaku goes on to the next one
    only_suspended = import_deck({"id": trial_deck}, 0, 20)
    assert (only_suspended["count"], only_suspended["cards"], only_suspended["deckName"]) == (20, [], None), name

# Migaku counts only new cards against the trial. When it had all 20 of a batch already, it has the same 20 left.
assert import_in_trial(col.decks.id("More than 50 active"), 20, offset=20) == 0


async def note_picked(cid, **_):
    picked_cards.append(cid)


# With more card types than cards left, the trial still picks no more than are left, from the largest types.
many_types = col.models.new("Many Types")
col.models.add_field(many_types, col.models.new_field("Front"))
for number in range(6):
    template = col.models.new_template(f"Type {number}")
    template["qfmt"] = "%d {{Front}}" % number
    template["afmt"] = "{{Front}}"
    col.models.add_template(many_types, template)
col.models.add(many_types)
types_deck = col.decks.id("Many Types")
for number in range(12):
    note = col.new_note(col.models.by_name("Many Types"))
    note["Front"] = f"front {number}"
    col.add_note(note, types_deck)
    # The last types have the most cards
    col.remove_cards_and_orphaned_notes([card.id for card in note.cards() if card.ord + 6 < number])
for remaining, picked in ((0, 0), (4, 4), (6, 6), (50, 50)):
    picked_cards = []
    srs_import.handle_card = note_picked
    batch = import_deck({"id": types_deck}, 0, 20, isFreeTrial=True, freeTrialRemainingCards=remaining)
    srs_import.handle_card = srs_util.handle_card
    assert batch["count"] == picked, (remaining, batch["count"])
    if remaining == 4:
        assert {col.get_card(card_id).ord for card_id in picked_cards} == {2, 3, 4, 5}, picked_cards

# The sample card comes from the card type and deck of the ids, whatever their names. Anki's search reads "_", "*" and
# ":" in a name as something else, and finds the cards of subdecks too.
plain_type = col.models.by_name("Many Types")
odd_type = col.models.copy(plain_type)
odd_type["name"] = 'Many "Types": * _'
col.models.update_dict(odd_type)
for deck_name, sample_type, front in (
    ("Sample_Deck", plain_type, "wanted"),
    ("Sample_Deck", odd_type, "odd type"),
    ("SampleXDeck", plain_type, "other deck"),
    ("Sample_Deck::Subdeck", plain_type, "subdeck"),
):
    note = col.new_note(sample_type)
    note["Front"] = front
    col.add_note(note, col.decks.id(deck_name))


def sample_front(note_type, card_ord):
    card_type_id = f"{note_type['id']}\u001f{card_ord}"
    sample = {"deckId": col.decks.id("Sample_Deck"), "cardTypeId": card_type_id}
    return ask_import("/srs-sample-card", sample)["frontHtml"]


for _ in range(10):
    assert "2 wanted" in sample_front(plain_type, 2)
    assert "1 odd type" in sample_front(odd_type, 1)

# Anything else after the language's fields is not a Migaku note type, as before.
note_type = col.models.by_name("Migaku Japanese")
col.models.add_field(note_type, col.models.new_field("My Notes"))
col.models.update_dict(note_type)
assert srs_util.nt_migaku_lang(col.models.by_name("Migaku Japanese")) is None
col.close()


col = new_collection()
note_type_mgr.install(japanese)
installed = col.models.by_name("Migaku Japanese")
col.close()


def migaku_check(names):
    """
    Runs the check on a copy of the installed Migaku Japanese note type with these field names.
    """
    return srs_util.nt_migaku_lang({**installed, "flds": [{"name": name} for name in names]})


fields = japanese.fields
added = note_fields.ADDED_FIELDS
assert migaku_check(fields) is japanese
assert migaku_check(fields + ["Source"]) is japanese
assert migaku_check(fields + added) is japanese
# The new fields may sit anywhere and in any order: users can move them.
assert migaku_check(["Source"] + fields) is japanese
assert migaku_check(fields[:3] + ["Frequency Rank", "Source"] + fields[3:]) is japanese
# The add-on's own update appends a missing language field, so a deleted one comes back after the new fields.
without_notes = [name for name in fields if name != "Notes"]
assert migaku_check(without_notes + added + ["Notes"]) is japanese
# Anything else, or a missing language field, is not a Migaku note type, as before.
assert migaku_check(fields + ["My Notes"]) is None
assert migaku_check(fields + added + ["My Notes"]) is None
assert migaku_check(without_notes + added) is None
assert migaku_check(without_notes + ["My Notes"] + added) is None
assert migaku_check(fields[:-1] + ["Source"]) is None

# A field a later release adds to the language comes back after the new fields too.
later = types.SimpleNamespace(**{**vars(japanese), "fields": fields + ["Pitch Accent"]})
original_get_lang = note_type_mgr.nt_get_lang
note_type_mgr.nt_get_lang = lambda note_type: later
assert srs_util.nt_migaku_lang({**installed, "flds": [{"name": name} for name in fields + added + ["Pitch Accent"]]}) is later
note_type_mgr.nt_get_lang = original_get_lang

# Only a note type named for Migaku and carrying the add-on's style marker counts, so users' copies do not.
assert srs_util.nt_migaku_lang({**installed, "name": "Japanese Mining", "flds": [{"name": name} for name in fields]}) is None
unmarked = {**installed, "css": installed["css"].replace(note_type_mgr.NOTE_TYPE_MARK_CSS, ""), "flds": [{"name": name} for name in fields]}
assert srs_util.nt_migaku_lang(unmarked) is None

print("srs_import_migaku_test passed")
