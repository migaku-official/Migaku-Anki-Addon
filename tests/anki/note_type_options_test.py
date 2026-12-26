"""
Opens Migaku Options the way Anki's note type window does, against a real collection, and reads what is saved.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_type_options_test.py`.
"""

import copy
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
from aqt.qt import QApplication, QEvent, QKeyEvent, Qt, QWidget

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
note_type_dialogs = importlib.import_module("addon.note_type_dialogs")
Languages = importlib.import_module("addon.languages").Languages


def note_type(name):
    return col.models.by_name(name)


def press_esc(dialog):
    app.sendEvent(dialog, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))


def choose(name, choices, language="unchanged", leave=QWidget.close):
    """
    Opens Migaku Options for the note type, chooses `choices` and closes it, which saves.
    Each choice is the side, the field, the option's label and the label to choose.
    """
    dialog = note_type_dialogs.ManageNoteDialog(aqt.mw, copy.deepcopy(note_type(name)))
    if language != "unchanged":
        dialog.lang_box.setCurrentIndex(dialog.lang_box.findData(language))
    for side, field, option, value in choices:
        table = {"front": dialog.qlist, "back": dialog.alist}[side]
        row = next(i for i in range(table.rowCount()) if table.item(i, 0).text() == field)
        column = next(i for i in range(1, table.columnCount()) if table.horizontalHeaderItem(i).text() == option)
        table.cellWidget(row, column).setCurrentText(value)
    dialog.show()
    leave(dialog)
    assert not dialog.isVisible()


def front(name):
    return note_type(name)["tmpls"][0]["qfmt"]


def set_front(name, before, after):
    changed = note_type(name)
    [template] = changed["tmpls"][:1]
    assert template["qfmt"].count(before) == 1, before
    template["qfmt"] = template["qfmt"].replace(before, after)
    col.models.update_dict(changed)


def make_copy(name, original="Migaku Japanese"):
    copied = col.models.copy(note_type(original))
    copied["name"] = name
    col.models.update_dict(copied)


# Opening the options and closing them again leaves every shipped note type as it was.
for lang in Languages:
    note_type_mgr.install(lang)
    name = f"Migaku {lang.name_en}"
    shipped = copy.deepcopy(note_type(name)["tmpls"])
    choose(name, [])
    assert note_type(name)["tmpls"] == shipped, name

WORD = "{{editable:Target Word}}"


def options(popup, furigana, coloring, shapes):
    return (
        f'data-popup="{popup}" data-furigana="{furigana}" data-pitch-coloring="{coloring}" data-pitch-shapes="{shapes}"'
    )


def word(chosen):
    """
    The word on the front as the add-on ships it, with these options.
    """
    return f'<div class="field migaku-card-unknown" {options(*chosen)}>{WORD}</div>'


shipped_front = front("Migaku Japanese")
SHIPPED = word(["yes", "no", "no", "no"])
assert shipped_front.count(SHIPPED) == 1, shipped_front

# A choice changes only its own option and keeps the class that styles the word. The update at the next start keeps it.
choose("Migaku Japanese", [("front", "Target Word", "Furigana", "On Hover")])
assert front("Migaku Japanese") == shipped_front.replace(SHIPPED, word(["yes", "hover", "no", "no"]))
note_type_mgr.update_all_installed()
assert front("Migaku Japanese") == shipped_front.replace(SHIPPED, word(["yes", "hover", "no", "no"]))

# So does turning everything off.
choose("Migaku Japanese", [("front", "Target Word", name, "Disabled") for name in ("Popup", "Furigana")])
note_type_mgr.update_all_installed()
OFF = word(["no", "no", "no", "no"])
assert front("Migaku Japanese") == shipped_front.replace(SHIPPED, OFF), front("Migaku Japanese")

# Add-ons 0.6.0 to 0.7.2 put an element with the choice into the word's own, and off for all they didn't read, such as
# the popup. The update at the start leaves one element, with the choice and the popup, in the add-on's note type and in
# a copy.
WRAPPED_TWICE = SHIPPED.replace(WORD, f'<div class="field" {options("no", "yes", "yes", "no")}>{WORD}</div>')
CHOICE = ["yes", "yes", "yes", "no"]
make_copy("Copy")
set_front("Migaku Japanese", OFF, WRAPPED_TWICE)
set_front("Copy", OFF, WRAPPED_TWICE.replace("<div", '<div data-mine="1"', 1))
note_type_mgr.update_all_installed()
REPAIRED = shipped_front.replace(SHIPPED, word(CHOICE))
assert front("Migaku Japanese") == REPAIRED, front("Migaku Japanese")
assert front("Copy") == REPAIRED.replace(word(CHOICE), word(CHOICE).replace("<div", '<div data-mine="1"')), front("Copy")

# An element that also holds something else is left as it is, and no field moves out of its element.
MORE = [
    f'<div class="card">{WRAPPED_TWICE[: -len("</div>")]}{{{{Notes}}}}</div></div>',
    f'<div class="card"><div class="field big">{WORD}</div><div class="field big">{{{{Notes}}}}</div></div>',
    f'<div class="field big">{WORD}<br>{{{{Notes}}}}</div>',
]
for index, html in enumerate(MORE):
    make_copy(f"More {index}")
    set_front(f"More {index}", word(CHOICE), html)
    note_type_mgr.update_all_installed()
    choose(f"More {index}", [])
    assert html in front(f"More {index}"), front(f"More {index}")
assert [name for name, _ in note_type_mgr.tmpl_get_fields_settings(MORE[2], field_names=True)] == [
    "editable:Target Word",
    "Notes",
]

# In a copy the user changed, everything else in the field's element stays. A field gets an element with its first
# choice.
OWN = f'<div id="word" data-mine="1" class="big field" data-popup="yes" style="color: red">\n  {WORD}\n</div>'
make_copy("Own")
set_front("Own", word(CHOICE), OWN + "\n{{Notes}}")
own_front = front("Own")
choose("Own", [])
assert front("Own") == own_front, front("Own")
choose("Own", [("front", "Target Word", "Popup", "Disabled"), ("front", "Notes", "Popup", "Enabled")])
OWN_OFF = OWN.replace('data-popup="yes"', 'data-popup="no"').replace(
    '">\n', '" data-furigana="no" data-pitch-coloring="no" data-pitch-shapes="no">\n'
)
NOTES = f'<div class="field" {options("yes", "no", "no", "no")}>{{{{Notes}}}}</div>'
assert front("Own") == own_front.replace(OWN + "\n{{Notes}}", f"{OWN_OFF}\n{NOTES}"), front("Own")

# Without a language only the add-on's scripts go, so the choices are back with the language.
choose("Own", [], language=None)
assert f"{OWN_OFF}\n{NOTES}" in front("Own") and "MIGAKU" not in front("Own"), front("Own")

# Italian cards color genders, which the list doesn't show. A choice there keeps it.
choose("Migaku Italian", [("back", "Sentence", "Popup", "Disabled")], leave=press_esc)
back = note_type("Migaku Italian")["tmpls"][0]["afmt"]
assert '<div class="field" data-popup="no" data-gender-coloring="yes">{{editable:Sentence}}</div>' in back, back

# A Chinese field without a reading type shows Pinyin, while the list starts with Bopomofo. So only a choice writes it.
CHINESE = "Migaku Chinese Traditional"
chinese_front = front(CHINESE)
[chinese_word] = re.findall(r"<div[^>]*>(?={{editable:Target Word}})", chinese_front)
make_copy("Chinese", CHINESE)
without_type = chinese_word.replace(' data-reading-type="bopomofo"', "")
assert without_type != chinese_word, chinese_word
set_front("Chinese", chinese_word, without_type)
choose("Chinese", [])
assert front("Chinese") == chinese_front.replace(chinese_word, without_type), front("Chinese")
choose("Chinese", [("front", "Target Word", "Reading", "Enabled")])
assert 'data-reading="yes"' in front("Chinese") and 'data-reading-type="bopomofo"' in front("Chinese"), front("Chinese")

print("✓ Migaku Options change only the options of a field and repair fields that were wrapped twice")
os._exit(0)
