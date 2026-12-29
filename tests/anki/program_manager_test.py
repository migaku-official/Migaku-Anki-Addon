"""
Starts the add-on's ffmpeg and ffprobe managers with a download that fails or works, and checks how often the user is
told: once for both programs, and not again on later starts until a download has worked.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/program_manager_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from aqt.qt import QApplication, QObject

app = QApplication([])
saved = {}
shown = []
aqt.mw = QObject()
aqt.mw.progress = types.SimpleNamespace(start=lambda **kwargs: None, finish=lambda: None)


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


def start_anki(install, runs=lambda path, call: False, outcome=None, one_at_a_time=False):
    """
    Sets up both programs as a start of Anki does, on a computer without them, waits for the downloads, and answers the
    messages the user saw. `outcome` stands in for the whole download, and `one_at_a_time` ends the first one first.
    """
    for name in [name for name in sys.modules if name.split(".")[0] == "addon"]:
        del sys.modules[name]
    module("addon").__path__ = [str(root / "src")]
    module("addon.config", get=lambda key, default=None: saved.get(key, default), set=lambda key, value, do_write=False: saved.update({key: value}))
    module("addon.util", user_path=lambda name: name, show_critical=shown.append)
    module("addon.migaku_connection").__path__ = [str(root / "src" / "migaku_connection")]
    program_manager = importlib.import_module("addon.migaku_connection.program_manager")
    program_manager.program_download.program_runs = runs
    if outcome:
        program_manager.program_download.download_first_that_runs = outcome
    ProgramManager = program_manager.ProgramManager
    ProgramManager._install = install
    done = []
    finished_download = ProgramManager.finished_download

    def finish(manager):
        finished_download(manager)
        done.append(manager)

    ProgramManager.finished_download = finish
    shown.clear()
    managers = []
    for name in ("ffmpeg", "ffprobe"):
        managers.append(ProgramManager(name, aqt.mw))
        while one_at_a_time and len(done) < len(managers):
            app.processEvents()
    while len(done) < len(managers):
        app.processEvents()
    return list(shown), ProgramManager.problem


def offline(manager, uri):
    raise ConnectionError("offline")


class Online:
    """
    A server whose programs run once they are installed.
    """

    def __init__(self):
        self.installed = set()

    def install(self, manager, uri):
        self.installed.add(manager.shared_user_program_name)

    def runs(self, path, call):
        return path in self.installed


# Without internet, one message stands for both programs, and later starts are quiet. The settings can still say why.
messages, problem = start_anki(offline)
assert len(messages) == 1 and "failed" in messages[0] and problem == messages[0], messages
messages, problem = start_anki(offline)
assert messages == [] and problem.startswith("Downloading ff"), (messages, problem)

# Once a download has worked, nothing is wrong, and a later failure is told again.
server = Online()
assert start_anki(lambda manager, uri: server.install(manager, uri), server.runs) == ([], None)
messages, _ = start_anki(offline)
assert len(messages) == 1, messages

# A computer that cannot run them is told once per start.
messages, problem = start_anki(lambda manager, uri: None)
assert len(messages) == 1 and problem == messages[0] and "couldn't set up audio conversion" in problem, messages

# On a Mac the builds are not downloaded again after that. The user is not told again, and the settings can still say why.
saved.clear()


def outcome_of_remembered_builds(*args):
    return "nothing_to_try", []


saved["unusable_program_downloads"] = ["a build that doesn't run here"]
messages, problem = start_anki(offline, outcome=outcome_of_remembered_builds)
assert messages == [] and "couldn't set up audio conversion" in problem, (messages, problem)

# When one program fails and the other then works, the next failure is not told again.
saved.clear()
outcomes = [("network_failed", []), ("works", [])]
messages, _ = start_anki(offline, outcome=lambda *args: outcomes.pop(0), one_at_a_time=True)
assert len(messages) == 1, messages
assert start_anki(offline)[0] == []

print("program_manager_test passed")
