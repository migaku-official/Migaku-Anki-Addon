"""
Installs and updates the Migaku note types the way the add-on does on profile open, against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_type_install_test.py`.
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

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
aqt.mw = QWidget()
aqt.mw.col = col

note_type_mgr = importlib.import_module("addon.note_type_mgr")
note_fields = importlib.import_module("addon.note_fields")
Languages = importlib.import_module("addon.languages").Languages


def field_names(name):
    return [field["name"] for field in col.models.by_name(name)["flds"]]


japanese = Languages["ja"]
korean = Languages["ko"]

# A note type created now has every field from the start.
note_type_mgr.install(japanese)
assert field_names("Migaku Japanese") == japanese.fields + note_fields.ADDED_FIELDS, field_names("Migaku Japanese")

# A note type made by an older add-on lacks the new fields, and opening the profile does not add them.
note_type_mgr.install(korean)
older = col.models.by_name("Migaku Korean")
for field in [field for field in older["flds"] if field["name"] in note_fields.ADDED_FIELDS]:
    col.models.remove_field(older, field)
col.models.update_dict(older)
col.db.execute("UPDATE col SET ls = scm")

note_type_mgr.update_all_installed()

assert field_names("Migaku Korean") == korean.fields, field_names("Migaku Korean")
assert field_names("Migaku Japanese") == japanese.fields + note_fields.ADDED_FIELDS
assert not col.schema_changed()

col.close()
print("note_type_install_test passed")
