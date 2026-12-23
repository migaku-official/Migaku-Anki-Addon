"""
Holds, repeats and releases the keys of a global hotkey, and checks that its action runs once, after the last key is up.
The action copies the selected text with a key press of its own, and a letter still held would replace that text.
"""

import enum
import importlib
import sys
import types
from pathlib import Path

root = Path(__file__).parents[1]


class Key(enum.Enum):
    shift, alt, ctrl, cmd = "shift", "alt", "ctrl", "cmd"


class Listener:
    def __init__(self, on_press, on_release):
        pass

    def start(self):
        pass

    def canonical(self, key):
        return key


class Signal:
    def __init__(self, *_types):
        self.sent, self.slots = [], []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *values):
        self.sent.append(values[:1])
        for slot in self.slots:
            slot(*values)


class Timer:
    waiting, now = [], 0

    @classmethod
    def singleShot(cls, milliseconds, function):
        assert milliseconds == 30
        cls.waiting.append(function)

    @classmethod
    def run(cls):
        cls.now += 1
        functions, cls.waiting = cls.waiting, []
        for function in functions:
            function()


def module(name, **contents):
    sys.modules[name] = types.ModuleType(name)
    vars(sys.modules[name]).update(contents)


module("aqt")
module("aqt.qt", QObject=type("QObject", (), {"__init__": lambda self, parent=None: None}), pyqtSignal=Signal, QTimer=Timer)
module("anki")
module("anki.utils", is_win=False, is_mac=False)
module("magicy")
module("magicy.keyboard", Key=Key, Listener=Listener)
module("hotkeys")
sys.modules["hotkeys"].__path__ = [str(root / "src" / "global_hotkeys")]

keyboard = importlib.import_module("hotkeys.keyboard")
keyboard.monotonic = lambda: Timer.now
KeyboardHandler = keyboard.KeyboardHandler
KeySequence = importlib.import_module("hotkeys.key_sequence").KeySequence

CTRL, ALT, SHIFT = Key.ctrl, Key.alt, Key.shift


def run(*keys, blocked=False):
    """
    What ran, and how much had run after each key: "+" before a key presses it, "-" releases it.
    A release and a press joined by a space arrive together, as X reports a repeat.
    """
    KeyboardHandler.keys_released, KeyboardHandler.action_fired = Signal(), Signal()
    handler = KeyboardHandler()
    handler.block_actions = blocked
    handler.add_action("search_dict", KeySequence("d", KeySequence.Ctrl | KeySequence.Alt))
    handler.add_action("add_definition", KeySequence("g", KeySequence.Ctrl | KeySequence.Alt))
    handler.add_action("close_dict", KeySequence("d", KeySequence.Alt))
    handler.add_action("open_dict", KeySequence("@", KeySequence.Shift))
    handler.add_action("set_sentence", KeySequence("f5"))
    names = {"ctrl": CTRL, "alt": ALT, "shift": SHIFT, "f5": "Key.f5"}
    ran = []
    for together in keys:
        for key in together.split():
            # A character arrives with quotes around it.
            value = names.get(key[1:], repr(key[1:]))
            (handler.on_press if key[0] == "+" else handler.on_release)(value)
        Timer.run()
        ran.append(len(handler.action_fired.sent))
    return [action for (action,) in handler.action_fired.sent], ran


held = ("+ctrl", "+alt", "+d")
for name, keys, expected, last_only in [
    ("letter released first", (*held, "-d", "-alt", "-ctrl"), ["search_dict"], True),
    ("letter released last", (*held, "-ctrl", "-alt", "-d"), ["search_dict"], True),
    ("letter released between", (*held, "-ctrl", "-d", "-alt"), ["search_dict"], True),
    ("letter repeats as presses", (*held, "+d", "+d", "-d", "-alt", "-ctrl"), ["search_dict"], True),
    ("letter repeats while the modifiers go up", (*held, "+d", "-ctrl", "+d", "-alt", "+d", "-d"), ["search_dict"], True),
    ("letter repeats on X", (*held, "-d +d", "-d +d", "-d", "-alt", "-ctrl"), ["search_dict"], True),
    ("letter repeats on X while the modifiers go up",
     (*held, "-d +d", "-ctrl", "-d +d", "-alt", "-d +d", "-d +d", "-d"), ["search_dict"], True),
    ("no modifiers, repeats on X", ("+f5", "-f5 +f5", "-f5 +f5", "-f5"), ["set_sentence"], True),
    # The released key types another character once Shift is up.
    ("released as another character", ("+shift", "+@", "-shift", "-2"), ["open_dict"], True),
    ("no modifiers", ("+f5", "-f5"), ["set_sentence"], True),
    ("still held", held, [], False),
    ("another key follows", (*held, "-d", "+x", "-x", "-alt", "-ctrl"), [], False),
    ("another letter was still down", ("+x", *held, "-x", "-d", "-alt", "-ctrl"), ["search_dict"], True),
    ("another key while the letter is down", (*held, "+x", "-x", "-d", "-alt", "-ctrl"), [], False),
    ("another shortcut with a modifier still held", (*held, "-d", "-ctrl", "+tab", "-tab", "-alt"), [], False),
    ("a repeat that is another hotkey", (*held, "+d", "-ctrl", "+d", "-alt", "-d"), ["search_dict"], True),
    ("a repeat on X that is another hotkey",
     (*held, "-d +d", "-ctrl", "-d +d", "-alt", "-d"), ["search_dict"], True),
    ("another hotkey follows", (*held, "-d", "-ctrl", "-alt", "+f5", "-f5"), ["search_dict", "set_sentence"], False),
    ("another hotkey with the modifiers still held", (*held, "-d", "+g", "-g", "-alt", "-ctrl"), ["add_definition"], True),
    ("not a hotkey", ("+ctrl", "+d", "-d", "-ctrl"), [], False),
    ("only modifiers after a run", (*held, "-d", "-alt", "-ctrl", "+ctrl", "-ctrl"), ["search_dict"], False),
    ("twice", (*held, "-d", "-alt", "-ctrl") * 2, ["search_dict"] * 2, False),
]:
    actions, ran = run(*keys)
    assert actions == expected, (name, actions)
    assert not last_only or ran == [0] * (len(keys) - 1) + [1], (name, ran)

# The time after a release starts again when the key repeats.
KeyboardHandler.keys_released, KeyboardHandler.action_fired = Signal(), Signal()
handler = KeyboardHandler()
handler.add_action("set_sentence", KeySequence("f5"))
handler.on_press("Key.f5")
handler.on_release("Key.f5")
(first_release,), Timer.waiting = Timer.waiting, []
handler.on_press("Key.f5")
handler.on_release("Key.f5")
first_release()
assert handler.action_fired.sent == [], "ran after the release of a repeat"
Timer.run()
assert handler.action_fired.sent == [("set_sentence",)]

# While the settings page waits for a new hotkey, no action runs.
assert run(*held, "-d", "-alt", "-ctrl", blocked=True)[0] == []

# A new hotkey for an action replaces the old one.
KeyboardHandler.keys_released, KeyboardHandler.action_fired = Signal(), Signal()
handler = KeyboardHandler()
handler.add_action("open_dict", KeySequence("a"))
handler.add_action("open_dict", KeySequence("b"), remove_existing=True)
for key, runs in (("'a'", 0), ("'b'", 1)):
    handler.on_press(key)
    handler.on_release(key)
    Timer.run()
    assert len(handler.action_fired.sent) == runs, key
print("hotkey_release_test passed")
