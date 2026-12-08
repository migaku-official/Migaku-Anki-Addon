"""
Fails when note-types/migaku-note-types.json no longer matches the note types the add-on installs.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/note_type_export_test.py`.
"""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).parents[2]
result = subprocess.run(
    [sys.executable, str(root / "tools" / "export_note_types.py"), "--check"], capture_output=True, text=True
)
assert result.returncode == 0, result.stdout + result.stderr
print("note_type_export_test passed")
