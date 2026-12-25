"""
Switches the card type of the card under review, and checks that Undo takes back that change and then the user's own
edit before it.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/review_save_undo_test.py`.
"""

import importlib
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

# Load the module without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update(
    {
        "addon": addon,
        "addon.config": config,
    }
)
card_type_selector = importlib.import_module("addon.card_type_selector")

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
card_type_selector.handle_cmd("update_card_type|v", note, no_refresh=True)
assert col.get_note(note.id)["Is Vocabulary Card"] == "x"
assert undo_menu_updates, "the Undo menu still names the change before"

col.undo()
assert col.get_note(note.id)["Is Vocabulary Card"] == ""
assert col.get_note(other.id)["Front"] == "the user's edit"
col.undo()
assert col.get_note(other.id)["Front"] == "before", "the edit made before can no longer be undone"

print("Review save undo tests passed")
