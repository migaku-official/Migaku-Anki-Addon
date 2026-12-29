"""
Checks which field each kind of definition goes into in the Generate Definitions window: "None" stands for one the note
type has no field for, writes nothing, and leaves the field saved for other note types.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/definition_fields_test.py`.
"""

import importlib
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QIcon, QLabel, QWidget

root = Path(__file__).parents[2]
app = QApplication([])
saved = {}


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


# Load the dialog without the add-on's package __init__ and the modules that need Anki's main window.
module("addon").__path__ = [str(root / "src")]
module("addon.config", get=lambda key, default=None: saved.get(key, default), set=lambda key, value, do_write=False: saved.update({key: value}))
module("addon.util", default_icon=QIcon)
module("addon.languages", Language=object)
module("addon.migaku_connection", ConnectionStatusLabel=QLabel)
module("addon.note_type_mgr")
definition_add_dialog = importlib.import_module("addon.definition_add_dialog")
definition_add_dialog.tooltip = lambda *args, **kwargs: None
lang = types.SimpleNamespace(name_en="Japanese", code="ja")

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))


def add_note_type(name, fields):
    note_type = col.models.new(name)
    for field in fields:
        col.models.add_field(note_type, col.models.new_field(field))
    template = col.models.new_template("Card 1")
    template["qfmt"] = "{{" + fields[0] + "}}"
    col.models.add_template(note_type, template)
    col.models.add(note_type)


ANSWER = {"definitions": "a definition", "googleImages": "a picture", "forvo": "a sound", "tatoeba": "an example"}


class CollectionOp:
    """
    Runs the write at once instead of in the background.
    """

    def __init__(self, parent, op):
        self.op = op

    def success(self, callback):
        self.callback = callback
        return self

    def failure(self, callback):
        return self

    def run_in_background(self):
        self.callback(self.op(col))


definition_add_dialog.CollectionOp = CollectionOp
aqt.mw = QWidget()
aqt.mw.col = col
aqt.mw.progress = types.SimpleNamespace(start=lambda **kwargs: None, finish=lambda: None)
aqt.mw.migaku_connection = types.SimpleNamespace(
    request_definitions=lambda batch, lang_code, on_done, **kwargs: on_done({note_id: ANSWER for note_id in batch})
)


def open_dialog(note_type):
    note = col.new_note(col.models.by_name(note_type))
    note.fields[0] = "街"
    col.add_note(note, 1)
    dialog = definition_add_dialog.DefinitionAddDialog(lang, col.models.by_name(note_type), [note.id])
    return dialog, lambda: dict(col.get_note(note.id).items())


def chosen(dialog):
    return {output: box.currentText() for output, box in dialog.output_boxes.items()}


def ok_enabled(dialog):
    return dialog.ok_button.isEnabled()


add_note_type("Full", ["Sentence", "Definitions", "Example Sentences", "Word Audio", "Images"])
add_note_type("Without images", ["Sentence", "Definitions", "Example Sentences", "Word Audio"])
add_note_type("Without any", ["Sentence", "Notes"])
add_note_type("Front and Back", ["Front", "Back"])

# Without a field for pictures, "None" is chosen and the pictures go nowhere.
dialog, fields = open_dialog("Without images")
assert chosen(dialog) == {
    "text": "Definitions", "example_sentences": "Example Sentences", "word_audio": "Word Audio", "images": "None"
}, chosen(dialog)
dialog.start()
assert fields() == {
    "Sentence": "街", "Definitions": "a definition", "Example Sentences": "an example", "Word Audio": "a sound"
}, fields()

# A note type with the field still gets its pictures there.
dialog, fields = open_dialog("Full")
assert chosen(dialog)["images"] == "Images", chosen(dialog)
dialog.start()
assert fields()["Images"] == "a picture", fields()

# "None" chosen by the user for a field that is there writes nothing, and is still chosen the next time.
dialog, fields = open_dialog("Full")
dialog.output_boxes["images"].setCurrentText("None")
dialog.start()
assert fields()["Images"] == "" and fields()["Definitions"] == "a definition", fields()
assert chosen(open_dialog("Full")[0])["images"] == "None"

# 0.7.2 saved the note type's first field where a field was missing. It isn't used, and the user's other choices are.
saved.clear()
saved["definition_adding"] = {
    "mapping": {"text": "Word Audio", "example_sentences": "Example Sentences", "word_audio": "Word Audio", "images": "Sentence"}
}
assert chosen(open_dialog("Without images")[0])["images"] == "None"
dialog, fields = open_dialog("Full")
assert chosen(dialog)["images"] == "Images" and chosen(dialog)["text"] == "Word Audio", chosen(dialog)

# The same when the window is first used on a note type without that field.
saved.clear()
saved["definition_adding"] = {"mapping": {"images": "Sentence"}}
dialog, fields = open_dialog("Front and Back")
dialog.output_boxes["text"].setCurrentText("Back")
dialog.start()
dialog, fields = open_dialog("Full")
assert chosen(dialog)["images"] == "Images", chosen(dialog)

# The first field stays chosen once the user chose it here.
dialog.output_boxes["images"].setCurrentText("Sentence")
dialog.start()
assert chosen(open_dialog("Full")[0])["images"] == "Sentence"

# With "None" everywhere there is nothing to generate.
saved.clear()
dialog, fields = open_dialog("Without any")
assert set(chosen(dialog).values()) == {"None"} and not ok_enabled(dialog), chosen(dialog)
dialog.output_boxes["text"].setCurrentText("Notes")
assert ok_enabled(dialog)

col.close()
print("definition_fields_test passed")
