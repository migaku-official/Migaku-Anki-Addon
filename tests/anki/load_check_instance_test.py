"""
Runs the load check while something holds this user's Anki single-instance key, as the user's own Anki does while it
is open, and checks that the load check starts an Anki of its own instead of reaching that one.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/load_check_instance_test.py`.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.pop("ANKI_SINGLE_INSTANCE_KEY", None)
# The stand-in runs as a user of its own, so it never takes the key of an Anki open on this computer.
for name in ("LOGNAME", "USER", "LNAME", "USERNAME"):
    os.environ[name] = "migaku-instance-test"

from aqt import AnkiApp
from aqt.qt import QCoreApplication, QLocalServer

root = Path(__file__).parents[2]

app = QCoreApplication([])
QLocalServer.removeServer(AnkiApp.KEY)
running_anki = QLocalServer()
assert running_anki.listen(AnkiApp.KEY), running_anki.errorString()
reached = []
running_anki.newConnection.connect(lambda: reached.append(running_anki.nextPendingConnection()))

check = subprocess.Popen(
    [sys.executable, str(root / "tests" / "anki" / "load_check.py"), "--expect-tested", "any"],
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    text=True,
)
while check.poll() is None:
    app.processEvents()
    time.sleep(0.1)
app.processEvents()
output = check.stdout.read()
running_anki.close()

assert not reached, f"the load check reached the running Anki\n{output}"
assert check.returncode == 0, output
print("load_check_instance_test passed")
