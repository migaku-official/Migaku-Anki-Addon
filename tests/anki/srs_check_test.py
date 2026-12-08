"""
Runs /srs-check on a real server and checks its exact body and the add-on version header.
Released Migaku cores decode this body strictly, so a key added to it makes them treat the add-on as too old.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/srs_check_test.py`.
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

# Load the route without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})

aqt.mw = QWidget()
aqt.mw.col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
srs_import = importlib.import_module("addon.migaku_connection.srs_import")
version = importlib.import_module("addon.version")

EXTENSION = "chrome-extension://lkhiljgmbeecmljiogckofcalncmfnfo"


async def check(port):
    client = tornado.httpclient.AsyncHTTPClient()
    response = await client.fetch(
        tornado.httpclient.HTTPRequest(f"http://127.0.0.1:{port}/srs-check", headers={"Origin": EXTENSION})
    )
    assert json.loads(response.body) == {"ok": True, "version": "4"}, response.body
    assert response.headers["X-Migaku-Addon-Version"] == version.VERSION_STRING, response.headers
    assert response.headers["X-Migaku-Anki-Version"] == "26.11b1", response.headers
    assert response.headers["X-Migaku-Anki-Tested"] == "false", response.headers
    assert response.headers["Access-Control-Expose-Headers"] == (
        "X-Migaku-Addon-Version, X-Migaku-Anki-Version, X-Migaku-Anki-Tested, "
        "X-Migaku-Anki-Tested-From, X-Migaku-Anki-Tested-Until"
    ), response.headers
    assert response.headers["Access-Control-Allow-Origin"] == EXTENSION, response.headers


async def main():
    application = tornado.web.Application(
        [("/srs-check", srs_import.SrsCheckHandler)],
        connection=types.SimpleNamespace(is_connected=lambda: True),
        anki_version="26.11b1",
    )
    server = application.listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    try:
        await check(sock.getsockname()[1])
    finally:
        server.stop()


asyncio.run(main())
aqt.mw.col.close()
print("srs_check_test passed")
