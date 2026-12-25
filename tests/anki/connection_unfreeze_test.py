"""
Loads the add-on's connection to the browser extension and checks that losing the extension never leaves its lock held,
and that the syntax requests behind the Migaku import take the reason they fail with.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/connection_unfreeze_test.py`.
"""

import asyncio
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
srs_util = importlib.import_module("addon.migaku_connection.srs_util")

connection = aqt.mw.migaku_connection
for _ in range(50):
    if connection.thread.actual_port is not None:
        break
    time.sleep(0.1)
assert connection.thread.actual_port == port, connection.thread.actual_port


@connection_module.with_connector_msg_callback
def request(self, msg_id=None):
    pass


def test_a_callback_that_raises_on_disconnect_leaves_the_lock_free():
    extension = object()
    connection._set_connector(extension)

    def broken_callback():
        pass

    request(connection, on_error=broken_callback)
    try:
        connection._unset_connector(extension)
    except TypeError:
        pass
    assert connection.connector_lock.tryLock(), "the connection lock is still held"
    connection.connector_lock.unlock()
    connection.msg_handlers.clear()


def test_a_callback_that_raises_on_timeout_leaves_the_lock_free():
    extension = object()
    connection._set_connector(extension)
    request(connection, on_error=lambda: None)
    (msg_id,) = connection.msg_handlers
    try:
        connection._msg_request_timed_out(msg_id)
    except TypeError:
        pass
    assert connection.connector_lock.tryLock(), "the connection lock is still held"
    connection.connector_lock.unlock()
    connection._unset_connector(extension)


def test_a_failed_syntax_request_ends_with_no_syntax():
    failing = types.SimpleNamespace(
        is_connected=lambda: True,
        request_syntax=lambda cards, lang, on_done, on_error: on_error("Browser Extension disconnected."),
    )
    aqt.mw.migaku_connection = failing
    try:
        assert asyncio.run(asyncio.wait_for(srs_util.get_syntax("ja", "猫"), 10)) is None
        assert asyncio.run(asyncio.wait_for(srs_util.build_syntax_cache({("ja", "猫")}), 10)) == {}
    finally:
        aqt.mw.migaku_connection = connection


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
connection.thread.loop.call_soon_threadsafe(connection.thread.loop.stop)
print("connection_unfreeze_test passed")
