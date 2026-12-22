"""
Checks that Memory's Anki import maps the cards of a Migaku note type without the user's help, and gives each card the
day it is due in Anki. Runs the add-on's real import code against real collections, with Qt offscreen.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/srs_import_migaku_test.py`.
"""

import asyncio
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
            [("/srs-import-info", srs_import.SrsImportInfoHandler), ("/srs-import", srs_import.SrsImportHandler)],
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


col = new_collection()
note_type_mgr.install(japanese)
check_imported(col, "fresh install")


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


# A deck is offered and imported with all its cards, also those a filtered deck holds at the moment.
def import_deck(deck, offset=0, limit=100):
    request = {
        "deckId": deck["id"],
        "offset": offset,
        "limit": limit,
        "lang": "ja",
        "mappings": [],
        "cardTypes": [SENTENCE_CARD],
        "userToken": "",
        "srsToday": 1000,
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

col.close()
print("srs_import_migaku_test passed")
