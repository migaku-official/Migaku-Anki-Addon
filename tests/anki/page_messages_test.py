"""
Sends the add-on the messages that Anki's own pages send: an edited field on a card, a click on a word, and a command of
the editor. Runs against a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/page_messages_test.py`.
"""

import base64
import importlib
import os
import re
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication
from aqt.reviewer import Reviewer

root = Path(__file__).parents[2]
app = QApplication([])

# Load the code without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
util = types.ModuleType("addon.util")
util.addon_path = lambda *parts: str(root.joinpath("src", *parts))
util.addon_web_uri = lambda *parts: ""
util.show_critical = lambda *args: None
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
config.set = lambda key, value, do_write=False: None
languages = types.ModuleType("addon.languages")
languages.Language = object
migaku_fields = types.ModuleType("addon.migaku_fields")
migaku_fields.get_migaku_fields = lambda *args: None
japanese = types.SimpleNamespace(name_en="Japanese", code="ja", remove_syntax=lambda text: text.replace("[;h]", ""))
note_type_mgr = types.ModuleType("addon.note_type_mgr")
note_type_mgr.nt_get_lang = lambda note_type: japanese
for module in (addon, util, config, languages, migaku_fields, note_type_mgr):
    sys.modules[module.__name__] = module

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
asked_audio = []
aqt.mw = types.SimpleNamespace(
    col=col,
    migaku_connection=types.SimpleNamespace(play_audio=lambda *args: asked_audio.append(args)),
)
inplace_editor = importlib.import_module("addon.inplace_editor")
click_play_audio = importlib.import_module("addon.click_play_audio")
editor = importlib.import_module("addon.editor")


class SavedNow:
    """
    Saves the note at once instead of on a thread of Anki's.
    """

    def __init__(self, parent, note):
        col.update_note(note)

    def success(self, callback):
        self.callback = callback
        return self

    def run_in_background(self):
        self.callback(None)


inplace_editor.update_note = SavedNow

note_type = col.models.by_name("Basic")
note_type["tmpls"][0]["qfmt"] = "{{editable:Front}}"
col.models.update_dict(note_type)
edited, other = [], []
for cards, front in ((edited, "街[;h]"), (other, "next")):
    note = col.new_note(col.models.by_name("Basic"))
    note["Front"] = front
    col.add_note(note, 1)
    cards.extend(note.cards())
[edited], [other] = edited, other

# An edit goes to the note whose field was edited, also when the review shows another card by then or none.
[page_note_id] = re.findall('data-note-id="([^"]*)"', edited.question())
shown_again = []
inplace_editor.reviewer_reshow = lambda reviewer: shown_again.append(reviewer.card.id)
reviewer = Reviewer.__new__(Reviewer)
reviewer.mw = types.SimpleNamespace(state="review")
for number, (shown, redrawn) in enumerate(((edited, [edited.id]), (other, []), (None, []))):
    reviewer.card = shown
    for command, text, ending, expected in (
        ("inplace-edit-submit", f"{number}[;h]", "|true", f"{number}[;h]"),
        ("inplace-edit-syntax-remove", f"{number}[;h]", "", str(number)),
    ):
        shown_again.clear()
        content = base64.b64encode(text.encode()).decode()
        message = f"{command}|{page_note_id}|Front|{content}{ending}"
        assert inplace_editor.handle_js_message((False, None), message, reviewer) == (True, None)
        assert col.get_note(edited.nid)["Front"] == expected, (number, command)
        assert col.get_note(other.nid)["Front"] == "next", (number, command)
        assert shown_again == redrawn, (number, command, shown_again)

# An edit whose note was deleted meanwhile is dropped. Anki stops calling the add-on after an error, so there is none.
gone = col.new_note(col.models.by_name("Basic"))
gone["Front"] = "gone"
col.add_note(gone, 1)
col.remove_notes([gone.id])
reviewer.card = edited
aqt.gui_hooks.webview_did_receive_js_message((False, None), f"inplace-edit-submit|{gone.id}|Front|bmV3|true", reviewer)
aqt.gui_hooks.webview_did_receive_js_message((False, None), f"inplace-edit-submit|{edited.nid}|Front|bmV3|true", reviewer)
assert col.get_note(edited.nid)["Front"] == "new"

# A click on a word asks for its audio during a review, and does nothing in a window without a card, such as the editor.
reviewer.card = edited
for window, expected in ((reviewer, [("ja", "街")]), (object(), [])):
    asked_audio.clear()
    assert click_play_audio.handle_js_message((False, None), "play_audio|街", window) == (True, None)
    assert asked_audio == expected, window

# The editor's page gets Anki's answer to its commands, such as whether a field is pinned now.
assert editor.on_migaku_bridge_cmds(None, "toggleSticky:0", lambda window, command: (command, True)) == ("toggleSticky:0", True)

print("page_messages_test passed")
