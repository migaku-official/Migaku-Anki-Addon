"""
Tells the user, once per Anki version, when the Anki they run is outside the versions this add-on is tested with.
"""

from anki.buildinfo import version
from aqt.qt import QMessageBox

from . import config
from .supported_versions import TESTED_FROM, is_tested, parse
from .user_text import ANKI_VERSION_NEWER_TEXT, ANKI_VERSION_OLDER_TEXT, ANKI_VERSION_UNREADABLE_TEXT
from .util import show_msg_box

IGNORED_VERSIONS_KEY = "ignore_version_check"


def message_for(anki_version: str):
    """
    Returns the message for an Anki version outside the tested range, or None inside it.
    """
    parsed = parse(anki_version)
    if parsed is None:
        return ANKI_VERSION_UNREADABLE_TEXT
    if is_tested(parsed):
        return None
    text = ANKI_VERSION_OLDER_TEXT if parsed < TESTED_FROM else ANKI_VERSION_NEWER_TEXT
    return text.format(version=anki_version)


def check_anki_version_dialog():
    ignored = config.get(IGNORED_VERSIONS_KEY, {})
    if version in ignored:
        return

    text = message_for(version)
    if text is None:
        return

    result = show_msg_box(
        text,
        buttons=(QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes),
    )
    if result == QMessageBox.StandardButton.Yes:
        ignored[version] = True
        config.set(IGNORED_VERSIONS_KEY, ignored, True)
