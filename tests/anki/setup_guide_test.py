"""
Opens the setup guide and checks its pages: which there are, that no page shows HTML tags as text, and where the last
page sends the user to choose a deck. Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for
example `pip install "aqt[qt]==26.9.5"`, then `python tests/anki/setup_guide_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]

import aqt
from aqt.qt import QApplication, QLabel, Qt, QTextDocument, QWidget
from aqt.theme import WidgetStyle

app = QApplication([])


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


uses_migaku_settings = False
aqt.mw = QWidget()
aqt.mw.pm = types.SimpleNamespace(get_widget_style=lambda: WidgetStyle.ANKI)
aqt.mw.migaku_connection = types.SimpleNamespace(card_creator_uses_migaku_settings=lambda: uses_migaku_settings)
hotkeys_allowed = True
hotkey_handler = types.SimpleNamespace(is_available=lambda: hotkeys_allowed)

# Load the guide without the package __init__ files and the modules that need Anki's main window or a collection.
module("addon").__path__ = [str(root / "src")]
module("addon.config", get=lambda key, default=None: default, set=lambda *args, **kwargs: None, write=lambda: None)
module("addon.note_type_mgr", is_installed=lambda lang: False)
module("addon.global_hotkeys", HotkeyConfigWidget=lambda handler: QWidget(), hotkey_handler=hotkey_handler)
module("addon.migaku_connection", ConnectionStatusLabel=QLabel).__path__ = [str(root / "src" / "migaku_connection")]
module("addon.menu").__path__ = []
module("addon.menu.vacation_window", BalanceSchedulerVacationWindow=None)
module("addon.version", VERSION_STRING="")
tutorial_widgets = importlib.import_module("addon.tutorial_widgets")
SETTINGS_WIDGETS = importlib.import_module("addon.settings_widgets").SETTINGS_WIDGETS
WelcomeWizard = importlib.import_module("addon.welcome_wizard").WelcomeWizard


def shown_text(label):
    """
    The words a user reads on the label, without the markup Qt understood.
    """
    is_rich = label.textFormat() == Qt.TextFormat.RichText or Qt.mightBeRichText(label.text())
    if not is_rich:
        return label.text()
    document = QTextDocument()
    document.setHtml(label.text())
    return document.toPlainText()


def page_text(widget):
    widget.show()
    text = "\n".join(shown_text(label) for label in widget.findChildren(QLabel))
    assert "<" not in text and "&" not in text.replace("Privacy & Security", ""), text
    return text


guide = WelcomeWizard()
assert guide.windowTitle() == "Migaku Setup"
assert [page.title() for page in guide.pages] == [
    "Welcome to Migaku",
    "Language Selection",
    "Browser Extension",
    "Global Hotkeys",
    "Review Settings",
    "Your First Card",
]
for page in guide.pages:
    page_text(page.widget)

# On a Mac that does not allow Anki to read the keyboard yet
hotkeys_allowed = False
permission_page = tutorial_widgets.GlobalHotkeysWidget()
steps = page_text(permission_page)
assert "Open System Settings > Privacy & Security" in steps, steps

# An extension can report its card creator's mode while the guide is open, so the last page asks when it shows.
last_page = tutorial_widgets.FirstCardWidget(is_tutorial=True)
for uses_migaku_settings, step in ((True, "Choose a deck and create your card"), (False, "In Anki, open")):
    last_page.hide()
    text = page_text(last_page)
    assert step in text, (uses_migaku_settings, text)

# Settings/Help shows the same page.
assert tutorial_widgets.FirstCardWidget in SETTINGS_WIDGETS
assert page_text(tutorial_widgets.FirstCardWidget()) == text

print("setup_guide_test passed")
