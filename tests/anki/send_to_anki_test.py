"""
Sends whole decks through /anki-add-note and finds or creates their decks through /anki-decks, on a real server and
collection, with the writes on a stand-in for Anki's main thread.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/send_to_anki_test.py`.
"""

import asyncio
import importlib
import json
import os
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import tornado.httpclient
import tornado.web
from anki.collection import Collection

# Load the handlers without the package __init__ files, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
add_note_handler = importlib.import_module("addon.migaku_connection.add_note_handler")
review_data_handlers = importlib.import_module("addon.migaku_connection.review_data_handlers")
sync_status = importlib.import_module("addon.migaku_connection.sync_status")
add_note = importlib.import_module("addon.add_note")
migaku_day = importlib.import_module("addon.migaku_day")


class MainThread:
    """
    Runs each task on a thread of its own, the way Anki runs run_on_main tasks on the Qt main thread.
    A test can make a sync start just before a given task, counted from 1.
    """

    tasks = 0
    sync_starts_before = None

    def run_on_main(self, task):
        self.tasks += 1
        if self.tasks == self.sync_starts_before:
            aqt.gui_hooks.sync_will_start()
        threading.Thread(target=task, name="main").start()


# Each time Anki would update its Edit menu, the label its Undo item would show.
undo_labels = []
aqt.mw = types.SimpleNamespace(
    col=None, taskman=MainThread(), update_undo_actions=lambda: undo_labels.append(aqt.mw.col.undo_status().undo)
)
sync_status.register_hooks()

# A collection made 100 days ago, so Anki's today is not day 0 and a due day is told apart from days from today.
path = os.path.join(tempfile.mkdtemp(), "collection.anki2")
Collection(path).close()
col = Collection(path)
col.db.execute("UPDATE col SET crt = crt - ?", 100 * 86400)
col.close()
col = Collection(path)
assert col.sched.today >= 100, col.sched.today
aqt.mw.col = col
basic = col.models.by_name("Basic")
deck = col.decks.id("Mined")

REVIEW = {
    "type": 2,
    "queue": 2,
    "due": 40,
    "interval": 40,
    "ease": 2500,
    "reviews": 7,
    "lapses": 1,
    "memoryState": {"stability": 61.5, "difficulty": 5.2},
    "lastReview": -3,
}
NEW = {"type": 0, "queue": 0, "due": None, "interval": 0, "ease": 2500, "reviews": 0, "lapses": 0, "memoryState": None, "lastReview": None}


def entry(card_id, front="学ぶ", back="まなぶ", schedule=None, deck_id=None):
    return {
        "deckId": deck_id or deck,
        "noteTypeId": basic["id"],
        "note": {
            "guid": f"guid-{card_id}",
            "tags": [f"Migaku::card::{card_id}"],
            "fields": [{"name": "Front", "html": front, "mediaIds": []}, {"name": "Back", "html": back, "mediaIds": []}],
        },
        "media": [],
        **({"schedule": schedule} if schedule is not None else {}),
    }


async def post(path, body):
    client = tornado.httpclient.AsyncHTTPClient()
    response = await client.fetch(
        tornado.httpclient.HTTPRequest(f"http://127.0.0.1:{port}{path}", method="POST", body=json.dumps(body)),
        raise_error=False,
    )
    return response.code, json.loads(response.body)


def card_of(card_id):
    note_id = col.db.scalar("SELECT id FROM notes WHERE guid = ?", f"guid-{card_id}")
    (card,) = col.get_note(note_id).cards()
    return card


def schedule_of(card):
    memory = card.memory_state
    return (
        card.type,
        card.queue,
        card.due - col.sched.today if card.type == 2 else None,
        card.ivl,
        card.factor,
        card.reps,
        card.lapses,
        (round(memory.stability, 3), round(memory.difficulty, 3)) if memory else None,
    )


async def check():
    # A deck is found by Anki's own name matching, in any case and with subdecks, or created once.
    code, body = await post("/anki-decks", {"name": "Japanese::Sent"})
    assert code == 200 and body["created"] is True and body["name"] == "Japanese::Sent", (code, body)
    sent = body["deckId"]
    code, body = await post("/anki-decks", {"name": "japanese::sent"})
    assert code == 200 and body == {"deckId": sent, "name": "Japanese::Sent", "created": False}, (code, body)
    assert col.decks.get(sent)["dyn"] == 0
    filtered = col.decks.new_filtered("Filtered")
    code, body = await post("/anki-decks", {"name": "Filtered"})
    assert code == 400 and body == {"error": "deck_filtered"}, (code, body)
    # A deck under a filtered deck cannot be made, since a filtered deck holds no decks of its own.
    code, body = await post("/anki-decks", {"name": "Filtered::Child"})
    assert code == 400 and body == {"error": "deck_filtered"}, (code, body)
    for name in ("", "   ", "Japanese::::Sent", "Japanese:: ", "Japanese:: ::Sent", "Japanese:::", "Japanese:: : ", ":", 7):
        code, body = await post("/anki-decks", {"name": name})
        assert code == 400 and body == {"error": "invalid_request", "part": "name"}, (name, code, body)
    assert col.decks.id_for_name("blank") is None and col.decks.id_for_name("Japanese::blank") is None
    # A part that only has a `:` at one end is not blank, and Anki leaves the `:` out.
    for name, created in ((":Kana", "Kana"), ("Kana:::Quiz", "Kana::Quiz")):
        code, body = await post("/anki-decks", {"name": name})
        assert code == 200 and body["name"] == created, (name, code, body)

    # Asking without creating answers the deck Anki matches to the name, and a missing one as null, writing nothing.
    decks_before = len(col.decks.all_names_and_ids())
    code, body = await post("/anki-decks", {"name": "japanese::sent", "create": False})
    assert code == 200 and body == {"deckId": sent, "name": "Japanese::Sent", "created": False}, (code, body)
    code, body = await post("/anki-decks", {"name": "Japanese::Missing", "create": False})
    assert code == 200 and body == {"deckId": None}, (code, body)
    code, body = await post("/anki-decks", {"name": "Filtered", "create": False})
    assert code == 400 and body == {"error": "deck_filtered"}, (code, body)
    for create in (None, 0, "false"):
        code, body = await post("/anki-decks", {"name": "Japanese::Missing", "create": create})
        assert code == 400 and body == {"error": "invalid_request", "part": "create"}, (create, code, body)
    assert len(col.decks.all_names_and_ids()) == decks_before
    code, body = await post("/anki-decks", {"name": "Japanese::Explicit", "create": True})
    assert code == 200 and body["created"] is True, (code, body)

    # A language's note type is installed once, and Anki's open screens are told about it only then.
    notices = []
    aqt.gui_hooks.operation_did_execute.append(lambda changes, handler: notices.append(changes))
    code, body = await post("/anki-note-types", {"language": "ko"})
    assert code == 200 and body["name"] == "Migaku Korean" and body["created"] is True, (code, body)
    assert col.models.get(body["noteTypeId"])["name"] == "Migaku Korean"
    assert [changes.notetype for changes in notices] == [True], notices
    code, again = await post("/anki-note-types", {"language": "ko"})
    assert code == 200 and again == {**body, "created": False}, (code, again)
    assert len(notices) == 1, notices
    code, body = await post("/anki-note-types", {"language": "xx"})
    assert code == 400 and body == {"error": "invalid_request", "part": "language"}, (code, body)
    # While Anki syncs, nothing is installed.
    aqt.gui_hooks.sync_will_start()
    code, body = await post("/anki-note-types", {"language": "ja"})
    assert code == 503 and body == {"error": "anki_busy"}, (code, body)
    aqt.gui_hooks.sync_did_finish()
    assert col.models.by_name("Migaku Japanese") is None

    # A batch is written note by note, each note answered in order, and one note's problem stops none of the others.
    batch = [entry(1, schedule=REVIEW, deck_id=sent), entry(2, schedule=NEW, deck_id=sent), entry(3, deck_id=999), entry(4)]
    code, body = await post("/anki-add-note", {"notes": batch})
    assert code == 200, (code, body)
    results = body["results"]
    assert [result.get("created") for result in results] == [True, True, None, True], results
    assert results[2] == {"error": "deck_missing"}, results

    # A new card takes the scheduling Migaku exported, and adding it with its schedule is one step in Undo.
    reviewed = card_of(1)
    assert reviewed.did == sent
    assert schedule_of(reviewed) == (2, 2, 40, 40, 2500, 7, 1, (61.5, 5.2)), schedule_of(reviewed)
    if hasattr(reviewed, "last_review_time"):
        # Three days before now, give or take the time the test takes.
        assert abs(reviewed.last_review_time - (time.time() - 3 * 86400)) < 600, reviewed.last_review_time
    assert schedule_of(card_of(2)) == (0, 0, None, 0, 2500, 0, 0, None), schedule_of(card_of(2))
    # A note sent without a schedule is a new card, as Anki makes it.
    assert card_of(4).type == 0 and card_of(4).memory_state is None
    assert col.undo_status().undo == "Add Note", col.undo_status().undo
    assert undo_labels and undo_labels[-1] == "Add Note", undo_labels
    notes_before = col.note_count()
    col.undo()
    assert col.note_count() == notes_before - 1 and col.db.scalar("SELECT count() FROM notes WHERE guid = 'guid-4'") == 0
    undo_labels.clear()
    code, body = await post("/anki-add-note", {"notes": [entry(13, schedule=REVIEW)]})
    assert code == 200 and undo_labels == ["Add Note"], (code, body, undo_labels)

    # With Migaku's day a day ahead of Anki's, a card due 40 days after Migaku's today is due 41 days after Anki's.
    anki_today = migaku_day.anki_day(col.sched.day_cutoff, datetime.now(timezone.utc))
    noon_next_day = datetime.combine(anki_today + timedelta(days=1), datetime.min.time()).replace(hour=12).astimezone()
    real_now = migaku_day._now
    migaku_day._now = lambda: noon_next_day
    try:
        code, body = await post("/anki-add-note", {"notes": [entry(14, schedule=REVIEW)]})
    finally:
        migaku_day._now = real_now
    assert code == 200 and schedule_of(card_of(14))[2] == 41, (code, body, schedule_of(card_of(14)))

    # A page that arrives after Migaku's day changed still counts from the day the request names, for the due day and
    # the last review alike, whatever day it arrives on. A day still ahead never puts the last review in the future.
    for card_id, days_ahead in ((21, 0), (22, -1), (23, -3), (24, 1)):
        counted_from = migaku_day.migaku_day(datetime.now(timezone.utc)) + timedelta(days=days_ahead)
        code, body = await post(
            "/anki-add-note",
            {"migakuDay": counted_from.isoformat(), "notes": [entry(card_id, schedule={**REVIEW, "lastReview": 0})]},
        )
        assert code == 200 and body["results"][0]["created"] is True, (code, body)
        card = card_of(card_id)
        expected = 40 + (counted_from - anki_today).days
        assert card.due - col.sched.today == expected, (days_ahead, card.due - col.sched.today, expected)
        if hasattr(card, "last_review_time"):
            reviewed_at = time.time() + min(days_ahead, 0) * 86400
            assert abs(card.last_review_time - reviewed_at) < 600, (days_ahead, card.last_review_time - reviewed_at)
    notes_before = col.note_count()
    for day in (None, "", 20261222, "20261222", "2026-12-22T04:00", "2026-02-30", "2026-W52-2", "２０２６-12-22"):
        code, body = await post("/anki-add-note", {"migakuDay": day, "notes": [entry(25, schedule=REVIEW)]})
        assert code == 400 and body == {"error": "invalid_request", "part": "migakuDay"}, (day, code, body)
    assert col.note_count() == notes_before

    # Suspension is kept for review and new cards alike.
    code, body = await post(
        "/anki-add-note",
        {"notes": [entry(5, schedule={**REVIEW, "queue": -1}), entry(6, schedule={**NEW, "queue": -1})]},
    )
    assert code == 200, (code, body)
    assert (card_of(5).type, card_of(5).queue, card_of(5).ivl) == (2, -1, 40)
    assert (card_of(6).type, card_of(6).queue) == (0, -1)

    # Sending the same deck again adds no note and moves no card: an existing note keeps its schedule, even when the
    # request carries a different one, and gets only the fields that are still empty.
    note = col.get_note(card_of(1).nid)
    note["Front"] = "edited in Anki"
    note["Back"] = ""
    col.update_note(note)
    schedules = {card_id: schedule_of(card_of(card_id)) for card_id in (1, 2, 5, 6)}
    notes_before = col.note_count()
    resend = [entry(card_id, front="sent again", back="filled", schedule=NEW) for card_id in (1, 2, 5, 6)]
    code, body = await post("/anki-add-note", {"notes": resend})
    assert code == 200, (code, body)
    assert [result["created"] for result in body["results"]] == [False] * 4, body
    assert col.note_count() == notes_before
    assert {card_id: schedule_of(card_of(card_id)) for card_id in schedules} == schedules
    note = col.get_note(card_of(1).nid)
    assert note["Front"] == "edited in Anki" and note["Back"] == "filled", note.fields
    assert body["results"][0]["filledFields"] == ["Back"], body

    # A schedule that fails to save takes its new note with it.
    update_card = col.update_card
    col.update_card = lambda card, **kwargs: (_ for _ in ()).throw(RuntimeError("disk full"))
    try:
        code, body = await post("/anki-add-note", {"notes": [entry(7, schedule=REVIEW)]})
    finally:
        col.update_card = update_card
    assert code == 200 and body["results"] == [{"error": "write_failed"}], (code, body)
    assert col.db.scalar("SELECT count() FROM notes WHERE guid = 'guid-7'") == 0
    # Adding the note and taking it away again is one step, so Undo cannot bring the note back without its schedule.
    assert col.undo_status().undo != "Delete Note", col.undo_status().undo
    col.undo()
    assert col.db.scalar("SELECT count() FROM notes WHERE guid = 'guid-7'") == 0

    # A sync that starts during a batch leaves the rest unwritten and answered as busy, so the client sends them later.
    aqt.mw.taskman.tasks = 0
    aqt.mw.taskman.sync_starts_before = 2
    code, body = await post("/anki-add-note", {"notes": [entry(8), entry(9), entry(10)]})
    aqt.mw.taskman.sync_starts_before = None
    aqt.gui_hooks.sync_did_finish()
    assert code == 200, (code, body)
    assert body["results"][0]["created"] is True and body["results"][1:] == [{"error": "anki_busy"}] * 2, body
    assert col.db.scalar("SELECT count() FROM notes WHERE guid IN ('guid-9', 'guid-10')") == 0

    # When nothing could be written, the whole request is refused, so the client retries all of it.
    aqt.mw.taskman.tasks = 0
    aqt.mw.taskman.sync_starts_before = 1
    code, body = await post("/anki-add-note", {"notes": [entry(9), entry(10)]})
    aqt.mw.taskman.sync_starts_before = None
    aqt.gui_hooks.sync_did_finish()
    assert code == 503 and body == {"error": "anki_busy"}, (code, body)

    # While a sync is already running, the request is refused without waiting on Anki's main thread.
    aqt.gui_hooks.sync_will_start()
    aqt.mw.taskman.tasks = 0
    code, body = await post("/anki-add-note", {"notes": [entry(9)]})
    aqt.gui_hooks.sync_did_finish()
    assert code == 503 and body == {"error": "anki_busy"} and aqt.mw.taskman.tasks == 0, (code, body)

    # A batch past the note limit, and schedules Migaku never sends, are refused before anything is written.
    code, body = await post("/anki-add-note", {"notes": [entry(100 + index) for index in range(add_note.MAX_NOTES + 1)]})
    assert code == 413 and body == {"error": "too_large", "maxNotes": add_note.MAX_NOTES}, (code, body)
    for schedule, part in (
        ({**REVIEW, "type": 1}, "type"),
        ({**REVIEW, "queue": 1}, "queue"),
        ({**REVIEW, "queue": 0}, "queue"),
        ({**NEW, "queue": 2}, "queue"),
        ({**REVIEW, "due": None}, "due"),
        ({**REVIEW, "due": 1_000_000}, "due"),
        ({**NEW, "due": -(2**31) - 1}, "due"),
        ({**REVIEW, "reviews": -1}, "reviews"),
        ({**REVIEW, "interval": 2**31}, "interval"),
        ({**REVIEW, "ease": 2**31}, "ease"),
        ({**REVIEW, "ease": 0}, "ease"),
        ({**REVIEW, "lapses": 2**31}, "lapses"),
        ({**REVIEW, "lastReview": 1}, "lastReview"),
        ({**REVIEW, "memoryState": {"stability": 0, "difficulty": 5}}, "memoryState"),
        ({**REVIEW, "memoryState": {"stability": 10, "difficulty": 0.5}}, "memoryState"),
        ({**REVIEW, "memoryState": {"stability": 10, "difficulty": 11}}, "memoryState"),
        ({**REVIEW, "memoryState": {"stability": float("inf"), "difficulty": 5}}, "memoryState"),
    ):
        code, body = await post("/anki-add-note", {"notes": [entry(11), entry(12, schedule=schedule)]})
        assert code == 400 and body == {"error": "invalid_request", "part": f"notes[1].schedule.{part}"}, (code, body)
    assert col.db.scalar("SELECT count() FROM notes WHERE guid IN ('guid-11', 'guid-12')") == 0
    code, body = await post("/anki-add-note", {"notes": []})
    assert code == 400 and body == {"error": "invalid_request", "part": "notes"}, (code, body)


async def main():
    global port
    application = tornado.web.Application(
        [
            ("/anki-add-note", add_note_handler.AddNoteHandler),
            ("/anki-decks", review_data_handlers.DecksHandler),
            ("/anki-note-types", review_data_handlers.NoteTypesHandler),
        ],
        connection=None,
    )
    server = application.listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    port = sock.getsockname()[1]
    try:
        await check()
    finally:
        server.stop()


asyncio.run(main())
col.close()
print("send_to_anki_test passed")
