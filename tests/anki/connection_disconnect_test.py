"""
Loads the add-on's connection to the browser extension and checks that a request pending when the extension
disconnects gets exactly one error, and that its timeout does not answer it again.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/connection_disconnect_test.py`.
"""

import importlib
import socket
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from aqt.qt import QCoreApplication, QObject


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


port = free_port()
app = QCoreApplication([])

# The connection module builds its server for Anki's main window when it is imported, so the window is a stand-in.
aqt.mw = QObject()
aqt.mw.taskman = types.SimpleNamespace(run_on_main=lambda task: task())
aqt.mw.mediaServer = types.SimpleNamespace(getPort=lambda: 40000)
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
sys.modules.update({"addon": addon, "addon.config": config})
# The connection module starts to listen when it is imported, and the add-on's own ports can belong to a running Anki.
importlib.import_module("addon.util").PORTS = (port,)
connection_module = importlib.import_module("addon.migaku_connection")

connection = aqt.mw.migaku_connection
for _ in range(50):
    if connection.thread.actual_port is not None:
        break
    time.sleep(0.1)
assert connection.thread.actual_port == port, connection.thread.actual_port
errors = []
extension = object()
connection._set_connector(extension)


@connection_module.with_connector_msg_callback
def request(self, msg_id=None):
    pass


request(connection, on_error=errors.append, timeout=60)
assert len(connection.msg_handlers) == 1
(msg_id,) = connection.msg_handlers

connection._unset_connector(extension)
assert errors == ["Browser Extension disconnected."], errors

# What the server loop runs when the request's timeout comes due.
connection._msg_request_timed_out(msg_id)
assert errors == ["Browser Extension disconnected."], errors

connection.thread.loop.call_soon_threadsafe(connection.thread.loop.stop)
print("connection_disconnect_test passed")
