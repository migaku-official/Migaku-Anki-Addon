"""
Loads the add-on's connection to the browser extension with Anki's own task manager, and checks that a request made
while no extension is connected calls its error callback only once the connection's lock is free.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/connection_callbacks_unlocked_test.py`.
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
from aqt.taskman import TaskManager


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


port = free_port()
app = QCoreApplication([])


class MainWindow(QObject):
    def weakref(self):
        return self


# The connection module builds its server for Anki's main window when it is imported, so the window is a stand-in.
# The task manager is Anki's own: on the main thread it runs a task at once.
aqt.mw = MainWindow()
aqt.mw.taskman = TaskManager(aqt.mw)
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


@connection_module.with_connector_msg_callback
def request(self, msg_id=None):
    pass


lock_free_in_callback = []


def on_error(reason):
    # What a message box or a hotkey that reaches the connection would need.
    free = connection.connector_lock.tryLock()
    if free:
        connection.connector_lock.unlock()
    lock_free_in_callback.append(free)


assert connection.connector is None
request(connection, on_error=on_error, callback_on_main_thread=True)
assert lock_free_in_callback == [True], lock_free_in_callback

connection.thread.loop.call_soon_threadsafe(connection.thread.loop.stop)
print("connection_callbacks_unlocked_test passed")
