"""
Installs the Migaku note types under their languages' fixed ids, against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_type_id_test.py`.
"""

import importlib
import os
import sys
import tempfile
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

path = os.path.join(tempfile.mkdtemp(), "collection.anki2")
col = Collection(path)
aqt.mw = QWidget()
aqt.mw.col = col

note_type_mgr = importlib.import_module("addon.note_type_mgr")
Languages = importlib.import_module("addon.languages").Languages

japanese = Languages["ja"]
korean = Languages["ko"]
german = Languages["de"]

# No two languages share an id, or one language's install would take another's.
ids = [lang.note_type_id for lang in Languages]
assert len(set(ids)) == len(ids), ids

# A new note type gets its language's id, is marked for sync, and leaves the schema alone, so no full sync follows.
schema = col.db.scalar("SELECT scm FROM col")
note_type_mgr.install(japanese)
installed = col.models.by_name("Migaku Japanese")
assert installed["id"] == japanese.note_type_id, installed["id"]
assert installed["usn"] == -1, installed["usn"]
assert col.db.scalar("SELECT scm FROM col") == schema

# Undoing the install's last step still leaves the note type marked for sync with a real change time. A note type that
# never syncs while its notes do makes every sync fail.
col.undo()
usn, mtime = col.db.first("SELECT usn, mtime_secs FROM notetypes WHERE id = ?", japanese.note_type_id)
assert usn == -1 and mtime > 0, (usn, mtime)

# Notes use it, and it stays after the collection is opened again.
note = col.new_note(installed)
note["Sentence"] = "学ぶ"
col.add_note(note, col.decks.id("Japanese"))
col.close()
col = Collection(path)
aqt.mw.col = col
assert col.models.by_name("Migaku Japanese")["id"] == japanese.note_type_id
assert col.get_note(note.id).mid == japanese.note_type_id

# An id another note type already has is never taken: that note type stays, and the Migaku one gets a new id.
other = col.models.new("Someone else's")
col.models.add_field(other, col.models.new_field("Front"))
template = col.models.new_template("Card")
template["qfmt"] = "{{Front}}"
col.models.add_template(other, template)
other["id"] = korean.note_type_id
col.models.update(other, preserve_usn=True)
note_type_mgr.install(korean)
assert col.models.get(korean.note_type_id)["name"] == "Someone else's"
assert col.models.by_name("Migaku Korean")["id"] not in (korean.note_type_id, 0)

# A note type of the same name the add-on did not make is renamed, and the new one still gets the fixed id.
legacy = col.models.new("Migaku German")
col.models.add_field(legacy, col.models.new_field("Front"))
template = col.models.new_template("Card")
template["qfmt"] = "{{Front}}"
col.models.add_template(legacy, template)
col.models.add(legacy)
note_type_mgr.install(german)
assert col.models.by_name("Migaku German")["id"] == german.note_type_id
assert col.models.by_name("Migaku German (old)")["id"] == legacy["id"]

# A note type that is already installed keeps whatever id it has.
installed_ids = {name: col.models.by_name(name)["id"] for name in ("Migaku Japanese", "Migaku Korean")}
note_type_mgr.install(japanese)
note_type_mgr.install(korean)
assert {name: col.models.by_name(name)["id"] for name in installed_ids} == installed_ids

col.close()
print("note_type_id_test passed")
