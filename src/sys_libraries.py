# insert librairies into sys.path
import anki
import os
import sys

# The bundled pyobjc builds for macOS. Their compiled modules load only in the Python version they were built for.
MACOS_LIBRARIES = {
    (3, 9): "macos_39",
    (3, 10): "macos_310",
    (3, 11): "macos_311",
    (3, 13): "macos_313",
}


def add_sys_path(*path_parts):
    sys.path.insert(
        0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib", *path_parts)
    )


def init_sys_libs():
    add_sys_path("shared")
    if anki.utils.is_lin:
        add_sys_path("linux")
    elif anki.utils.is_mac:
        # A Python with no matching build gets none: the global hotkeys then fail to import and stay off.
        folder = MACOS_LIBRARIES.get(sys.version_info[:2])
        if folder:
            add_sys_path(folder)
    elif anki.utils.is_win:
        add_sys_path("windows")
