import asyncio
import importlib
import sys
import types
from pathlib import Path


root = Path(__file__).parents[1]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import tornado.httpclient
import tornado.web
import tornado.websocket

# Load the connection modules without the package __init__ files, which need Anki.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
sys.modules.update({"addon": addon, "addon.migaku_connection": connection})
request_guard = importlib.import_module("addon.migaku_connection.request_guard")
migaku_http_handler = importlib.import_module("addon.migaku_connection.migaku_http_handler")
versions = importlib.import_module("addon.supported_versions")
migaku_connector = importlib.import_module("addon.migaku_connection.migaku_connector")

EXTENSION = "chrome-extension://lkhiljgmbeecmljiogckofcalncmfnfo"
WEB_APP = "https://study.migaku.com"
PREVIEW = "https://deploy-preview-1430--migaku-study-develop.netlify.app"
UNPACKED = "abcdefghijklmnopabcdefghijklmnop"


# Host header

assert request_guard.is_local_host("127.0.0.1:44432")
assert request_guard.is_local_host("localhost:44432")
assert request_guard.is_local_host("LOCALHOST")
assert request_guard.is_local_host("[::1]:44432")
assert not request_guard.is_local_host("attacker.example:44432")
assert not request_guard.is_local_host("127.0.0.1.attacker.example")
assert not request_guard.is_local_host("192.168.1.20:44432")
assert not request_guard.is_local_host("")
assert not request_guard.is_local_host("[::1")


# Origin header

assert request_guard.is_allowed_origin(EXTENSION)
assert request_guard.is_allowed_origin("chrome-extension://dmeppfcidcpcocleneopiblmpnbokhep")
assert not request_guard.is_allowed_origin("chrome-extension://kcfempoliefkhjhfgpfcobedfmeihhhn")
assert request_guard.is_allowed_origin(f"chrome-extension://{UNPACKED}", [UNPACKED])
assert request_guard.is_allowed_origin(WEB_APP)
assert request_guard.is_allowed_origin("https://study.dev.migaku.com")
assert request_guard.is_allowed_origin("https://migaku-study-develop.netlify.app")
assert request_guard.is_allowed_origin(PREVIEW)
assert request_guard.is_allowed_origin("https://feat-example--migaku-study-develop.netlify.app")
assert request_guard.is_allowed_origin("https://6757b1e2f3a4c50008d9e0f1--migaku-study-develop.netlify.app")
assert request_guard.is_allowed_origin("http://localhost:3000")
assert request_guard.is_allowed_origin("http://127.0.0.1:5173")
assert not request_guard.is_allowed_origin("chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
assert not request_guard.is_allowed_origin("moz-extension://0b1c9b1e-0000-4000-8000-000000000000")
assert not request_guard.is_allowed_origin("https://attacker.example")
assert not request_guard.is_allowed_origin("https://study.migaku.com.attacker.example")
assert not request_guard.is_allowed_origin("http://study.migaku.com")
assert not request_guard.is_allowed_origin("https://localhost")
assert not request_guard.is_allowed_origin("null")
for look_alike in (
    "https://evil-migaku-study-develop.netlify.app",
    "https://a.b--migaku-study-develop.netlify.app",
    "https://--migaku-study-develop.netlify.app",
    "https://migaku-study-develop.netlify.app.example.com",
    "https://deploy-preview-1--migaku-study-develop.netlify.app.example.com",
    "https://deploy-preview-1--migaku-study-developXnetlify.app",
    "https://attacker.example/deploy-preview-1--migaku-study-develop.netlify.app",
    "https://deploy-preview-1--other-site.netlify.app",
    "http://migaku-study-develop.netlify.app",
    "http://deploy-preview-1--migaku-study-develop.netlify.app",
    "https://migaku-study-develop.netlify.app:8443",
    "https://deploy-preview-1--migaku-study-develop.netlify.app:8443",
    "https://deploy-preview-1--migaku-study-develop.netlify.app\n",
):
    assert not request_guard.is_allowed_origin(look_alike), look_alike


# Why a request is refused

assert request_guard.refusal("127.0.0.1:44432", None) is None
assert request_guard.refusal("127.0.0.1:44432", EXTENSION) is None
assert request_guard.refusal("127.0.0.1:44432", f"chrome-extension://{UNPACKED}", {UNPACKED}) is None
assert request_guard.refusal("attacker.example:44432", EXTENSION) == "Refused: the Host header does not name this computer."
assert request_guard.refusal("attacker.example:44432", None) == "Refused: the Host header does not name this computer."
assert request_guard.refusal("127.0.0.1:44432", "https://attacker.example") == "Refused: https://attacker.example is not a Migaku app."
assert request_guard.refusal("127.0.0.1:44432", "http://127.0.0.1:5173", anki_port=40001) is None
for card_page in ("http://127.0.0.1:40001", "http://localhost:40001"):
    assert request_guard.refusal("127.0.0.1:44432", card_page, anki_port=40001) == f"Refused: {card_page} is Anki's own page."
assert request_guard.refusal("127.0.0.1:44432", None, anki_port=40001) is None
unknown_extension = request_guard.refusal("127.0.0.1:44432", f"chrome-extension://{UNPACKED}")
assert unknown_extension.startswith(f"Refused: chrome-extension://{UNPACKED} is not a Migaku extension."), unknown_extension
assert "extra_browser_extension_ids" in unknown_extension


# The handlers on a running server

handled = []


class RecordingHandler(migaku_http_handler.MigakuHTTPHandler):
    def get(self):
        handled.append("GET")
        self.finish("ok")

    def post(self):
        handled.append("POST")
        self.finish("ok")


class RecordingConnector(migaku_connector.MigakuConnector):
    def open(self):
        handled.append("WebSocket")

    def on_close(self):
        pass


async def fetch(method, headers, body=None):
    client = tornado.httpclient.AsyncHTTPClient()
    request = tornado.httpclient.HTTPRequest(
        f"http://127.0.0.1:{port}/route", method=method, headers=headers, body=body
    )
    response = await client.fetch(request, raise_error=False)
    return response


async def open_socket(headers):
    request = tornado.httpclient.HTTPRequest(f"ws://127.0.0.1:{port}/socket", headers=headers)
    try:
        socket = await tornado.websocket.websocket_connect(request)
    except tornado.httpclient.HTTPClientError as error:
        return error.code
    socket.close()
    return 101


async def check_server():
    handled.clear()

    response = await fetch("GET", {})
    assert response.code == 200, response.code
    assert "Access-Control-Allow-Origin" not in response.headers

    response = await fetch("POST", {"Origin": EXTENSION}, body="x=1")
    assert response.code == 200, response.code
    assert response.headers["Access-Control-Allow-Origin"] == EXTENSION
    assert response.headers["Vary"] == "Origin"
    assert response.headers["X-Migaku-Addon-Version"] == "git"
    assert response.headers["X-Migaku-Anki-Version"] == "26.09.5"
    assert response.headers["X-Migaku-Anki-Tested"] == "true"
    assert response.headers["X-Migaku-Anki-Tested-From"] == versions.display(versions.TESTED_FROM)
    assert response.headers["X-Migaku-Anki-Tested-Until"] == versions.display(versions.TESTED_UNTIL)
    assert response.headers["Access-Control-Expose-Headers"] == (
        "X-Migaku-Addon-Version, X-Migaku-Anki-Version, X-Migaku-Anki-Tested, "
        "X-Migaku-Anki-Tested-From, X-Migaku-Anki-Tested-Until"
    )

    for origin in (WEB_APP, PREVIEW):
        response = await fetch("OPTIONS", {"Origin": origin})
        assert response.code == 204, response.code
        assert response.headers["Access-Control-Allow-Origin"] == origin

    response = await fetch("POST", {"Origin": PREVIEW}, body="x=1")
    assert response.code == 200, response.code
    assert response.headers["Access-Control-Allow-Origin"] == PREVIEW

    assert handled == ["GET", "POST", "POST"], handled
    handled.clear()

    response = await fetch("POST", {"Origin": "https://attacker.example"}, body="x=1")
    assert response.code == 403, response.code
    assert response.body == b"Refused: https://attacker.example is not a Migaku app.", response.body
    assert "Access-Control-Allow-Origin" not in response.headers

    response = await fetch("OPTIONS", {"Origin": "https://attacker.example"})
    assert response.code == 403, response.code
    assert "Access-Control-Allow-Origin" not in response.headers

    response = await fetch("GET", {"Host": "attacker.example:44432"})
    assert response.code == 403, response.code

    response = await fetch("POST", {"Host": "attacker.example", "Origin": EXTENSION}, body="x=1")
    assert response.code == 403, response.code
    assert "Access-Control-Allow-Origin" not in response.headers

    assert handled == [], handled

    assert await open_socket({"Origin": EXTENSION}) == 101
    assert handled == ["WebSocket"], handled
    handled.clear()

    response = await fetch("GET", {"Origin": f"chrome-extension://{UNPACKED}"})
    assert response.code == 403, response.code
    application.settings["extra_browser_extension_ids"] = frozenset({UNPACKED})
    response = await fetch("GET", {"Origin": f"chrome-extension://{UNPACKED}"})
    assert response.code == 200, response.code
    assert await open_socket({"Origin": f"chrome-extension://{UNPACKED}"}) == 101
    application.settings["extra_browser_extension_ids"] = frozenset()
    handled.clear()

    application.settings["anki_port"] = 40001
    response = await fetch("POST", {"Origin": "http://127.0.0.1:40001"}, body="x=1")
    assert response.code == 403, response.code
    assert "Access-Control-Allow-Origin" not in response.headers
    assert await open_socket({"Origin": "http://127.0.0.1:40001"}) == 403
    assert handled == [], handled

    assert await open_socket({"Origin": "https://attacker.example"}) == 403
    assert await open_socket({"Origin": EXTENSION, "Host": "attacker.example"}) == 403
    assert handled == [], handled


async def main():
    global port, application
    application = tornado.web.Application(
        [("/route", RecordingHandler), ("/socket", RecordingConnector)], connection=None, anki_version="26.09.5"
    )
    server = application.listen(0, address="127.0.0.1")
    (socket,) = server._sockets.values()
    port = socket.getsockname()[1]
    try:
        await check_server()
    finally:
        server.stop()


asyncio.run(main())
print("request_guard_test passed")
