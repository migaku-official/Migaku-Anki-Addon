"""
Presses keys on a made-up Linux keyboard and checks that the hotkey settings name a hotkey after its key, not after the
character the key types with Shift or AltGr held, and that a hotkey still runs for what it was saved with. Needs no X
server.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/hotkey_names_test.py`.
"""

import importlib
import os
import sys
import threading
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path[:0] = [str(root / "src" / "lib" / folder) for folder in ("shared", "linux")]
os.environ["PYNPUT_BACKEND"] = "xorg"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from aqt.qt import QApplication

import Xlib.display
import Xlib.X
import Xlib.XK

SHIFT, CTRL, ALT, ALT_GR = Xlib.X.ShiftMask, Xlib.X.ControlMask, Xlib.X.Mod1Mask, Xlib.X.Mod5Mask

# What each key types alone, with Shift, with AltGr, and with both
KEYBOARDS = {
    "US": {
        11: "2 at 2 at",
        20: "minus underscore minus underscore",
        40: "d D d D",
        47: "semicolon colon semicolon colon",
    },
    "German": {
        11: "2 quotedbl twosuperior oneeighth",
        20: "ssharp question backslash questiondown",
        21: "dead_acute dead_grave dead_cedilla dead_ogonek",
        40: "d D eth ETH",
    },
    "French": {11: "eacute 2 asciitilde eacute", 17: "underscore 8 backslash trademark"},
}
KEYPAD_2, F5, PAGE_DOWN, SHIFT_KEY, CTRL_KEY, ALT_KEY = 88, 71, 117, 50, 37, 64
SAME_ON_ALL = {
    KEYPAD_2: "KP_Down KP_2 KP_Down KP_2",
    F5: "F5 F5 F5 F5",
    PAGE_DOWN: "Next Next Next Next",
    SHIFT_KEY: "Shift_R Shift_R Shift_R Shift_R",
    CTRL_KEY: "Control_L Control_L Control_L Control_L",
    ALT_KEY: "Alt_L Meta_L Alt_L Meta_L",
}


class Display:
    keyboard = {}

    def keycode_to_keysym(self, keycode, index):
        return Xlib.XK.string_to_keysym(self.keyboard[keycode].split()[index])

    def close(self):
        pass


Xlib.display.Display = Display

xorg = importlib.import_module("magicy.keyboard._xorg")
xorg.shift_to_index = lambda display, state: (1 if state & SHIFT else 0) + (2 if state & ALT_GR else 0)
xorg.numlock_mask = lambda display: 0
xorg.Listener.start = lambda self: None

settings = {}
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: settings.get(key, default)
config.set = lambda key, value, do_write=False: settings.update({key: value})
sys.modules.update({"addon": addon, "addon.config": config})
app = QApplication([])
# The package starts the add-on's own handler when it is imported. This display cannot send keys, so it goes without.
global_hotkeys = importlib.import_module("addon.global_hotkeys")
KeySequence = global_hotkeys.KeySequence
key_sequence = importlib.import_module("addon.global_hotkeys.key_sequence")
key_sequence.is_mac = key_sequence.is_win = False
KeyboardHandler = importlib.import_module("addon.global_hotkeys.keyboard").KeyboardHandler

MODIFIER_KEYS = ((SHIFT, SHIFT_KEY), (CTRL, CTRL_KEY), (ALT, ALT_KEY))


def press(handler, keyboard, keycode, state):
    """
    Presses the key with the modifiers in state held, then lets go of all of them.
    """
    display = Display()
    display.keyboard = {**KEYBOARDS[keyboard], **SAME_ON_ALL}
    held = [(mask, key) for mask, key in MODIFIER_KEYS if state & mask]
    # A modifier key arrives with the modifiers held before it.
    keys = [(key, sum(mask for mask, _ in held[:i])) for i, (_, key) in enumerate(held)] + [(keycode, state)]
    for on_key, codes in ((handler.on_press, keys), (handler.on_release, reversed(keys))):
        for code, code_state in codes:
            event = types.SimpleNamespace(type=Xlib.X.KeyPress, detail=code, state=code_state)
            on_key(handler.listener._event_to_key(display, event))


def wait_for(actions):
    """
    A hotkey runs a moment after its last key is up.
    """
    end = time.monotonic() + 5
    while not actions and time.monotonic() < end:
        app.processEvents()


def settings_page():
    handler = types.SimpleNamespace(
        hotkeys=[("open_dict", KeySequence(), "Open dictionary")], keyboard_handler=KeyboardHandler()
    )
    page = global_hotkeys.HotkeyConfigWidget(handler)
    return page, page.buttons[0], handler.keyboard_handler


for keyboard, keycode, state, name in [
    ("US", 11, 0, "2"),
    ("US", 11, SHIFT, "Shift+2"),
    ("US", 11, CTRL | SHIFT, "Ctrl+Shift+2"),
    ("US", 20, SHIFT, "Shift+-"),
    ("US", 40, SHIFT, "Shift+D"),
    ("US", 40, CTRL | ALT, "Ctrl+Alt+D"),
    ("US", 40, SHIFT | ALT, "Alt+Shift+D"),
    ("US", 47, SHIFT, "Shift+;"),
    ("German", 11, SHIFT, "Shift+2"),
    ("German", 11, ALT_GR, "2"),
    ("German", 11, SHIFT | ALT_GR, "Shift+2"),
    ("German", 20, SHIFT, "Shift+ß"),
    ("German", 21, SHIFT, "Shift+´"),
    ("German", 40, ALT_GR, "D"),
    # The key itself types é there, and 2 only with Shift.
    ("French", 11, SHIFT, "Shift+É"),
    ("French", 17, SHIFT, "Shift+_"),
    ("US", KEYPAD_2, SHIFT, "Shift+Down"),
    ("US", PAGE_DOWN, SHIFT, "Shift+Page Down"),
    ("US", F5, SHIFT, "Shift+F5"),
]:
    settings.clear()
    page, button, handler = settings_page()
    button.click()
    press(handler, keyboard, keycode, state)
    assert button.text() == name, (keyboard, keycode, state, button.text())
    # The settings show the same name when they are opened again, and the new hotkey runs.
    reopened, reopened_button, _ = settings_page()
    assert reopened_button.text() == name, (keyboard, keycode, state, settings)
    actions = []
    handler.action_fired.connect(actions.append)
    press(handler, keyboard, keycode, state)
    wait_for(actions)
    assert actions == ["open_dict"], (keyboard, keycode, state, actions)

# A hotkey saved without a name shows what it was saved with.
settings.clear()
settings["hotkey_open_dict"] = ["@", KeySequence.Shift]
page, button, handler = settings_page()
assert button.text() == "Shift+@", button.text()

# Clicking twice turns the hotkey off, and forgets its name.
settings["hotkey_open_dict_name"] = "2"
button.click()
button.click()
assert button.text() == "Disabled", button.text()
assert settings == {"hotkey_open_dict": [None, 0], "hotkey_open_dict_name": None}, settings

# Closing the settings ends a recording. The next key is not saved, and hotkeys run again.
settings.clear()
page, button, handler = settings_page()
handler.add_action("open_dict", KeySequence("d", KeySequence.Ctrl))
page.show()
button.click()
page.hide()
actions = []
handler.action_fired.connect(actions.append)
press(handler, "US", 40, CTRL)
wait_for(actions)
assert (settings, actions, button.text()) == ({}, ["open_dict"], "Disabled"), (settings, actions, button.text())

# A hotkey runs for what its key types with the modifiers held, whatever its name is.
handler = KeyboardHandler()
actions = []
handler.action_fired.connect(actions.append)
handler.add_action("open_dict", KeySequence("@", KeySequence.Shift))
handler.add_action("search_dict", KeySequence("2", KeySequence.Shift))
handler.add_action("set_sentence", KeySequence("65474", KeySequence.Shift))
for keycode, state, expected in [(11, SHIFT, "open_dict"), (F5, SHIFT, "set_sentence")]:
    actions.clear()
    press(handler, "US", keycode, state)
    wait_for(actions)
    assert actions == [expected], (keycode, state, actions)

# The listener presses keys on its own thread. A key's name is still looked up on the main thread, as macOS stops the
# app when the keyboard layout is read on another one.
settings.clear()
page, button, handler = settings_page()
name_threads = []
base_char = handler.listener.base_char
handler.listener.base_char = lambda key: (name_threads.append(threading.current_thread()), base_char(key))[1]
button.click()
listener_thread = threading.Thread(target=press, args=(handler, "US", 11, SHIFT))
listener_thread.start()
listener_thread.join()
assert name_threads == [], name_threads
app.processEvents()
assert name_threads == [threading.main_thread()], name_threads
assert button.text() == "Shift+2", button.text()
# What a key reports with Shift held where that switches the keyboard layout
ALT_SHIFT = {ALT_KEY: "Alt_L ISO_Next_Group Alt_L ISO_Next_Group"}
CTRL_SHIFT = {CTRL_KEY: "Control_L ISO_Next_Group Control_L ISO_Next_Group"}
SPACE_KEY = 65
WIN_SPACE = {SPACE_KEY: "space ISO_Prev_Group space ISO_Prev_Group"}
Xlib.XK.load_keysym_group("xkb")
KEY_CODES = {"shift": SHIFT_KEY, "ctrl": CTRL_KEY, "alt": ALT_KEY, "d": 40, "f5": F5, "space": SPACE_KEY}
F5_KEYS = "+f5 -f5"

# No modifier stays held after it goes up, so a hotkey runs whatever was pressed before it.
for switch, sequence, modifiers, keys in [
    ({}, "d", KeySequence.Alt | KeySequence.Shift, "+alt +shift +d -d -alt -shift"),
    ({}, "d", KeySequence.Alt | KeySequence.Shift, "+shift +alt +d -d -shift -alt"),
    (ALT_SHIFT, "d", KeySequence.Alt | KeySequence.Shift, "+alt +shift +d -d -alt -shift"),
    (ALT_SHIFT, "d", KeySequence.Alt | KeySequence.Shift, "+shift +alt +d -d -shift -alt"),
    (ALT_SHIFT, "65474", 0, "+alt +shift -alt -shift " + F5_KEYS),
    (CTRL_SHIFT, "d", KeySequence.Ctrl | KeySequence.Shift, "+ctrl +shift +d -d -ctrl -shift"),
    (CTRL_SHIFT, "d", KeySequence.Ctrl | KeySequence.Shift, "+shift +ctrl +d -d -shift -ctrl"),
    (CTRL_SHIFT, "65474", 0, "+ctrl +shift -ctrl -shift " + F5_KEYS),
    (WIN_SPACE, "65474", 0, "+shift +space -shift -space " + F5_KEYS),
]:
    handler, actions = KeyboardHandler(), []
    handler.add_action("open_dict", KeySequence(sequence, modifiers))
    handler.action_fired.connect(actions.append)
    display = Display()
    display.keyboard = {**KEYBOARDS["US"], **SAME_ON_ALL, **switch}
    held = 0
    for key in keys.split():
        code = KEY_CODES[key[1:]]
        event = types.SimpleNamespace(type=Xlib.X.KeyPress, detail=code, state=held)
        (handler.on_press if key[0] == "+" else handler.on_release)(handler.listener._event_to_key(display, event))
        held ^= next((mask for mask, modifier in MODIFIER_KEYS if modifier == code), 0)
    wait_for(actions)
    assert actions == ["open_dict"], (switch, keys, actions)

print("hotkey_names_test passed")
