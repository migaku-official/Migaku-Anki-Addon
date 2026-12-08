"""
Writes every Migaku note type, exactly as the add-on installs it, to note-types/migaku-note-types.json.

Other Migaku apps that write Anki notes, such as Memory's .apkg export, copy their note types from this file at a
pinned commit of this repository. A note type that differs from the installed one by a field, the template or the CSS
makes Anki ask for a full sync, so the file is made by running the add-on's own install on an empty collection rather
than by copying the card files, which the install rewrites.

Needs Anki's Qt package: `pip install "aqt[qt]==26.9.5"`, then
`python tools/export_note_types.py` to write the file, or `python tools/export_note_types.py --check` to fail when it
is out of date.
"""

import hashlib
import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QWidget

ROOT = Path(__file__).parents[1]
OUTPUT = ROOT / "note-types" / "migaku-note-types.json"


def note_types():
    """
    Installs every language's note type into an empty collection and returns what the collection stores.
    """
    app = QApplication.instance() or QApplication([])
    # Load the note type code without the add-on's package __init__ and config module, which need Anki's main window.
    addon = types.ModuleType("addon")
    addon.__path__ = [str(ROOT / "src")]
    config = types.ModuleType("addon.config")
    config.get = lambda key, default=None: default
    config.set = lambda key, value, do_write=False: None
    sys.modules.update({"addon": addon, "addon.config": config})

    col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    aqt.mw = QWidget()
    aqt.mw.col = col
    try:
        note_type_mgr = importlib.import_module("addon.note_type_mgr")
        Languages = importlib.import_module("addon.languages").Languages
        result = []
        for lang in Languages:
            note_type_mgr.install(lang)
            installed = col.models.by_name(note_type_mgr.NOTE_TYPE_PREFIX + lang.name_en)
            (template,) = installed["tmpls"]
            media = Path(lang.file_path("card", "media"))
            result.append(
                {
                    "code": lang.code,
                    "id": installed["id"],
                    "name": installed["name"],
                    "fields": [field["name"] for field in installed["flds"]],
                    "template": {"name": template["name"], "qfmt": template["qfmt"], "afmt": template["afmt"]},
                    "css": installed["css"],
                    "media": [
                        {
                            "fileName": file.name,
                            "path": file.relative_to(ROOT).as_posix(),
                            "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
                        }
                        for file in sorted(media.iterdir())
                    ]
                    if media.exists()
                    else [],
                }
            )
        return result
    finally:
        col.close()
        del app


def render(types_):
    return json.dumps({"noteTypes": types_}, ensure_ascii=False, indent=2) + "\n"


def main():
    current = render(note_types())
    if "--check" in sys.argv:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != current:
            sys.exit(f"{OUTPUT.relative_to(ROOT)} is out of date: run python tools/export_note_types.py")
        print(f"{OUTPUT.relative_to(ROOT)} is up to date")
        return
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(current, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
