"""
Presses hotkeys in a text box as Windows reports them, and checks that they never type over the selected text while every
character of the keyboard layout can still be typed. Needs Anki's Qt package: run it with a Python that has `aqt[qt]`
installed, for example `pip install "aqt[qt]==26.9.5"`, then `python tests/anki/hotkey_typing_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]

import anki.utils
import aqt
from aqt.qt import QApplication, QEvent, QKeyEvent, QLineEdit, QObject, Qt

NONE = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier
CTRL_ALT = CTRL | ALT

BACKSPACE, SPACE, TWO, D, S, NUMPAD_1, SEMICOLON, BACKSLASH = 0x08, 0x20, 0x32, 0x44, 0x53, 0x61, 0xBA, 0xDC
# What the keyboard listener calls each key, and what Windows says the key types without any modifier
KEYS = {
    BACKSPACE: ("8", "\b"),
    SPACE: ("32", " "),
    TWO: ("2", "2"),
    D: ("d", "D"),
    S: ("s", "S"),
    NUMPAD_1: ("97", "1"),
    SEMICOLON: (";", ";"),
    BACKSLASH: ("\\\\", "\\"),
}


class HotkeyHandler:
    """
    Stands in for the add-on's handler, whose listener needs a real keyboard.
    """

    def __init__(self, _parent):
        self.keyboard_handler = types.SimpleNamespace(
            actions={}, key_released_at=0, key_for_code=lambda code: self.keys[code][0]
        )
        self.keys = KEYS

    def is_available(self):
        return True


def start_addon(name, is_win):
    """
    Imports the add-on's hotkeys as Anki does when it starts, and returns their handler and what they put on the app.
    """
    anki.utils.is_win = is_win
    filters = []
    aqt.mw = QObject()
    aqt.mw.app = types.SimpleNamespace(installEventFilter=filters.append)
    addon = types.ModuleType(name)
    addon.__path__ = [str(root / "src")]
    config = types.ModuleType(f"{name}.config")
    hotkeys = types.ModuleType(f"{name}.global_hotkeys.hotkeys")
    hotkeys.HotkeyHandler = HotkeyHandler
    addon.config = config
    sys.modules.update({name: addon, config.__name__: config, hotkeys.__name__: hotkeys})
    package = importlib.import_module(f"{name}.global_hotkeys")
    return package.hotkey_handler, filters


app = QApplication([])
box = QLineEdit()

# macOS and Linux do not report a hotkey as typed text, so nothing is filtered there.
assert start_addon("addon_elsewhere", is_win=False)[1] == []

handler, filters = start_addon("addon_on_windows", is_win=True)
assert len(filters) == 1, filters
KeySequence = sys.modules["addon_on_windows.global_hotkeys.key_sequence"].KeySequence
sys.modules["addon_on_windows.global_hotkeys.typing_filter"].plain_character = lambda code: handler.keys[code][1]
keyboard = handler.keyboard_handler
actions = keyboard.actions
CTRL_ALT_KEYS = KeySequence.Ctrl | KeySequence.Alt


def key_event(kind, code, modifiers, text, repeats=False):
    return QKeyEvent(kind, 0, modifiers, 0, code, 0, text, repeats)


class RealKeysOnly(QObject):
    """
    Leaves out the ShortcutOverride without a key code that Qt adds to a key press sent by a program.
    """

    def eventFilter(self, receiver, event):
        if event.type() == QEvent.Type.ShortcutOverride and not event.nativeVirtualKey():
            return False
        return filters[0].eventFilter(receiver, event)


def press(code, modifiers, text, repeats=False):
    """
    Sends what Qt sends for a key on Windows when no shortcut of Anki uses it.
    """
    app.sendEvent(box, key_event(QEvent.Type.ShortcutOverride, code, modifiers, text, repeats))
    app.sendEvent(box, key_event(QEvent.Type.KeyPress, code, modifiers, text, repeats))


def release():
    """
    The listener reports the key up. Qt does not always do so.
    """
    keyboard.key_released_at += 1


def select():
    box.setText("selected")
    box.selectAll()


def typed(code, modifiers, text):
    select()
    press(code, modifiers, text)
    press(code, modifiers, text, repeats=True)
    release()
    return box.text()


actions[KeySequence("d", CTRL_ALT_KEYS)] = "search_dict"
assert typed(D, CTRL_ALT, "D") == "DD", "the text box does not type the letter by itself"

real_keys_only = RealKeysOnly()
app.installEventFilter(real_keys_only)
box.show()
app.processEvents()

assert typed(D, CTRL_ALT, "D") == "selected"
assert typed(D, CTRL_ALT, "d") == "selected"

for code, modifiers, text in (
    (D, NONE, "d"),
    (D, SHIFT, "D"),
    (D, ALT, "d"),
    (S, CTRL_ALT, "S"),
    (D, CTRL_ALT | SHIFT, "D"),
    # AltGr, and left Ctrl+Alt on a layout where the D key types this character with it
    (D, NONE, "Đ"),
    (D, CTRL_ALT, "Đ"),
):
    assert typed(code, modifiers, text) == text * 2, (code, modifiers, text)

# Windows reports a key that is still held as a new press, without a repeat, once a modifier goes up.
for modifiers in (NONE, CTRL, ALT):
    select()
    press(D, CTRL_ALT, "D")
    press(D, CTRL_ALT, "D", repeats=True)
    press(D, modifiers, "d")
    press(D, NONE, "d")
    press(D, NONE, "d", repeats=True)
    assert box.text() == "selected", (modifiers, box.text())
    release()
    press(D, NONE, "d")
    assert box.text() == "d", (modifiers, box.text())
    release()

# Another key types at once, even before the listener reports the first one up.
select()
press(D, CTRL_ALT, "D")
press(S, NONE, "s")
press(D, NONE, "d")
assert box.text() == "sd", box.text()
release()

# Anki looks up its own shortcuts before a key is pressed. They still work, except for the key of a held hotkey.
for modifiers in (CTRL_ALT, CTRL):
    shortcut = key_event(QEvent.Type.ShortcutOverride, D, modifiers, "")
    shortcut.ignore()
    assert not filters[0].eventFilter(box, shortcut) and not shortcut.isAccepted(), modifiers
    release()
press(D, CTRL_ALT, "D")
shortcut = key_event(QEvent.Type.ShortcutOverride, D, CTRL, "")
shortcut.ignore()
assert filters[0].eventFilter(box, shortcut) and shortcut.isAccepted()
other = key_event(QEvent.Type.ShortcutOverride, S, CTRL, "")
assert not filters[0].eventFilter(box, other)
release()
assert not filters[0].eventFilter(box, shortcut)

# When a shortcut of Anki uses the same keys, Qt runs it instead of reporting a key press.
select()
shortcut = key_event(QEvent.Type.ShortcutOverride, D, CTRL_ALT, "D")
shortcut.ignore()
for _parent_widget in range(2):
    assert not filters[0].eventFilter(box, shortcut) and not shortcut.isAccepted()
press(D, NONE, "d")
assert box.text() == "selected", box.text()
release()

# The listener may miss the release, or be ahead of Anki. The one Qt reports ends the hotkey as well.
select()
press(D, CTRL_ALT, "D")
app.sendEvent(box, key_event(QEvent.Type.KeyRelease, D, CTRL_ALT, "D", repeats=True))
press(D, NONE, "d")
app.sendEvent(box, key_event(QEvent.Type.KeyRelease, 0x11, NONE, ""))
press(D, NONE, "d")
assert box.text() == "selected", box.text()
app.sendEvent(box, key_event(QEvent.Type.KeyRelease, D, NONE, "d"))
press(D, NONE, "d")
assert box.text() == "d", box.text()
assert not filters[0].eventFilter(box, key_event(QEvent.Type.KeyRelease, D, NONE, "d"))
release()

# The user changes the hotkey while Anki runs, to any key.
for code, modifiers, text in (
    (SPACE, CTRL_ALT, " "),
    (BACKSLASH, CTRL_ALT, "\\"),
    (NUMPAD_1, CTRL_ALT, "1"),
    (SEMICOLON, CTRL_ALT, ";"),
    (TWO, CTRL_ALT | SHIFT, "2"),
    (D, ALT, "d"),
    (TWO, ALT | SHIFT, "@"),
    (D, CTRL_ALT | Qt.KeyboardModifier.MetaModifier, "D"),
):
    held = KeySequence.Alt
    held |= KeySequence.Ctrl if modifiers & CTRL else 0
    held |= KeySequence.Shift if modifiers & SHIFT else 0
    held |= KeySequence.Meta if modifiers & Qt.KeyboardModifier.MetaModifier else 0
    actions.clear()
    actions[KeySequence(KEYS[code][0], held)] = "search_dict"
    actions[KeySequence(None)] = "open_dict"
    assert typed(code, modifiers, text) == "selected", (code, modifiers, box.text())
assert typed(D, CTRL_ALT, "D") == "DD"

# A key that types nothing can still change the text.
actions[KeySequence(KEYS[BACKSPACE][0], CTRL_ALT_KEYS)] = "search_dict"
for text in ("", "\x7f"):
    assert filters[0].eventFilter(box, key_event(QEvent.Type.KeyPress, BACKSPACE, CTRL_ALT, text)), repr(text)
    release()

# On a Russian layout the listener calls the key "в", and Windows still gives its Latin letter.
handler.keys = {**KEYS, D: ("в", "D")}
actions.clear()
actions[KeySequence("в", CTRL_ALT_KEYS)] = "search_dict"
assert typed(D, CTRL_ALT, "D") == "selected"
assert typed(D, NONE, "в") == "вв"
handler.keys = KEYS

# A hotkey without Alt, which the user could otherwise never type again in Anki.
actions[KeySequence("d")] = "search_dict"
assert typed(D, NONE, "d") == "dd"
actions[KeySequence("d", KeySequence.Shift)] = "search_dict"
assert typed(D, SHIFT, "D") == "DD"

print("hotkey_typing_test passed")
