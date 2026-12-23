"""
What the release puts into the changelog: a single changeset with headings as it is written, and the text of Changesets
otherwise.
"""

import importlib.util
import tempfile
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("prepare_release", root / "tools" / "prepare_release.py")
prepare_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_release)

NOTES = "### New\n\n- One field\n\n### Fixed\n\n#### Cards\n\n- One card"

with tempfile.TemporaryDirectory() as folder:

    def changeset(name, text):
        path = Path(folder, name)
        path.write_text(f'---\n"migaku-anki-addon": major\n---\n\n{text}\n', encoding="utf-8")
        return path

    structured, plain = changeset("structured.md", NOTES), changeset("plain.md", "One fix.\n\n### Later heading")
    assert prepare_release.notes_with_headings([structured]) == NOTES
    assert prepare_release.notes_with_headings([plain]) is None
    assert prepare_release.notes_with_headings([structured, plain]) is None

OLDER = "\n## 0.9.0\n\n### Patch Changes\n\n- An older fix\n"
generated = "## 1.0.0\n\n### Major Changes\n\n- ### New\n\n  - One field\n" + OLDER
assert prepare_release.with_entry(generated, "1.0.0", NOTES) == f"## 1.0.0\n\n{NOTES}\n{OLDER}"
first = "# migaku-anki-addon\n\n## 1.0.0\n\n- One field\n"
assert prepare_release.with_entry(first, "1.0.0", NOTES) == f"# migaku-anki-addon\n\n## 1.0.0\n\n{NOTES}\n"

print("prepare_release_test passed")
