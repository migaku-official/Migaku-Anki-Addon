"""
Shows cards with Anki's own review script on a web page, and checks that every field on them opens for editing on a
double-click and sends its edit once.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/edit_on_card_test.py`.
"""

import importlib
import json
import os
import sys
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The page only shows this test's own cards, and the sandbox is not available to every user a test runs as.
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

import _aqt
import aqt
from aqt.qt import QApplication, QWebEnginePage

root = Path(__file__).parents[2]
# Web pages need the program's name
app = QApplication(sys.argv[:1])

# Load the code without the add-on's package __init__ and the modules that need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
util = types.ModuleType("addon.util")
util.addon_path = lambda *parts: str(root.joinpath("src", *parts))
util.addon_web_uri = lambda *parts: ""
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
note_type_mgr = types.ModuleType("addon.note_type_mgr")
note_type_mgr.nt_get_lang = lambda note_type: None
for module in (addon, util, config, note_type_mgr):
    sys.modules[module.__name__] = module
inplace_editor = importlib.import_module("addon.inplace_editor")

PICTURE = '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==">'
page = QWebEnginePage()


def wait_for(ready, what):
    deadline = time.monotonic() + 30
    while not ready():
        assert time.monotonic() < deadline, f"waited too long for {what}"
        app.processEvents()
        time.sleep(0.005)


def run(script):
    answers = []
    page.runJavaScript(script, answers.append)
    wait_for(lambda: answers, "the page")
    return answers[0]


loaded = []
page.loadFinished.connect(loaded.append)
page.setHtml('<body><div id="_flag"></div><div id="_mark"></div><div id="qa"></div></body>')
wait_for(lambda: loaded, "the page to load")
# What Anki's page has besides its review script
run(
    "var sent = [], pycmd = (message) => sent.push(message), bridgeCommand = () => {};"
    "var MathJax = { startup: { promise: Promise.resolve() }, typesetClear() {}, typesetPromise: () => Promise.resolve() }; true"
)
run((Path(list(_aqt.__path__)[0]) / "data" / "web" / "js" / "reviewer.js").read_text(encoding="utf-8") + "\n;true")
assert run("typeof _showQuestion + typeof _showAnswer") == "functionfunction"

reviewer = types.SimpleNamespace(web=types.SimpleNamespace(eval=page.runJavaScript))
aqt.mw = types.SimpleNamespace(reviewer=reviewer)
inplace_editor.init_reviewer_web(reviewer)


def field(name, content):
    context = types.SimpleNamespace(note=lambda: types.SimpleNamespace(id=7))
    return inplace_editor.apply_edit_filter(content, name, "editable", context)


# As Anki's reviewer does: it hands the card to the page, then tells the add-ons.
def show_question(html):
    reviewer.web.eval(f"_showQuestion({json.dumps(html)}, '', 'card');")
    aqt.gui_hooks.reviewer_did_show_question(None)


def show_answer(html):
    reviewer.web.eval(f"_showAnswer({json.dumps(html)}, 'card');")
    aqt.gui_hooks.reviewer_did_show_answer(None)


def check(label, names):
    """
    Waits until Anki has finished showing the last card, then edits each of its fields.
    """
    run("var finished = false; _queueAction(() => { finished = true }); true")
    wait_for(lambda: run("finished"), label)
    edited = run(
        "sent.length = 0; JSON.stringify([...document.querySelectorAll('.editable-field[data-field-name]')].map((field) => {"
        "  field.dispatchEvent(new MouseEvent('dblclick'));"
        "  const opened = field.classList.contains('editable-field-active');"
        "  field.dispatchEvent(new FocusEvent('blur'));"
        "  return [field.dataset.fieldName, opened];"
        "}))"
    )
    assert json.loads(edited) == [[name, True] for name in names], (label, edited)
    messages = [message.split("|")[:3] for message in json.loads(run("JSON.stringify(sent)"))]
    assert messages == [["inplace-edit-submit", "7", name] for name in names], (label, messages)


sentence, definition = field("Sentence", "run"), field("Definitions", "to move fast")
show_question(sentence)
check("the first card", ["Sentence"])
show_answer(sentence + definition)
check("its answer", ["Sentence", "Definitions"])
show_answer(sentence + definition)
check("the same answer again", ["Sentence", "Definitions"])
show_question(field("Images", PICTURE))
check("a card with a picture", ["Images"])
show_question(field("Images", PICTURE))
show_answer(sentence + field("Images", PICTURE))
check("an answer right after its question", ["Sentence", "Images"])

# A template can have an element of its own with the same class. It must not stop the cards after it.
show_question('<div class="editable-field">mine</div>')
show_question(sentence)
check("the card after a template's own element", ["Sentence"])

# A template's script can replace jQuery's $ for every card after it.
show_question(sentence + "<script>var $ = (id) => document.getElementById(id)</script>")
check("a card whose script replaces $", ["Sentence"])
show_question(definition)
check("the card after it", ["Definitions"])

print("edit_on_card_test passed")
