"""
Checks that the global hotkeys' keyboard listener never calls macOS's input source API on its own thread. macOS stops
the app when that API runs off the main thread. Run it on a Mac with the Python version the newest Anki ships.
"""

import importlib.util
import sys
import threading
import types
from pathlib import Path

root = Path(__file__).parents[1]

anki = types.ModuleType("anki")
anki.utils = types.SimpleNamespace(is_lin=False, is_mac=True, is_win=False)
sys.modules["anki"] = anki

spec = importlib.util.spec_from_file_location("sys_libraries", root / "src" / "sys_libraries.py")
sys_libraries = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys_libraries)
sys_libraries.init_sys_libs()

from magicy._util.darwin import CarbonExtra  # noqa: E402
from magicy.keyboard import _darwin  # noqa: E402

INPUT_SOURCE_CALLS = (
    "TISCopyCurrentKeyboardInputSource",
    "TISCopyCurrentASCIICapableKeyboardLayoutInputSource",
    "TISGetInputSourceProperty",
    "LMGetKbdType",
    "UCKeyTranslate",
)
off_main_calls = []


def recording(name, call):
    def record(*args):
        if threading.current_thread() is not threading.main_thread():
            off_main_calls.append((name, threading.current_thread().name))
            # Stop the listener's thread here instead of calling macOS, which could stop this check the way it stopped
            # Anki
            raise RuntimeError(f"{name} called on the {threading.current_thread().name} thread")
        return call(*args)

    return record


for name in INPUT_SOURCE_CALLS:
    setattr(CarbonExtra, name, recording(name, getattr(CarbonExtra, name)))

# No event tap, so the listener's thread starts and ends without watching the keyboard
_darwin.Listener._create_event_tap = lambda self: None

listener = _darwin.Listener(on_press=lambda key: None)
# The listener's own work on a plain thread, so a call stopped above ends the thread instead of leaving the listener's
# join waiting for a result it never sends
thread = threading.Thread(target=listener._run, name="keyboard listener", daemon=True)
thread.start()
thread.join(timeout=10)

assert not thread.is_alive(), "the listener's thread did not end"
assert off_main_calls == [], off_main_calls

print("The keyboard listener calls no input source API on its own thread")
