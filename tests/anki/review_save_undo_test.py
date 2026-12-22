"""
Saves a change to the card under review, by switching its card type and by sending it a definition from the card
creator, and checks that Undo takes back that change and then the user's own edit before it.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/review_save_undo_test.py`.
"""

import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from anki.collection import Collection

# Load both modules without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
inplace_editor = types.ModuleType("addon.inplace_editor")
inplace_editor.reviewer_reshow = lambda reviewer, mute=False: None
editor = types.ModuleType("addon.editor")
editor.__path__ = []
current_editor = types.ModuleType("addon.editor.current_editor")
current_editor.get_current_note_info = lambda: {"note": note, "reviewer": None}
current_editor.get_add_cards_info = current_editor.map_to_add_cards = current_editor.add_cards_add_to_history = None
sys.modules.update(
    {
        "addon": addon,
        "addon.migaku_connection": connection,
        "addon.config": config,
        "addon.inplace_editor": inplace_editor,
        "addon.editor": editor,
        "addon.editor.current_editor": current_editor,
    }
)
card_type_selector = importlib.import_module("addon.card_type_selector")
card_creator = importlib.import_module("addon.migaku_connection.card_creator")

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
note_type = col.models.by_name("Basic")
col.models.add_field(note_type, col.models.new_field("Is Vocabulary Card"))
col.models.update_dict(note_type)
undo_menu_updates = []
aqt.mw = types.SimpleNamespace(
    col=col,
    taskman=types.SimpleNamespace(run_on_main=lambda task: task()),
    update_undo_actions=lambda: undo_menu_updates.append(1),
)


def switch_card_type():
    card_type_selector.handle_cmd("update_card_type|v", note, no_refresh=True)


def send_definition():
    handler = types.SimpleNamespace(
        request=types.SimpleNamespace(files={}), post_process_text=lambda text, field_name: text
    )
    # A template holds, for each field, the kind of data that goes in it.
    card_creator.template_find_field_name_and_syntax_for_data_type = lambda template, data_type: ("Back", False)
    data = {"dataType": "definition", "text": "a definition", "templates": {}, "defaultTemplates": {"Basic": [1]}}
    reply = card_creator.CardCreator._handle_data_from_card_creator(handler, json.dumps(data))
    assert reply == "Added data to note.", reply


for change, field, changed in [
    (switch_card_type, "Is Vocabulary Card", "x"),
    (send_definition, "Back", "a definition"),
]:
    note = col.new_note(col.models.by_name("Basic"))
    note["Front"] = "under review"
    col.add_note(note, 1)
    # On another note, because Anki joins quick edits of one note into a single Undo.
    other = col.new_note(col.models.by_name("Basic"))
    other["Front"] = "before"
    col.add_note(other, 1)
    other["Front"] = "the user's edit"
    col.update_note(other)

    note = col.get_note(note.id)
    undo_menu_updates.clear()
    change()
    assert col.get_note(note.id)[field] == changed
    assert undo_menu_updates, "the Undo menu still names the change before"

    col.undo()
    assert col.get_note(note.id)[field] == ""
    assert col.get_note(other.id)["Front"] == "the user's edit"
    col.undo()
    assert col.get_note(other.id)["Front"] == "before", "the edit made before can no longer be undone"

print("Review save undo tests passed")
