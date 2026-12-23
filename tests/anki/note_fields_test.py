"""
Checks adding the new fields to Migaku note types against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/note_fields_test.py`.
"""

import importlib
import os
import sys
import tempfile
import types
from pathlib import Path

from anki.collection import Collection

addon = types.ModuleType("addon")
addon.__path__ = [str(Path(__file__).parents[2] / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.config": config})
note_fields = importlib.import_module("addon.note_fields")
note_type_mgr = importlib.import_module("addon.note_type_mgr")

BASE_FIELDS = ["Sentence", "Translation", "Target Word"]

def new_collection():
    return Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))


def add_note_type(col, name, fields, managed=True):
    note_type = col.models.new(name)
    for field in fields:
        col.models.add_field(note_type, col.models.new_field(field))
    template = col.models.new_template("Standard")
    template["qfmt"] = "{{" + fields[0] + "}}"
    template["afmt"] = "{{FrontSide}}"
    col.models.add_template(note_type, template)
    if managed:
        note_type["css"] = note_fields.NOTE_TYPE_MARK_CSS + "\n\n.card {}"
    col.models.add_dict(note_type)
    return col.models.by_name(name)


def field_names(col, name):
    return [field["name"] for field in col.models.by_name(name)["flds"]]


# Which note types are Migaku ones, and which of them lack the fields

LAYOUT_FIELDS = ["Target Word", "Is Vocabulary Card", "Is Audio Card"]

col = new_collection()
add_note_type(col, "Migaku Japanese", BASE_FIELDS)
add_note_type(col, "Migaku Korean", BASE_FIELDS + ["Source"])
add_note_type(col, "Migaku German", BASE_FIELDS + note_fields.ADDED_FIELDS)
add_note_type(col, "Migaku French", BASE_FIELDS, managed=False)
add_note_type(col, "Migaku Italian", BASE_FIELDS + ["source", "frequency", "FREQUENCY RANK"])
add_note_type(col, "Migaku Spanish", BASE_FIELDS + ["Source+"])
add_note_type(col, "My Japanese", ["Sentence"] + LAYOUT_FIELDS, managed=False)
add_note_type(col, "My Notes", ["Sentence", "Target Word", "Is Vocabulary Card"], managed=False)

migaku = sorted(note_type["name"] for note_type in note_fields.migaku_note_types(col))
assert migaku == [
    "Migaku French", "Migaku German", "Migaku Italian", "Migaku Japanese", "Migaku Korean", "Migaku Spanish", "My Japanese"
], migaku
agreed = note_type_mgr.missing_fields(col, with_added_fields=True)
missing = {col.models.get(note_type_id)["name"]: names for note_type_id, names in agreed.items()}
assert sorted(missing) == [
    "Migaku French", "Migaku Japanese", "Migaku Korean", "Migaku Spanish", "My Japanese"
], missing
assert missing["My Japanese"] == note_fields.ADDED_FIELDS, missing
assert missing["Migaku Korean"][-2:] == ["Frequency", "Frequency Rank"] and "Source" not in missing["Migaku Korean"], missing


# Adding them

note = col.new_note(col.models.by_name("Migaku Japanese"))
note["Sentence"] = "猫が好き"
col.add_note(note, col.decks.id("Default"))
col.db.execute("UPDATE col SET ls = scm")
assert not col.schema_changed()

note_type_mgr.add_fields(col, agreed)

assert col.schema_changed()
assert field_names(col, "Migaku Japanese") == BASE_FIELDS + note_fields.ADDED_FIELDS
assert field_names(col, "Migaku Korean") == BASE_FIELDS + note_fields.ADDED_FIELDS
assert field_names(col, "Migaku French") == BASE_FIELDS + note_fields.ADDED_FIELDS
assert field_names(col, "Migaku Spanish") == BASE_FIELDS + ["Source+"] + note_fields.ADDED_FIELDS
assert field_names(col, "My Japanese") == ["Sentence"] + LAYOUT_FIELDS + note_fields.ADDED_FIELDS
assert field_names(col, "Migaku Italian") == BASE_FIELDS + ["source", "frequency", "FREQUENCY RANK"]
assert field_names(col, "My Notes") == ["Sentence", "Target Word", "Is Vocabulary Card"]
assert col.get_note(note.id)["Sentence"] == "猫が好き"
assert col.get_note(note.id)["Source"] == ""
assert note_type_mgr.missing_fields(col, with_added_fields=True) == {}
col.close()


# A note type created with the fields is no schema change

col = new_collection()
col.db.execute("UPDATE col SET ls = scm")
note_type = col.models.new("Migaku Spanish")
for field in BASE_FIELDS:
    col.models.add_field(note_type, col.models.new_field(field))
note_fields.append_missing_fields(col, note_type)
template = col.models.new_template("Standard")
template["qfmt"] = "{{Sentence}}"
template["afmt"] = "{{FrontSide}}"
col.models.add_template(note_type, template)
col.models.add_dict(note_type)

assert field_names(col, "Migaku Spanish") == BASE_FIELDS + note_fields.ADDED_FIELDS
assert not col.schema_changed()
col.close()

print("note_fields_test passed")
