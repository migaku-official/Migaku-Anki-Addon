"""
Checks on which Anki versions the add-on shows its version message at start.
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
shown = []
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
util = types.ModuleType("addon.util")
util.show_msg_box = lambda text, **kwargs: shown.append(text)
sys.modules.update({"addon": addon, "addon.config": config, "addon.util": util})
anki_version = importlib.import_module("addon.anki_version")


def message_on(version):
    """
    The message the add-on shows at start on this Anki version, or None.
    """
    shown.clear()
    anki_version.version = version
    anki_version.check_anki_version_dialog()
    return shown[0] if shown else None


for version in ("23.12.1", "24.11", "25.02.7", "26.05b1", "26.08.1", "26.09.5", "2.1.49", "2.1.65"):
    assert message_on(version) is None, (version, message_on(version))

for version in ("23.12", "23.10.1", "2.1.48"):
    text = message_on(version)
    assert text and f"Your Anki version {version} is older" in text and "(26.09.5)" in text, (version, text)

for version in ("26.09.6", "26.11b1", "2.1.66"):
    text = message_on(version)
    assert text and f"Your Anki version {version} is newer" in text and "(26.09.5)" in text, (version, text)

assert message_on("dev").startswith("Could not determine your Anki version.")

print("anki_version_test passed")
