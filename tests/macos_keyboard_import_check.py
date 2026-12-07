"""
Imports the keyboard library behind the global hotkeys the way the add-on does on macOS, with the bundled pyobjc
build the add-on picks for this Python. Run it on a Mac with the Python version the newest Anki ships.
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

import magicy.keyboard  # noqa: E402

print(f"The global hotkeys' keyboard library imports on Python {sys.version.split()[0]}")
