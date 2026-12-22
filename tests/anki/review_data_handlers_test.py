"""
Runs the review-data routes on a real server, with the collection read on a stand-in for Anki's main thread.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/review_data_handlers_test.py`.
"""

import asyncio
import importlib
import json
import os
import sys
import tempfile
import threading
import types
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
# The add-on's config, which needs Anki's add-on manager, as a plain dict the test sets.
settings = {}
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: settings.get(key, default)
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
handlers = importlib.import_module("addon.migaku_connection.review_data_handlers")
sync_status = importlib.import_module("addon.migaku_connection.sync_status")

main_thread_calls = []


class MainThread:
    """
    Runs each task on one thread of its own, the way Anki runs run_on_main tasks on the Qt main thread.
    A test can make a sync start just before the task runs.
    """

    sync_starts_first = False

    def run_on_main(self, task):
        def run():
            main_thread_calls.append(threading.current_thread().name)
            if self.sync_starts_first:
                aqt.gui_hooks.sync_will_start()
            task()

        threading.Thread(target=run, name="main").start()


aqt.mw = types.SimpleNamespace(col=None, taskman=MainThread())

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
note = col.new_note(basic)
note["Front"] = "学ぶ"
col.add_note(note, col.decks.id("Words"))


async def fetch(path, method="GET", body=None, headers=False):
    client = tornado.httpclient.AsyncHTTPClient()
    request = tornado.httpclient.HTTPRequest(
        f"http://127.0.0.1:{port}{path}", method=method, body=body
    )
    response = await client.fetch(request, raise_error=False)
    if headers:
        return response.code, json.loads(response.body), response.headers
    return response.code, json.loads(response.body)


async def check():
    code, body, headers = await fetch("/anki-decks", headers=True)
    assert code == 503, (code, body)
    assert body == {"error": "collection_closed"}, body
    assert headers["Retry-After"] == "10", headers

    aqt.mw.col = col
    main_thread_calls.clear()
    code, body = await fetch("/anki-decks")
    assert code == 200, (code, body)
    assert [deck["name"] for deck in body["decks"]] == ["Words"], body
    assert main_thread_calls == ["main"], main_thread_calls

    # A card's destination can be any deck, so `all=true` adds the decks that hold no cards yet.
    col.decks.id("Mining")
    code, body = await fetch("/anki-decks?all=true")
    assert code == 200 and [deck["name"] for deck in body["decks"]] == ["Default", "Mining", "Words"], body["decks"]
    code, body = await fetch("/anki-decks?all=false")
    assert code == 200 and [deck["name"] for deck in body["decks"]] == ["Words"], body["decks"]
    code, body = await fetch("/anki-decks?all=yes")
    assert code == 400 and body == {"error": "invalid_request", "part": "all"}, (code, body)

    # With a tag, each deck also counts Migaku's own cards with it.
    code, body = await fetch("/anki-decks?tag=Migaku::language::ja")
    assert code == 200 and [deck["taggedCardCount"] for deck in body["decks"]] == [0], body["decks"]
    for tag in ("", "two%20words", "%20ja"):
        code, body = await fetch(f"/anki-decks?tag={tag}")
        assert code == 400 and body == {"error": "invalid_request", "part": "tag"}, (tag, code, body)

    # The deck and note type the add-on would put the next Migaku card in, from its config, for Migaku to start there.
    code, body = await fetch("/anki-decks?all=true")
    assert (body["defaultDeckId"], body["defaultNoteTypeId"]) == (None, None), body
    migaku = col.models.copy(basic)
    migaku["name"] = "Migaku Japanese"
    col.models.update_dict(migaku)
    settings.update(migakuDeckId=col.decks.id("Mining"), migakuNotetypeId=migaku["id"])
    code, body = await fetch("/anki-decks?all=true")
    assert (body["defaultDeckId"], body["defaultNoteTypeId"]) == (col.decks.id("Mining"), migaku["id"]), body
    settings.update(migakuNotetypeId=basic["id"])
    code, body = await fetch("/anki-decks?all=true")
    assert (body["defaultDeckId"], body["defaultNoteTypeId"]) == (None, None), body
    settings.clear()

    request = {
        "since": 0,
        "until": 10**13,
        "afterUsn": 0,
        "picks": [{"deckId": col.decks.id("Words"), "noteTypeId": basic["id"], "fieldNames": ["Front"]}],
    }
    code, body = await fetch("/anki-reviewed-cards", "POST", json.dumps(request))
    assert code == 200, (code, body)
    assert body["cards"] == [] and body["untilUsn"] == 0, body

    code, body = await fetch("/anki-reviewed-cards", "POST", json.dumps({**request, "since": "0"}))
    assert code == 400, (code, body)
    assert body == {"error": "since must be a whole number."}, body

    # Days studied: answered from the collection, and a request it cannot read is refused with why.
    days_request = {"since": 0, "until": 2**53, "picks": [{"deckId": col.decks.id("Words"), "noteTypeId": basic["id"]}]}
    code, body = await fetch("/anki-review-days", "POST", json.dumps(days_request))
    assert code == 200 and body["quarterHours"] == [] and body["missingPicks"] == [], (code, body)
    assert body["untilUsn"] == col.db.scalar("SELECT usn FROM col"), body
    code, body = await fetch("/anki-review-days", "POST", json.dumps({**days_request, "picks": []}))
    assert code == 400 and body == {"error": "invalid_request", "part": "picks"}, (code, body)

    # While Anki syncs, a read is refused at once and never queued on the main thread.
    sync_status.register_hooks()
    aqt.gui_hooks.sync_will_start()
    main_thread_calls.clear()
    for path, method, payload in (
        ("/anki-decks", "GET", None),
        ("/anki-reviewed-cards", "POST", json.dumps(request)),
        ("/anki-review-days", "POST", json.dumps(days_request)),
    ):
        code, body, headers = await fetch(path, method, payload, headers=True)
        assert code == 503 and body == {"error": "anki_busy"}, (code, body)
        assert headers["Retry-After"] == "10", headers
    assert main_thread_calls == [], main_thread_calls
    aqt.gui_hooks.sync_did_finish()

    # A sync that starts after the read was queued is still seen before the collection is touched.
    aqt.mw.taskman.sync_starts_first = True
    code, body = await fetch("/anki-decks")
    assert code == 503 and body == {"error": "anki_busy"}, (code, body)
    aqt.mw.taskman.sync_starts_first = False
    aqt.gui_hooks.sync_did_finish()

    code, body = await fetch("/anki-decks")
    assert code == 200, (code, body)

    # A full sync leaves the collection in place with its database closed.
    database = col.db
    col.db = None
    code, body, headers = await fetch("/anki-decks", headers=True)
    assert code == 503 and body == {"error": "collection_closed"}, (code, body)
    assert headers["Retry-After"] == "10", headers
    col.db = database


async def main():
    global port
    application = tornado.web.Application(
        [
            ("/anki-decks", handlers.DecksHandler),
            ("/anki-reviewed-cards", handlers.ReviewedCardsHandler),
            ("/anki-review-days", handlers.ReviewDaysHandler),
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
print("review_data_handlers_test passed")
