"""
Sends cards to /receive on a real server and collection, with the Add window's note type, deck and field mapping
stood in for.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/card_receiver_test.py`.
"""

import asyncio
import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import tornado.httpclient
import tornado.web
from anki.collection import Collection

# Load the handler without the package __init__ files, the config module and the editor, which need Anki's main
# window. The Add window maps the card's word and sentence to the note type's two fields.
col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
words = col.decks.id("Words")
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
editor = types.ModuleType("addon.editor")
editor.__path__ = []
current_editor = types.ModuleType("addon.editor.current_editor")
current_editor.get_add_cards_info = lambda: {
    "notetype": basic,
    "fields": {"Front": "targetWord", "Back": "sentence"},
    "tags": [],
    "deck_id": words,
}
current_editor.map_to_add_cards = lambda card: False
current_editor.add_cards_add_to_history = lambda note: None
sys.modules.update(
    {
        "addon": addon,
        "addon.migaku_connection": connection,
        "addon.config": config,
        "addon.editor": editor,
        "addon.editor.current_editor": current_editor,
    }
)
card_receiver = importlib.import_module("addon.migaku_connection.card_receiver")


class MainThread:
    def run_on_main(self, task):
        task()


tooltips = []
aqt.mw = types.SimpleNamespace(col=col, taskman=MainThread(), reset=lambda: None)
aqt.utils.tooltip = tooltips.append


async def post(card):
    client = tornado.httpclient.AsyncHTTPClient()
    response = await client.fetch(
        f"http://127.0.0.1:{port}/receive", method="POST", body=json.dumps(card), raise_error=False
    )
    return response.code, json.loads(response.body)


async def check():
    # A cleared card creator sends a card with nothing in it, which would be a note showing nothing.
    code, body = await post({"targetWord": "", "sentence": " ", "translation": "", "images": []})
    assert code == 400 and body == {"success": False, "error": "The card is empty."}, (code, body)
    assert col.note_count() == 0
    assert tooltips == ["Could not create Migaku Card: The card is empty."], tooltips

    # Markup that shows nothing, such as a line break, leaves the card as empty.
    code, body = await post({"targetWord": "<br>", "sentence": "<div> </div>"})
    assert code == 400 and body == {"success": False, "error": "The card is empty."}, (code, body)
    assert col.note_count() == 0

    # Filling either mapped field is enough.
    code, body = await post({"targetWord": "", "sentence": "日本語を学ぶ"})
    assert code == 200 and body["success"] and body["created"], (code, body)
    assert col.note_count() == 1
    assert col.get_note(col.find_notes("")[0])["Back"] == "日本語を学ぶ"


async def main():
    global port
    application = tornado.web.Application([("/receive", card_receiver.CardReceiver)], connection=None)
    server = application.listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    port = sock.getsockname()[1]
    try:
        await check()
    finally:
        server.stop()


asyncio.run(main())
col.close()
print("card_receiver_test passed")
