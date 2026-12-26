"""
Checks what Memory's Anki import does with a card's files: an upload needs a valid certificate, and a file on another
website that can't be fetched is left out instead of failing the card. Also checks what the import answers while no
collection is open. Runs the add-on's real import code against real collections and servers on
this computer, with Qt offscreen. Needs Anki's Qt package, see srs_import_migaku_test.py, and `openssl`.
"""

import asyncio
import http.server
import importlib
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import requests
import tornado.httpclient
import tornado.web
from anki.collection import Collection
from aqt.qt import QApplication, QWidget

sys.path.insert(0, str(Path(__file__).parent))
from sync_server import AnkiWeb, Device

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
aqt.mw.migaku_connection = types.SimpleNamespace(is_connected=lambda: False)
aqt.mw.serverURL = lambda: "http://127.0.0.1:1/"
srs_util = importlib.import_module("addon.migaku_connection.srs_util")
srs_import = importlib.import_module("addon.migaku_connection.srs_import")
sync_status = importlib.import_module("addon.migaku_connection.sync_status")
# The waits between tries
srs_util.time = types.SimpleNamespace(sleep=lambda seconds: None, time=time.time)

PICTURE_CARD = {"id": 0x10, "lang": "ja", "fields": [
    {"name": "Sentence", "type": "TEXT"},
    {"name": "Images", "type": "IMAGE"},
    {"name": "Word Audio", "type": "AUDIO"},
]}


class Site:
    """
    A website on this computer, with a certificate only it knows when it has one, that notes every request it answers.
    """

    def __init__(self, certificate=None, answer=lambda method, path: (200, b"file"), location=None, length=None):
        self.requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(handler):
                handler.rfile.read(int(handler.headers.get("Content-Length", 0)))
                self.requests.append((handler.command, handler.path, handler.headers.get("Authorization")))
                status, body = answer(handler.command, handler.path)
                if body is None:
                    raise ConnectionAbortedError("dropped by the test")
                handler.send_response(status)
                handler.send_header("Content-Length", str(length or len(body)))
                if location:
                    handler.send_header("Location", location)
                handler.end_headers()
                handler.wfile.write(body)

            do_GET = do_PUT = reply

            def log_message(handler, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.daemon_threads = True
        # A refused certificate ends the connection early, which is expected here
        server.handle_error = lambda *args: None
        if certificate:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(certificate, certificate + ".key")
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"{'https' if certificate else 'http'}://localhost:{server.server_port}"


def new_certificate():
    path = os.path.join(tempfile.mkdtemp(), "localhost.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost",
         "-addext", "subjectAltName=DNS:localhost", "-keyout", path + ".key", "-out", path],
        check=True, capture_output=True,
    )
    return path


def storing(method, path):
    return 200, json.dumps({"filePath": "user/SRSMEDIA" + path}).encode()


def raised_by(work):
    try:
        work()
    except Exception as error:
        return error
    return None


certificate = new_certificate()
col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
aqt.mw.col = col
for name in ("local.webp", "http.webp"):
    with open(os.path.join(col.media.dir(), name), "wb") as file:
        file.write(b"file")

# An upload needs a valid certificate
unchecked = Site(certificate, storing)
srs_util.upload_host = unchecked.url
error = raised_by(lambda: srs_util._upload_media("local.webp", "token"))
assert isinstance(error, requests.exceptions.SSLError), repr(error)
assert unchecked.requests == [], unchecked.requests

# The same server once its certificate is known
# The second name is for the Anki versions that have requests use the system's certificates
for name in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
    os.environ[name] = certificate
assert srs_util._upload_media("local.webp", "token") == "r2://user/SRSMEDIA/local.webp"
assert unchecked.requests == [("PUT", "/local.webp", "Bearer token")], unchecked.requests
for name in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE"):
    del os.environ[name]

# An upload that fails for any other reason fails too
with socket.socket() as free:
    free.bind(("127.0.0.1", 0))
    NOBODY = f"http://localhost:{free.getsockname()[1]}"
srs_util.upload_host = NOBODY
assert isinstance(raised_by(lambda: srs_util._upload_media("local.webp", "token")), requests.exceptions.ConnectionError)
refusing = Site(answer=lambda method, path: (500, b"broken"))
srs_util.upload_host = refusing.url
assert "500" in str(raised_by(lambda: srs_util._upload_media("local.webp", "token", max_attempts=1)))
assert len(refusing.requests) == 5, refusing.requests


def too_slow(method, path):
    time.sleep(1)
    return 200, b"{}"


slow = Site(answer=too_slow)
srs_util.first_timeout = 0.05
srs_util.upload_host = slow.url
error = raised_by(lambda: srs_util._upload_media("local.webp", "token", max_attempts=1))
assert isinstance(error, requests.exceptions.Timeout), repr(error)
assert len(slow.requests) == 5, slow.requests

# A file on another website that can't be fetched is left out, whatever the reason, and nothing is uploaded for it
store = Site(answer=storing)
srs_util.upload_host = store.url
broken = Site(answer=lambda method, path: (500, b""))
UNREACHABLE = {
    "bad certificate": Site(certificate).url,
    "no such host": "https://no-such-host.invalid",
    "refused": NOBODY,
    "too slow": slow.url,
    "not found": Site(answer=lambda method, path: (404, b"")).url,
    "broken": broken.url,
    "no address": "https://",
    "no such name": "http://a..b",
    "a name that is too long": f"http://{'a' * 64}.example",
    "sent on to a malformed address": Site(answer=lambda method, path: (302, b""), location="http://[/a.webp").url,
}
for reason, site in UNREACHABLE.items():
    assert srs_util._upload_media(f"{site}/a.webp", "token", max_attempts=1) is None, reason
assert len(broken.requests) == 2, "a website gets two tries"
assert store.requests == [], store.requests
srs_util.first_timeout = 10

# One that can be fetched is uploaded. The download carries no sign-in.
website = Site()
assert srs_util._upload_media(f"{website.url}/b.webp", "token") == "r2://user/SRSMEDIA/b.webp"
assert website.requests == [("GET", "/b.webp", None)], website.requests
assert store.requests == [("PUT", "/b.webp", "Bearer token")], store.requests


# A website that drops the first connection is asked once more, as it can be busy with the other files of the batch
def dropping_the_first(sent):
    tries = []

    def answer(method, path):
        tries.append(path)
        return (200, b"file") if len(tries) > 1 else (200, sent)

    return Site(answer=answer, length=4), tries


for sent in (None, b"fi"):
    site, tries = dropping_the_first(sent)
    assert srs_util._upload_media(f"{site.url}/c.webp", "token") == "r2://user/SRSMEDIA/c.webp", sent
    assert tries == ["/c.webp"] * 2, (sent, tries)

# A file in Anki whose name only starts like an address
assert srs_util._upload_media("http.webp", "token") == "r2://user/SRSMEDIA/http.webp"

# So is one whose address gives no name, or none a file can have. Converting is ffmpeg's part, which is not here.
aqt.mw.migaku_connection.ffmpeg = types.SimpleNamespace(call=lambda *args: 1 / 0)
store.requests.clear()
for path in ("", "/", "/pictures/", "/?id=3", "/..", "/" + "%E7%8C%AB" * 60 + ".jpg", "/a:b%3F.jpg"):
    assert srs_util._upload_media(website.url + path, "token", max_attempts=1), path
names = [path for _, path, _ in store.requests]
assert len(set(names)) == len(names) == 7 and all(name.endswith(".webp") for name in names), names
# An image without an address is no file
assert srs_util._upload_media("", "token", max_attempts=1) is None


async def ask(path, request=None):
    routes = [
        ("/srs-import-info", srs_import.SrsImportInfoHandler),
        ("/srs-sample-card", srs_import.SrsSampleCardHandler),
        ("/srs-import", srs_import.SrsImportHandler),
    ]
    server = tornado.web.Application(routes, connection=None).listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    try:
        return await tornado.httpclient.AsyncHTTPClient().fetch(
            f"http://127.0.0.1:{sock.getsockname()[1]}{path}",
            method="GET" if request is None else "POST",
            body=None if request is None else json.dumps(request),
            raise_error=False,
            request_timeout=60,
        )
    finally:
        server.stop()


note_type = col.models.new("Pictures")
for name in ("Sentence", "Picture", "Audio"):
    col.models.add_field(note_type, col.models.new_field(name))
template = col.models.new_template("Card 1")
template["qfmt"] = "{{Sentence}}"
template["afmt"] = "{{Picture}}{{Audio}}"
col.models.add_template(note_type, template)
col.models.add(note_type)
note_type = col.models.by_name("Pictures")
deck_id = col.decks.id("Pictures")
gone = Site(answer=lambda method, path: (404, b""))


def add_card(sentence, picture="", audio="", deck_id=deck_id):
    note = col.new_note(note_type)
    note["Sentence"], note["Picture"], note["Audio"] = sentence, picture, audio
    col.add_note(note, deck_id)


add_card("gone", f'<img src="{gone.url}/a.webp">', f"[sound:{gone.url}/a.m4a]")
add_card("gone, with text", f'a note <img src="{gone.url}/a.webp">', f"another note [sound:{gone.url}/a.m4a]")
add_card("one of two", f'<img src="{gone.url}/a.webp"><img src="local.webp">')
add_card("missing in Anki", '<img src="missing.webp">')
add_card("gone, in markup", f'<div><img src="{gone.url}/a.webp"><br></div>', f"<div>[sound:{gone.url}/a.m4a]</div>")
add_card("no files", "a note", "another note")
add_card(f'in the text<img src="local.webp"><img src="{gone.url}/a.webp">')
# "&" in a name, which the field holds as "&amp;", an image without quotes, and names with the other kind of quote
for name in ("cat & dog.webp", "cat's.webp", "cat & dog.m4a"):
    Path(col.media.dir(), name).write_bytes(b"file")
add_card("codes", '<img src="cat &amp; dog.webp">', "[sound:cat &amp; dog.m4a]")
add_card("no quotes", "<img alt=cat src=local.webp class=wide>")
add_card("other attributes", """<img alt="a > b" data-src="missing.webp" src="cat's.webp"><IMG SRC='local.webp'>""")
add_card("missing twice", '<img src="missing.webp"><br><img src=missing.webp>', "[sound:missing.m4a]")

web_deck_id = col.decks.id("Web")
add_card("web", f'<img src="{gone.url}/a.webp"><img src="local.webp">', f"[sound:{gone.url}/a.m4a]", deck_id=web_deck_id)
CAT_AND_DOG = "r2://user/SRSMEDIA/cat%20%26%20dog.webp"
IMPORT = {
    "deckId": deck_id,
    "offset": 0,
    "limit": 20,
    "lang": "ja",
    "mappings": [{
        "srcId": f"{note_type['id']}\u001f0",
        "dstId": PICTURE_CARD["id"],
        "fields": [{"srcIdx": index, "dstIdx": index} for index in range(3)],
    }],
    "cardTypes": [PICTURE_CARD],
    "userToken": "token",
    "srsToday": 1000,
}
response = asyncio.run(ask("/srs-import", IMPORT))
assert response.code == 200, (response.code, response.body)
batch = json.loads(response.body)
assert batch["count"] == 11, batch
assert [card["first"]["fields"] for card in batch["cards"]] == [
    ["gone", "", ""],
    ["gone, with text", "a note", "another note"],
    ["one of two", "r2://user/SRSMEDIA/local.webp", ""],
    ["missing in Anki", "", ""],
    ["gone, in markup", "", ""],
    ["no files", "a note", "another note"],
    ["in the text", "r2://user/SRSMEDIA/local.webp", ""],
    ["codes", CAT_AND_DOG, CAT_AND_DOG.replace(".webp", ".m4a")],
    ["no quotes", "r2://user/SRSMEDIA/local.webp", ""],
    ["other attributes", "r2://user/SRSMEDIA/cat%27s.webp|r2://user/SRSMEDIA/local.webp", ""],
    ["missing twice", "", ""],
], batch["cards"]
# Each is asked for once, though more than one card has it
assert sorted(path for _, path, _ in gone.requests) == ["/a.m4a", "/a.webp"], gone.requests

# The preview shows a file in Anki through Anki's server, and one on another website from there
preview = json.loads(asyncio.run(ask("/srs-sample-card", {**IMPORT, "cardTypeId": IMPORT["mappings"][0]["srcId"], "deckId": web_deck_id})).body)
assert preview["cardInfo"]["fields"] == [
    "web", f"{gone.url}/a.webp|http://127.0.0.1:1/local.webp", f"{gone.url}/a.m4a"
], preview["cardInfo"]

# An upload that fails still fails the batch, and does not read as Anki being away
srs_util.upload_host = NOBODY
assert asyncio.run(ask("/srs-import", IMPORT)).code == 500
srs_util.upload_host = store.url

SAMPLE = {**IMPORT, "cardTypeId": IMPORT["mappings"][0]["srcId"]}
ROUTES = {"/srs-import-info": None, "/srs-sample-card": SAMPLE, "/srs-import": IMPORT}


def check_away(case, paths=ROUTES):
    for path in paths:
        request = ROUTES[path]
        response = asyncio.run(ask(path, request))
        answer = (response.code, response.headers.get("Retry-After"), json.loads(response.body))
        assert answer == (503, "10", {"error": "collection_closed"}), (case, path, answer)


# While Anki is closed to requests, the import says so
aqt.mw.col = None
check_away("no profile is open")
# Which is no answer to a request that is wrong
assert asyncio.run(ask("/srs-import")).code == 405
aqt.mw.col = col
col.close_for_full_sync()
# The sample card can still come from the open file at that moment, which is as good an answer
check_away("a full sync", ["/srs-import-info", "/srs-import"])
col.reopen(after_full_sync=True)
for path, request in ROUTES.items():
    assert asyncio.run(ask(path, request)).code == 200, path

# Also when that happens while the files are on their way
build_media_cache = srs_util.build_media_cache


async def close_meanwhile(media, user_token):
    col.close()
    return await build_media_cache(media, user_token)


srs_util.build_media_cache = close_meanwhile
response = asyncio.run(ask("/srs-import", IMPORT))
assert (response.code, json.loads(response.body)) == (503, {"error": "collection_closed"}), response.body
srs_util.build_media_cache = build_media_cache


# A normal sync is waited for, since a released Migaku would go on without the cards that are refused
class SlowLine:
    """
    Stands between a device and its sync server, and holds everything back until `open` is set.
    """

    def __init__(self, port):
        self.open = threading.Event()
        self.used = threading.Event()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.target = port
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            client, _ = self.listener.accept()
            self.used.set()
            self.open.wait()
            server = socket.create_connection(("127.0.0.1", self.target))
            for source, sink in ((client, server), (server, client)):
                threading.Thread(target=self.carry, args=(source, sink), daemon=True).start()

    @staticmethod
    def carry(source, sink):
        try:
            while data := source.recv(65536):
                sink.sendall(data)
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass


ankiweb = AnkiWeb()
try:
    device = Device(ankiweb)
    device.sync(choose="upload")
    aqt.mw.col = device.col
    deck_id = device.col.decks.id("Synced")
    note = device.col.new_note(device.col.models.by_name("Basic"))
    note["Front"] = "front"
    device.col.add_note(note, deck_id)

    line = SlowLine(ankiweb.port)
    device.auth.endpoint = f"http://127.0.0.1:{line.port}/"
    sync_status.syncing = True
    sync = threading.Thread(target=device.sync)
    sync.start()
    assert line.used.wait(20), "the sync did not start"

    answers = []
    waiting = threading.Thread(target=lambda: answers.append(
        asyncio.run(ask("/srs-import", {**IMPORT, "deckId": deck_id}))
    ))
    waiting.start()
    waiting.join(1.5)
    assert waiting.is_alive() and sync.is_alive(), [answer.code for answer in answers]
    line.open.set()
    waiting.join(30)
    sync.join(30)
    assert [(answer.code, json.loads(answer.body)["count"]) for answer in answers] == [(200, 1)], answers
finally:
    ankiweb.stop()

print("srs_import_media_test passed")
sys.stdout.flush()
# The sites' threads would keep the test open
os._exit(0)
