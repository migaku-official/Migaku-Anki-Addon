"""
Checks on a Mac, with its own keyboard layout, that a hotkey is named after its key, not after the character the key
types with Shift or Option held. Watches no keys and presses none.
"""

import importlib.util
import sys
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

from magicy._util.darwin import keycode_context, keycode_to_string  # noqa: E402
from magicy.keyboard import KeyCode, Listener  # noqa: E402

SHIFT, OPTION = 0x02, 0x08
listener = Listener(on_press=lambda key: None)
checked = 0
with keycode_context() as layout:
    for vk in range(50):
        alone = keycode_to_string(layout, vk)
        if not alone.strip() or not alone.isprintable():
            continue
        for modifiers in (0, SHIFT, OPTION, SHIFT | OPTION):
            typed = keycode_to_string(layout, vk, modifiers)
            name = listener.base_char(KeyCode(vk=vk, char=typed))
            assert name == alone, (vk, modifiers, typed, name)
            checked += typed.lower() != alone.lower()

assert checked > 50, checked
# Option and some keys, such as E on a US keyboard, start an accent and type nothing yet.
assert listener.base_char(KeyCode(vk=14)) == listener.base_char(KeyCode(vk=14, char="´")) is not None
# Keys that type nothing visible, and keys without a place on the layout
assert listener.base_char(KeyCode(vk=102)) is None
assert listener.base_char(KeyCode(vk=200, char="A")) is None
print(f"macos_keyboard_names_check passed, {checked} characters named after their key")
