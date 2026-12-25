"""
The Anki versions this add-on is tested with.

CI loads the add-on in the first and last release of each Python version Anki bundles within the range, and a weekly
run tries the newest release and beta. Supporting a new Anki release is a green run of that check, a change to
TESTED_UNTIL, and the same version at the top of the CI matrix, which a test keeps in step. On a newer Anki the add-on
still runs, and the user is told which versions are tested. On an older one it may not load.
"""

import re
from typing import Optional, Tuple

TESTED_FROM = (23, 12, 1)
TESTED_UNTIL = (26, 11, 0)

Version = Tuple[int, int, int]


def parse(version: str) -> Optional[Version]:
    """
    Reads a version such as 26.09.5, 26.05, 2.1.66 or the beta 26.11b1, or returns None when it cannot.
    """
    match = re.match(r"(\d+)\.(\d+)(?:\.(\d+))?", version or "")
    if match is None:
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch or 0)


def is_tested(version: Optional[Version]) -> bool:
    return version is not None and TESTED_FROM <= version <= TESTED_UNTIL


def display(version: Version) -> str:
    """
    Writes a version the way Anki names its releases: 2.1.66 before 23.10, then year and month, such as 26.09.5 or 26.05.
    """
    major, minor, patch = version
    if major < 23:
        return f"{major}.{minor}.{patch}"
    text = f"{major}.{minor:02d}"
    return f"{text}.{patch}" if patch else text
