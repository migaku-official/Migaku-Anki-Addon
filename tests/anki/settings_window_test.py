"""
Opens the Settings/Help window for each kind of browser extension and checks which card pages it lists.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/settings_window_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]

import aqt
from aqt.qt import QApplication, QCheckBox, QWidget

app = QApplication([])

uses_migaku_settings = False
settings = {}
aqt.mw = QWidget()
aqt.mw.addonManager = types.SimpleNamespace(setConfigAction=lambda name, action: None)
aqt.mw.migaku_connection = types.SimpleNamespace(card_creator_uses_migaku_settings=lambda: uses_migaku_settings)


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


# Load the window without the package __init__ files, the config module and the setup pages, which need Anki's main window.
module("addon").__path__ = [str(root / "src")]
module("addon.menu").__path__ = [str(root / "src" / "menu")]
module("addon.config", get=lambda key, default=None: settings.get(key, default), set=settings.__setitem__)
module("addon.menu.vacation_window", BalanceSchedulerVacationWindow=None)
module("addon.version", VERSION_STRING="")
SETUP_PAGES = (
    "ExtensionWidget GlobalHotkeysWidget InplaceEditorWidget LanguageWidget ReviewWidget SyntaxAddRemoveWidget SyntaxWidget"
)
module("addon.tutorial_widgets", **{name: None for name in SETUP_PAGES.split()})
settings_widgets = importlib.import_module("addon.settings_widgets")
# The other pages read the collection.
CARD_PAGES = ("Media Files", "Field Settings")
settings_widgets.SETTINGS_WIDGETS[:] = [
    page for page in settings_widgets.SETTINGS_WIDGETS if page and page.TITLE in CARD_PAGES
]
SettingsWindow = importlib.import_module("addon.menu.settings_window").SettingsWindow


def listed(window):
    return [window.stack_selector.item(row).text() for row in range(window.stack_selector.count())]


assert listed(SettingsWindow()) == ["Media Files", "Field Settings"]

uses_migaku_settings = True
settings.update(convert_audio_mp3=False, normalize_audio=False)
window = SettingsWindow()
assert listed(window) == ["Field Settings"], listed(window)
# The page can still be used, and closing the window keeps what the page it leaves out had set.
(line_breaks,) = window.widgets[0].findChildren(QCheckBox)
line_breaks.setChecked(True)
window.accept()
assert settings == {
    "convert_audio_mp3": False,
    "normalize_audio": False,
    "remove_sentence_linebreaks": True,
    "field_regex": [],
}, settings

print("settings_window_test passed")
