"""
Finds or installs a language's Migaku note type for the /anki-note-types route, against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/anki_note_types_test.py`.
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

anki_note_types = importlib.import_module("addon.anki_note_types")
note_fields = importlib.import_module("addon.note_fields")
RequestError = importlib.import_module("addon.request_error").RequestError
Languages = importlib.import_module("addon.languages").Languages

japanese = Languages["ja"]


def refused_part(body):
    try:
        anki_note_types.parse_note_type_request(body)
    except RequestError as error:
        return error.status, error.answer()
    raise AssertionError(f"{body!r} was not refused")


# A request names a language Migaku has a note type for.
assert anki_note_types.parse_note_type_request(b'{"language": "ja"}') is japanese
for body in [b"not json", b"[]", b"{}", b'{"language": 1}', b'{"language": ["ja"]}', b'{"language": {}}', b'{"language": "xx"}', b'{"language": "Japanese"}']:
    status, answer = refused_part(body)
    assert status == 400, (body, status)
    assert answer["error"] == "invalid_request", (body, answer)

# The first request installs the note type under the language's fixed id, with every field.
first = anki_note_types.note_type_for_language(col, japanese)
assert first == {
    "noteTypeId": japanese.note_type_id,
    "name": "Migaku Japanese",
    "fieldNames": japanese.fields + note_fields.ADDED_FIELDS,
    "created": True,
}, first

# Asking again answers the same note type without installing it again.
again = anki_note_types.note_type_for_language(col, japanese)
assert again == {**first, "created": False}, again
assert len([nt for nt in col.models.all_names_and_ids() if nt.name.startswith("Migaku Japanese")]) == 1

# A note type the user made under that name is answered as it is: not renamed, not given Migaku's fields.
korean = Languages["ko"]
own = col.models.new("Migaku Korean")
for name in ["Front", "Back"]:
    col.models.add_field(own, col.models.new_field(name))
template = col.models.new_template("Card 1")
template["qfmt"] = "{{Front}}"
template["afmt"] = "{{FrontSide}}<hr id=answer>{{Back}}"
col.models.add_template(own, template)
col.models.add_dict(own)
own_id = col.models.id_for_name("Migaku Korean")

answer = anki_note_types.note_type_for_language(col, korean)
assert answer == {"noteTypeId": own_id, "name": "Migaku Korean", "fieldNames": ["Front", "Back"], "created": False}, answer
assert col.models.by_name("Migaku Korean (old)") is None

print("anki_note_types_test passed")
