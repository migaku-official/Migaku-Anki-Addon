"""
Starts the add-on's server thread the way Anki does and checks that it answers this computer only, takes the first of
its ports that is free, and tells the user when none is.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/server_thread_test.py`.
"""

import importlib
import io
import logging
import socket
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt.utils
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


# Load the server thread without the package __init__ files, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
sys.modules.update({"addon": addon, "addon.migaku_connection": connection})
server_thread = importlib.import_module("addon.migaku_connection.server_thread")
user_text = importlib.import_module("addon.user_text")

# The Migaku apps have to look for Anki on the same ports.
assert server_thread.PORTS == (44432, 34432, 24432), server_thread.PORTS

warnings = []
log = io.StringIO()
logging.getLogger("migaku.connection").addHandler(logging.StreamHandler(log))
aqt.mw = types.SimpleNamespace(taskman=types.SimpleNamespace(run_on_main=lambda task: task()))
aqt.utils.showWarning = lambda text, **options: warnings.append((text, options["title"]))
app = QCoreApplication([])


def start(ports):
    server_thread.PORTS = tuple(ports)
    thread = server_thread.MigakuServerThread(tornado.web.Application([]))
    thread.start()
    for _ in range(50):
        if thread.actual_port or thread.isFinished():
            break
        time.sleep(0.1)
    return thread


def stop(thread):
    thread.loop.call_soon_threadsafe(thread.loop.stop)
    assert thread.wait(5000)
    thread.http_server.stop()


def taken(port):
    other_program = socket.socket()
    # A port stays reserved for a while after a connection to it was closed.
    other_program.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    other_program.bind(("127.0.0.1", port))
    other_program.listen()
    return other_program


ports = [free_port() for _ in range(3)]
assert len(set(ports)) == 3, ports

for number_taken in range(3):
    others = [taken(port) for port in ports[:number_taken]]
    thread = start(ports)
    assert thread.actual_port == ports[number_taken], (number_taken, thread.actual_port)
    assert accepts("127.0.0.1", thread.actual_port)
    bound = [sock.getsockname()[0] for sock in thread.http_server._sockets.values()]
    assert bound == ["127.0.0.1"], bound
    assert warnings == [], warnings
    stop(thread)
    for other in others:
        other.close()

others = [taken(port) for port in ports]
thread = start(ports)
assert thread.wait(5000)
assert thread.actual_port is None
assert warnings == [(user_text.PORTS_TAKEN_TEXT, user_text.PORTS_TAKEN_TITLE)], warnings
# The log names the ports, for support.
assert str(tuple(ports)) in log.getvalue(), log.getvalue()
for other in others:
    other.close()
print("server_thread_test passed")
