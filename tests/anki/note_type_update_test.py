"""
Updates the Migaku note types the way the add-on does on profile open, against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_type_update_test.py`.
"""

import importlib
import os
import sys
import tempfile
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QWidget

root = Path(__file__).parents[2]

app = QApplication([])

# Load the note type code without the add-on's package __init__ and config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
sys.modules.update({"addon": addon, "addon.config": config})

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
aqt.mw = QWidget()
aqt.mw.col = col

note_type_mgr = importlib.import_module("addon.note_type_mgr")
Languages = importlib.import_module("addon.languages").Languages


japanese = Languages["ja"]
note_type_mgr.install(japanese)


def sync_state():
    """
    Returns each Migaku note type's modification time in seconds and its sync marker, as stored in the collection.
    Anki changes both whenever a note type is saved.
    """
    rows = col.db.all("SELECT name, mtime_secs, usn FROM notetypes WHERE name LIKE 'Migaku%'")
    return {name: (mtime, usn) for name, mtime, usn in rows}


def media_times():
    media = col.media.dir()
    return {name: os.stat(os.path.join(media, name)).st_mtime_ns for name in os.listdir(media)}


# Once everything is up to date, opening the profile again saves nothing, so there is nothing new to sync.
# Anki keeps modification times in whole seconds, so the open happens in a later second than the last save.
col.db.execute("UPDATE notetypes SET usn = 0")
synced = sync_state()
media_before = media_times()
assert media_before, "no card media was installed"
time.sleep(1.1)
note_type_mgr.update_all_installed()
assert sync_state() == synced, (synced, sync_state())
assert media_times() == media_before

# A note type whose template is out of date is still brought back to the add-on's template and saved.
outdated = col.models.by_name("Migaku Japanese")
current_front = outdated["tmpls"][0]["qfmt"]
outdated["tmpls"][0]["qfmt"] = "{{Sentence}}"
col.models.update_dict(outdated)
col.db.execute("UPDATE notetypes SET usn = 0")
note_type_mgr.update_all_installed()
assert col.models.by_name("Migaku Japanese")["tmpls"][0]["qfmt"] == current_front
assert sync_state()["Migaku Japanese"][1] == -1

# A card media file that went missing is copied again.
missing = next(iter(media_before))
os.remove(os.path.join(col.media.dir(), missing))
note_type_mgr.update_all_installed()
assert os.path.exists(os.path.join(col.media.dir(), missing))

# A card media file whose content differs from the add-on's, as after a release changes it, is replaced.
changed_path = os.path.join(col.media.dir(), missing)
shipped = Path(changed_path).read_bytes()
Path(changed_path).write_bytes(b"an older version")
note_type_mgr.update_all_installed()
assert Path(changed_path).read_bytes() == shipped

col.close()
print("note_type_update_test passed")
