"""
Checks which bundled library folders the add-on puts on the path for each platform and Python version, and that each
macOS pyobjc folder holds compiled modules for the Python version it is chosen for.
"""

import importlib.util
import re
import sys
import types
from pathlib import Path

root = Path(__file__).parents[1]
lib = root / "src" / "lib"

anki = types.ModuleType("anki")
anki.utils = types.SimpleNamespace(is_lin=False, is_mac=False, is_win=False)
sys.modules["anki"] = anki

spec = importlib.util.spec_from_file_location("sys_libraries", root / "src" / "sys_libraries.py")
sys_libraries = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sys_libraries)


def folders_added(platform, version):
    """
    Returns the library folders init_sys_libs adds on this platform and Python version.
    """
    anki.utils = types.SimpleNamespace(is_lin=platform == "linux", is_mac=platform == "mac", is_win=platform == "win")
    path = []
    sys_libraries.sys = types.SimpleNamespace(version_info=version, path=path)
    sys_libraries.init_sys_libs()
    return [Path(entry).name for entry in reversed(path)]


assert folders_added("linux", (3, 13, 0)) == ["shared", "linux"]
assert folders_added("win", (3, 13, 0)) == ["shared", "windows"]
assert folders_added("mac", (3, 9, 18)) == ["shared", "macos_39"]
assert folders_added("mac", (3, 13, 5)) == ["shared", "macos_313"]
# No build matches these, so none is added and the global hotkeys stay off instead of loading a build that fails.
assert folders_added("mac", (3, 12, 4)) == ["shared"]
assert folders_added("mac", (3, 14, 0)) == ["shared"]

# Every bundled macOS folder is chosen for exactly the Python version its compiled modules were built for.
bundled = {folder.name for folder in lib.glob("macos_*")}
assert bundled == set(sys_libraries.MACOS_LIBRARIES.values()), bundled
for (major, minor), folder in sys_libraries.MACOS_LIBRARIES.items():
    tags = {
        match.group(1)
        for module in (lib / folder).rglob("*.so")
        if (match := re.search(r"\.cpython-(\d+)-", module.name))
    }
    assert tags == {f"{major}{minor}"}, (folder, tags)

print("sys_libraries_test passed")
