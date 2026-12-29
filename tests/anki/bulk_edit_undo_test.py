"""
Runs the dialogs that change many notes at once against a real collection, with Qt offscreen and the browser
extension's answers simulated, and checks that one Undo takes back all of it and nothing else.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/bulk_edit_undo_test.py`.
"""

import importlib
import os
import sys
import tempfile
import threading
import types
from concurrent.futures import Future
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QIcon, QLabel, Qt, QWidget

root = Path(__file__).parents[2]
app = QApplication([])

# Load the dialogs without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
errors = []
open_progress = []
util = types.ModuleType("addon.util")
util.default_icon = QIcon
util.style_list_checkboxes = lambda items: None
util.show_critical = lambda text, *args, **kwargs: errors.append(text)
languages = types.ModuleType("addon.languages")
languages.__path__ = [str(root / "src" / "languages")]
languages.Language = object
connection = types.ModuleType("addon.migaku_connection")
connection.ConnectionStatusLabel = QLabel
note_type_mgr = types.ModuleType("addon.note_type_mgr")
sys.modules.update(
    {
        "addon": addon,
        "addon.config": config,
        "addon.util": util,
        "addon.languages": languages,
        "addon.migaku_connection": connection,
        "addon.note_type_mgr": note_type_mgr,
    }
)
japanese = importlib.import_module("addon.languages.ja")
AddRemoveSyntaxDialog = importlib.import_module("addon.add_remove_syntax_dialog").AddRemoveSyntaxDialog
definition_add_dialog = importlib.import_module("addon.definition_add_dialog")
definition_add_dialog.tooltip = lambda *args, **kwargs: None
lang = types.SimpleNamespace(name_en="Japanese", code="ja", remove_syntax=japanese.remove_syntax)


class TaskManager:
    """
    Runs each task on a thread of its own, as Anki does, and waits for it.
    """

    def with_progress(self, task, on_done=None, parent=None, **kwargs):
        future = Future()

        def run():
            try:
                future.set_result(task())
            except Exception as error:
                future.set_exception(error)

        thread = threading.Thread(target=run)
        thread.start()
        thread.join()
        on_done(future)


class Extension:
    """
    Answers each request at once, or fails once `answers` runs out.
    """

    answers = 1000
    before_answer = staticmethod(lambda: None)

    def respond(self, answer, on_done, on_error):
        self.answers -= 1
        self.before_answer()
        if self.answers < 0:
            on_error("Request timed out.")
        else:
            on_done(answer)

    def request_syntax(self, batch, lang_code, on_done, on_error, **kwargs):
        self.respond([{name: f"{text}[;h]" for name, text in note.items()} for note in batch], on_done, on_error)

    def request_definitions(self, batch, lang_code, on_done, on_error, **kwargs):
        data = {"definitions": "a definition", "googleImages": "", "forvo": "", "tatoeba": ""}
        self.respond({note_id: data for note_id in batch}, on_done, on_error)


def open_collection(count, front):
    """
    A collection whose last change is an edit of the user's own, which every Undo below has to leave reachable.
    """
    col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    ids = []
    for number in range(count):
        note = col.new_note(col.models.by_name("Basic"))
        note["Front"] = front(number)
        col.add_note(note, 1)
        ids.append(note.id)
    note = col.get_note(ids[0])
    note["Back"] = "the user's edit"
    col.update_note(note)

    aqt.mw = QWidget()
    aqt.mw.col = col
    aqt.mw.taskman = TaskManager()
    aqt.mw.progress = types.SimpleNamespace(
        start=lambda **kwargs: open_progress.append(1),
        update=lambda **kwargs: None,
        finish=open_progress.clear,
        clear=open_progress.clear,
    )
    aqt.mw.migaku_connection = Extension()
    aqt.mw.reset = aqt.mw.update_undo_actions = aqt.mw.autosave = lambda: None
    aqt.mw._increase_background_ops = aqt.mw._decrease_background_ops = lambda: None
    errors.clear()
    open_progress.clear()
    return col, ids


def fronts(col, ids):
    return [col.get_note(note_id)["Front"] for note_id in ids]


def run_syntax_dialog(ids, is_remove):
    dialog = AddRemoveSyntaxDialog(lang, is_remove, ids)
    for row in range(dialog.field_list.count()):
        item = dialog.field_list.item(row)
        if item.text() == "Front":
            item.setCheckState(Qt.CheckState.Checked)
    dialog.start()


def assert_one_undo_restores(col, ids, before):
    col.undo()
    assert fronts(col, ids) == before
    assert col.get_note(ids[0])["Back"] == "the user's edit"
    col.undo()
    assert col.get_note(ids[0])["Back"] == "", "the edit made before can no longer be undone"


# Removing
col, ids = open_collection(250, lambda number: f"街[まち;n2] を{number}")
before = fronts(col, ids)
run_syntax_dialog(ids, is_remove=True)
assert errors == [], errors
assert fronts(col, ids) == [f"街を{number}" for number in range(250)]
assert col.undo_status().undo == "Remove Japanese Language Syntax"
assert_one_undo_restores(col, ids, before)

# A note without syntax is not saved, so Anki has nothing of it to sync.
col, ids = open_collection(2, lambda number: "街[まち;n2]" if number else "街")
modified = col.get_note(ids[0]).mod
col.db.execute("update notes set mod = mod - 100")
run_syntax_dialog(ids, is_remove=True)
assert col.get_note(ids[0]).mod == modified - 100
assert col.get_note(ids[1])["Front"] == "街"

# With nothing to change, there is nothing to undo either.
col, ids = open_collection(2, lambda number: "街")
last_change = col.undo_status().undo
run_syntax_dialog(ids, is_remove=True)
assert col.undo_status().undo == last_change

# Adding, over more batches than Anki keeps undo entries
AddRemoveSyntaxDialog.BATCH_SIZE = 5
col, ids = open_collection(200, lambda number: f"街{number}")
before = fronts(col, ids)
run_syntax_dialog(ids, is_remove=False)
assert errors == [], errors
assert fronts(col, ids) == [f"街{number}[;h]" for number in range(200)]
assert_one_undo_restores(col, ids, before)

# The batches written before an error are undone together too.
col, ids = open_collection(200, lambda number: f"街{number}")
aqt.mw.migaku_connection.answers = 3
run_syntax_dialog(ids, is_remove=False)
assert errors == ["Request timed out."], errors
assert [front.endswith("[;h]") for front in fronts(col, ids)].count(True) == 15
assert_one_undo_restores(col, ids, before)

# Definitions, over more batches than Anki keeps undo entries
col, ids = open_collection(600, lambda number: f"街{number}")
dialog = definition_add_dialog.DefinitionAddDialog(lang, col.models.by_name("Basic"), ids)
for box in (dialog.search_field_box, dialog.output_boxes["text"]):
    box.setCurrentText("Front")
before = fronts(col, ids)
dialog.start()
assert errors == [], errors
assert all("a definition" in front for front in fronts(col, ids))
assert_one_undo_restores(col, ids, before)

# Started again after an error, it goes on with the notes that are left. With other settings it starts from the beginning.
for output_field, twice in (("Front", 0), ("Back", 15)):
    col, ids = open_collection(40, lambda number: f"街{number}")
    dialog = definition_add_dialog.DefinitionAddDialog(lang, col.models.by_name("Basic"), ids)
    for box in (dialog.search_field_box, dialog.output_boxes["text"]):
        box.setCurrentText("Front")
    aqt.mw.migaku_connection.answers = 1
    dialog.start()
    assert errors == ["Request timed out."], errors
    aqt.mw.migaku_connection.answers = 1000
    dialog.output_boxes["text"].setCurrentText(output_field)
    dialog.start()
    added = ["".join(col.get_note(note_id).fields).count("a definition") for note_id in ids]
    assert added == [2] * twice + [1] * (40 - twice), (output_field, added)

# A card made in Anki between two batches is not taken back with them.
def add_card_before_third_answer():
    if aqt.mw.migaku_connection.answers == 997:
        other = aqt.mw.col.new_note(aqt.mw.col.models.by_name("Basic"))
        other["Front"] = "made meanwhile"
        aqt.mw.col.add_note(other, 1)


col, ids = open_collection(20, lambda number: f"街{number}")
before = fronts(col, ids)
aqt.mw.migaku_connection.before_answer = add_card_before_third_answer
run_syntax_dialog(ids, is_remove=False)
col.undo()
assert col.find_notes("made")
assert [front.endswith("[;h]") for front in fronts(col, ids)] == [True] * 10 + [False] * 10
col.undo()
assert not col.find_notes("made")
assert_one_undo_restores(col, ids, before)


# A write that fails says so and closes the progress window, which would otherwise block Anki.
def fail(*args):
    raise RuntimeError("could not save")


def run_definitions_dialog(ids):
    dialog = definition_add_dialog.DefinitionAddDialog(lang, aqt.mw.col.models.by_name("Basic"), ids)
    dialog.output_boxes["text"].setCurrentText("Front")
    dialog.start()


for run in (
    lambda ids: run_syntax_dialog(ids, is_remove=True),
    lambda ids: run_syntax_dialog(ids, is_remove=False),
    run_definitions_dialog,
):
    col, ids = open_collection(5, lambda number: "街[まち;n2]")
    col.update_notes = fail
    run(ids)
    assert errors == ["could not save"], errors
    assert not open_progress

print("Bulk edit undo tests passed")
