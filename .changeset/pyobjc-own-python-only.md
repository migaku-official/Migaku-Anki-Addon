---
"migaku-anki-addon": patch
---

On a Mac running Anki on a Python version the add-on has no bundled build for, such as Anki installed with pip on Python 3.12, the add-on no longer tries to load a build made for another Python. It loads without its global hotkeys, as it does on any computer where they cannot start.
