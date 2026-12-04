"""
Checks which message the add-on shows for an Anki version outside the tested range.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/anki_version_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

root = Path(__file__).parents[2]

# Load the module without the add-on's package __init__, config module and helpers, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
util = types.ModuleType("addon.util")
util.show_msg_box = lambda *args, **kwargs: None
sys.modules.update({"addon": addon, "addon.config": config, "addon.util": util})
anki_version = importlib.import_module("addon.anki_version")
user_text = importlib.import_module("addon.user_text")

assert anki_version.message_for("23.12.1") is None
assert anki_version.message_for("26.09.5") is None
assert anki_version.message_for("25.02.7") is None

assert anki_version.message_for("2.1.66") == (
    "This Migaku add-on is tested with Anki 23.12.1 to 26.09.5. "
    "You are using Anki 2.1.66, which is older, so some Migaku features may not work. "
    "Update Anki to 23.12.1 or newer.\n\n"
    "Hide this message for Anki 2.1.66?"
), anki_version.message_for("2.1.66")
assert anki_version.message_for("23.10.1") == user_text.ANKI_VERSION_OLDER_TEXT.format(version="23.10.1")

assert anki_version.message_for("26.11b1") == (
    "This Migaku add-on is tested with Anki 23.12.1 to 26.09.5. "
    "You are using Anki 26.11b1, which came out after this version of the add-on was tested. "
    "If something in Migaku does not work, check for an add-on update in Tools > Add-ons.\n\n"
    "Hide this message for Anki 26.11b1?"
), anki_version.message_for("26.11b1")

assert anki_version.message_for("dev") == (
    "The Migaku add-on could not read which Anki version you are using. "
    "It is tested with Anki 23.12.1 to 26.09.5.\n\n"
    "Hide this message?"
)

print("anki_version_test passed")
