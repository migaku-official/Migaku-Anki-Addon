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

# Load the connection modules without the package __init__ files and the config module, which need Anki.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config_values = {}
config.get = lambda key, default=None: config_values.get(key, default)
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
request_guard = importlib.import_module("addon.migaku_connection.request_guard")
migaku_http_handler = importlib.import_module("addon.migaku_connection.migaku_http_handler")
migaku_connector = importlib.import_module("addon.migaku_connection.migaku_connector")

EXTENSION = "chrome-extension://lkhiljgmbeecmljiogckofcalncmfnfo"
WEB_APP = "https://study.migaku.com"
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
assert request_guard.is_allowed_origin("http://localhost:3000")
assert request_guard.is_allowed_origin("http://127.0.0.1:5173")
assert not request_guard.is_allowed_origin("chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")
assert not request_guard.is_allowed_origin("moz-extension://0b1c9b1e-0000-4000-8000-000000000000")
assert not request_guard.is_allowed_origin("https://attacker.example")
assert not request_guard.is_allowed_origin("https://study.migaku.com.attacker.example")
assert not request_guard.is_allowed_origin("http://study.migaku.com")
assert not request_guard.is_allowed_origin("https://localhost")
assert not request_guard.is_allowed_origin("null")


# Both together

assert request_guard.is_allowed_request("127.0.0.1:44432", None)
assert request_guard.is_allowed_request("127.0.0.1:44432", EXTENSION)
assert not request_guard.is_allowed_request("127.0.0.1:44432", "https://attacker.example")
assert not request_guard.is_allowed_request("attacker.example:44432", EXTENSION)
assert not request_guard.is_allowed_request("attacker.example:44432", None)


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

    response = await fetch("OPTIONS", {"Origin": WEB_APP})
    assert response.code == 204, response.code
    assert response.headers["Access-Control-Allow-Origin"] == WEB_APP

    assert handled == ["GET", "POST"], handled
    handled.clear()

    response = await fetch("POST", {"Origin": "https://attacker.example"}, body="x=1")
    assert response.code == 403, response.code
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
    config_values["extra_browser_extension_ids"] = [UNPACKED]
    response = await fetch("GET", {"Origin": f"chrome-extension://{UNPACKED}"})
    assert response.code == 200, response.code
    assert await open_socket({"Origin": f"chrome-extension://{UNPACKED}"}) == 101
    config_values.clear()
    handled.clear()

    assert await open_socket({"Origin": "https://attacker.example"}) == 403
    assert await open_socket({"Origin": EXTENSION, "Host": "attacker.example"}) == 403
    assert handled == [], handled


async def main():
    global port
    application = tornado.web.Application(
        [("/route", RecordingHandler), ("/socket", RecordingConnector)], connection=None
    )
    server = application.listen(0, address=request_guard.LISTEN_ADDRESS)
    (socket,) = server._sockets.values()
    assert socket.getsockname()[0] == "127.0.0.1", socket.getsockname()
    port = socket.getsockname()[1]
    try:
        await check_server()
    finally:
        server.stop()


asyncio.run(main())
print("request_guard_test passed")
