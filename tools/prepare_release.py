#!/usr/bin/env python3

import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CHANGESET_DIR = ROOT / ".changeset"
CHANGELOG_PATH = ROOT / "CHANGELOG.md"


def pending_changesets():
    return sorted(
        path
        for path in CHANGESET_DIR.glob("*.md")
        if path.name != "README.md"
    )


def notes_with_headings(changesets):
    """
    Returns the text of the only changeset when it starts with a heading, and None otherwise.

    Changesets prints each text as one list item under "Major Changes", which would put these headings inside a list.
    """
    if len(changesets) != 1:
        return None
    _, _, text = changesets[0].read_text(encoding="utf-8").split("---\n", 2)
    text = text.strip()
    return text if text.startswith("### ") else None


def with_entry(changelog, version, notes):
    """
    Replaces what the changelog says about `version` with `notes`.
    """
    before, heading, rest = changelog.partition(f"## {version}\n")
    if not heading:
        raise SystemExit(f"Could not find ## {version} in CHANGELOG.md")
    _, next_heading, older = rest.partition("\n## ")
    return f"{before}{heading}\n{notes}\n{next_heading}{older}"


def run(command):
    subprocess.run(command, cwd=ROOT, check=True)


def main():
    changesets = pending_changesets()
    if not changesets:
        print("No pending changesets; release preparation is a no-op")
        return

    notes = notes_with_headings(changesets)
    run(["npx", "changeset", "version"])
    if notes:
        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        changelog = CHANGELOG_PATH.read_text(encoding="utf-8")
        CHANGELOG_PATH.write_text(with_entry(changelog, version, notes), encoding="utf-8")
    run(["python3", "tools/sync_release_metadata.py"])
    print(f"Consumed {len(changesets)} changeset(s)")


if __name__ == "__main__":
    main()
