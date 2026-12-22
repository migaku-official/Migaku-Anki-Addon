"""
Pastes from a real clipboard object and checks what the add-on hands to the card: the HTML for text outside a word's
brackets, and the clipboard's plain text for text inside them.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/inplace_paste_test.py`.
"""

import importlib
import json
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from aqt.qt import QApplication, QMimeData, Qt, QUrl

root = Path(__file__).parents[2]
app = QApplication([])

# Load the editor without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
util = types.ModuleType("addon.util")
util.addon_path = lambda *parts: str(root.joinpath("src", *parts))
util.addon_web_uri = lambda *parts: ""
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
note_type_mgr = types.ModuleType("addon.note_type_mgr")
note_type_mgr.nt_get_lang = lambda note_type: None
sys.modules.update(
    {"addon": addon, "addon.util": util, "addon.config": config, "addon.note_type_mgr": note_type_mgr}
)
clipboard = types.SimpleNamespace(mimeData=lambda mode: mime)
aqt.mw = types.SimpleNamespace(
    app=types.SimpleNamespace(clipboard=lambda: clipboard, keyboardModifiers=lambda: Qt.KeyboardModifier.NoModifier),
    col=types.SimpleNamespace(get_config_bool=lambda key: False),
)
editor = importlib.import_module("addon.inplace_editor")
handler = editor.PasteHandler(aqt.mw)
handler.urlToLink = lambda url: "[sound:a.mp3]"


def pasted():
    call = handler.onPaste()
    assert call.startswith("pasteHTML(") and call.endswith(");"), call
    html, internal, extended, text = json.loads(f"[{call[len('pasteHTML(') : -len(');')]}]")
    return html, text


# What Chrome puts on the clipboard on Windows, with the copied space inside the markers
mime = QMimeData()
mime.setHtml("<html>\r\n<body>\r\n<!--StartFragment--><span> qu4</span><!--EndFragment-->\r\n</body>\r\n</html>")
mime.setText(" qu4")
html, text = pasted()
assert "<span> qu4</span>" in html, html
assert text == " qu4", repr(text)

mime = QMimeData()
mime.setText('a<b "c"\nd')
html, text = pasted()
assert "a&lt;b" in html, html
assert text == 'a<b "c"\nd', repr(text)

mime = QMimeData()
mime.setHtml('<img src="a.png">')
assert pasted()[1] == ""

# A file has an address, which is not text the user copied.
mime = QMimeData()
mime.setUrls([QUrl("file:///a.mp3")])
assert pasted() == ("[sound:a.mp3]", "")

# Nothing to paste, as with an empty clipboard or data only another program understands
evaluated = []
editor.paste_handler = handler
reviewer = object.__new__(editor.Reviewer)
reviewer.web = types.SimpleNamespace(eval=evaluated.append)
mime = QMimeData()
editor.handle_js_message((False, None), "inplace-paste", reviewer)
assert evaluated == [], evaluated
mime.setText("a")
editor.handle_js_message((False, None), "inplace-paste", reviewer)
assert evaluated == ['inplace_pasteHTML("a", true, true, "a");'], evaluated

print("in-place paste tests passed")
