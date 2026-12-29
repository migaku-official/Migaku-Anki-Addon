"""
Installs and updates the Migaku note types the way the add-on does on profile open, against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_type_install_test.py`.
"""

import importlib
import os
import re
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
styles = "".join(col.models.by_name(name)["css"] for name in ("Migaku Japanese", "Migaku Korean"))
assert media_before.keys() == set(re.findall(r"url\('/([^']+)'\)", styles)), "the media folder has other fonts than the cards use"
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

# A Migaku note type that lacks one of its language's fields is left as it is when the profile opens, since adding the
# field would make Anki replace the whole collection. The user's cards keep the templates Anki left them with.
note_type_mgr.add_fields(col, note_type_mgr.missing_fields(col, True))
deleted = col.models.by_name("Migaku Japanese")
for field in [field for field in deleted["flds"] if field["name"] == "Notes"]:
    col.models.remove_field(deleted, field)
deleted["tmpls"][0]["qfmt"] = "{{Sentence}}"
col.models.update_dict(deleted)
col.db.execute("UPDATE col SET ls = scm")
col.db.execute("UPDATE notetypes SET usn = 0")
stored = col.models.by_name("Migaku Japanese")
note_type_mgr.update_all_installed()
assert col.models.by_name("Migaku Japanese") == stored
assert sync_state()["Migaku Japanese"][1] == 0 and not col.schema_changed()

# Once the user agrees, it gets the field and the add-on's current templates.
assert list(note_type_mgr.missing_fields(col, False)) == [col.models.id_for_name("Migaku Japanese")]
note_type_mgr.add_fields(col, note_type_mgr.missing_fields(col, True))
note_type_mgr.update_all_installed()
assert "Notes" in field_names("Migaku Japanese") and note_type_mgr.missing_fields(col, True) == {}
assert col.models.by_name("Migaku Japanese")["tmpls"][0]["qfmt"] == current_front

# A field whose name now differs only in case counts as there, and opening the profile changes nothing.
renamed = col.models.by_name("Migaku Japanese")
[notes_field] = [field for field in renamed["flds"] if field["name"] == "Notes"]
col.models.rename_field(renamed, notes_field, "notes")
col.models.update_dict(renamed)
col.db.execute("UPDATE col SET ls = scm")
stored = col.models.by_name("Migaku Japanese")
note_type_mgr.update_all_installed()
assert note_type_mgr.missing_fields(col, True) == {}
assert col.models.by_name("Migaku Japanese") == stored and not col.schema_changed()

# It still gets the add-on's current templates, with the field under the user's name, and shows its content.
renamed = col.models.by_name("Migaku Japanese")
renamed_back = renamed["tmpls"][0]["afmt"]
renamed["tmpls"][0]["afmt"] = "{{FrontSide}}"
col.models.update_dict(renamed)
note_type_mgr.update_all_installed()
assert col.models.by_name("Migaku Japanese")["tmpls"][0]["afmt"] == renamed_back
assert "{{#notes}}" in renamed_back and not re.search(r"{{[^{}]*Notes}}", renamed_back), renamed_back
note = col.new_note(col.models.by_name("Migaku Japanese"))
note["Sentence"], note["notes"] = "街", "my own words"
col.add_note(note, 1)
assert "my own words" in note.cards()[0].answer()
assert not col.schema_changed()

# A renamed card template is still the add-on's: it gets the current design under the user's name, and none is added.
template_owner = col.models.by_name("Migaku Korean")
current_front = template_owner["tmpls"][0]["qfmt"]
template_owner["tmpls"][0]["name"] = "Mine"
template_owner["tmpls"][0]["qfmt"] = current_front.replace("{{", "outdated {{", 1)
col.models.update_dict(template_owner)
col.db.execute("UPDATE col SET ls = scm")
note_type_mgr.update_all_installed()
[template] = col.models.by_name("Migaku Korean")["tmpls"]
assert template["name"] == "Mine" and template["qfmt"] == current_front, template["name"]
assert not col.schema_changed()

# With the add-on's template gone, the user's own one stays as it is.
template_owner = col.models.by_name("Migaku Korean")
template_owner["tmpls"][0]["qfmt"] = "{{Sentence}}"
col.models.update_dict(template_owner)
note_type_mgr.update_all_installed()
[template] = col.models.by_name("Migaku Korean")["tmpls"]
assert template["name"] == "Mine" and template["qfmt"] == "{{Sentence}}" and not col.schema_changed()

# A user's copy needs none of the language's fields, and still gets the current styles.
copied = col.models.copy(col.models.by_name("Migaku Korean"))
for field in [field for field in copied["flds"] if field["name"] == "Notes"]:
    col.models.remove_field(copied, field)
copied["css"] = copied["css"].replace("SUPPORT CSS STARTS###*/", "SUPPORT CSS STARTS###*/ .old {}")
col.models.update_dict(copied)
assert note_type_mgr.missing_fields(col, True) == {}
note_type_mgr.update_all_installed()
assert ".old {}" not in col.models.get(copied["id"])["css"]

# In a copy, a card template with a name of the user's own is theirs, also when it still has the add-on's scripts.
copied = col.models.get(copied["id"])
copied["tmpls"][0]["name"] = "Mine"
own_front = current_front.replace("SUPPORT JS STARTS###-->", "SUPPORT JS STARTS###--><!-- old -->")
assert own_front != current_front
copied["tmpls"][0]["qfmt"] = own_front
col.models.update_dict(copied)
note_type_mgr.update_all_installed()
[template] = col.models.get(copied["id"])["tmpls"]
assert template["name"] == "Mine" and template["qfmt"] == own_front

col.close()
print("note_type_install_test passed")
