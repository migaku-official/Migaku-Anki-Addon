"""
Starts the add-on's server thread the way Anki does and checks it answers this computer only.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/server_thread_test.py`.
"""

import importlib
import socket
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import tornado.web
from aqt.qt import QCoreApplication


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def accepts(address, port):
    try:
        with socket.create_connection((address, port), timeout=1):
            return True
    except OSError:
        return False


port = free_port()

# Load the server thread without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: port if key == "port" else default
util = types.ModuleType("addon.util")
util.DEFAULT_PORT = 44432
sys.modules.update(
    {"addon": addon, "addon.migaku_connection": connection, "addon.config": config, "addon.util": util}
)
server_thread = importlib.import_module("addon.migaku_connection.server_thread")

app = QCoreApplication([])
thread = server_thread.MigakuServerThread(tornado.web.Application([]))
thread.start()
for _ in range(50):
    if thread.actual_port:
        break
    time.sleep(0.1)

assert thread.actual_port == port, thread.actual_port
assert accepts("127.0.0.1", port)
bound = [sock.getsockname()[0] for sock in thread.http_server._sockets.values()]
assert bound == ["127.0.0.1"], bound

thread.loop.call_soon_threadsafe(thread.loop.stop)
thread.wait(5000)
print("server_thread_test passed")
