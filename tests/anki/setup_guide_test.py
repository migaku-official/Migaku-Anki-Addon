"""
Opens the setup guide and checks its pages: which there are, that no page shows HTML tags as text, how the Browser
Extension page shows the connected browsers and lets the user choose, and where the last page sends the user to choose a
deck. Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for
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
from aqt.qt import QApplication, QLabel, QPushButton, QRadioButton, Qt, QTextDocument, QWidget
from aqt.theme import WidgetStyle

app = QApplication([])


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


uses_migaku_settings = False
connected = False
aqt.mw = QWidget()
aqt.mw.pm = types.SimpleNamespace(get_widget_style=lambda: WidgetStyle.ANKI)
browsers, in_use = [], None
used, shown, refreshes = [], [], []
aqt.mw.migaku_connection = types.SimpleNamespace(
    is_connected=lambda: connected,
    card_creator_uses_migaku_settings=lambda: uses_migaku_settings,
    connected_browsers=lambda: (browsers, in_use),
    browsers_changed=types.SimpleNamespace(connect=refreshes.append),
    use_browser=used.append,
    show_browser=shown.append,
)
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

# The extension connects only once Anki is chosen there, so that is one of the steps.
steps = page_text(tutorial_widgets.ExtensionWidget())
assert "Under Card settings > Send card to, choose Anki." in steps, steps
# The steps are on the page, so its status line doesn't repeat them.
assert "● Not connected" in steps.split("\n"), steps


def browser(name, number=1):
    return types.SimpleNamespace(name=name, number=number)


def controls(page, kind):
    return [control for control in page.findChildren(kind) if control.isVisible()]


def shown_labels(page):
    app.processEvents()
    return "\n".join(shown_text(label) for label in controls(page, QLabel))


browser_page = tutorial_widgets.ExtensionWidget()
refresh = refreshes[-1]
browser_page.show()

# One browser is only confirmed, by its name when it is known. Its number would mean nothing alone.
for only, status in (
    (browser("Edge"), "● Connected to the Migaku extension in Edge"),
    (browser("Chrome", 2), "● Connected to the Migaku extension in Chrome"),
    (browser(None), "● Connected to the Migaku extension"),
):
    browsers, in_use = [only], only
    refresh()
    text = shown_labels(browser_page)
    assert status in text.split("\n"), text
    assert "Choose the browser" not in text, text
    assert not controls(browser_page, QRadioButton) and not controls(browser_page, QPushButton)

# With more than one, the user chooses, and each can show itself.
browsers = [browser("Chrome"), browser("Chrome", 2), browser(None), browser(None, 2)]
in_use = browsers[1]
refresh()
text = shown_labels(browser_page)
assert "● Connected to the Migaku extension in 4 browsers" in text.split("\n"), text
assert "Choose the browser Anki uses" in text, text
choices = controls(browser_page, QRadioButton)
assert [choice.text() for choice in choices] == ["Chrome", "Chrome (2)", "Browser 1", "Browser 2"]
assert [choice.isChecked() for choice in choices] == [False, True, False, False]
choices[2].click()
assert used == [browsers[2]]
controls(browser_page, QPushButton)[3].click()
assert shown == [browsers[3]] and len(used) == 1

browsers, in_use = [], None
refresh()
assert "● Not connected" in shown_labels(browser_page).split("\n")
assert not controls(browser_page, QRadioButton)

# An extension can connect while the guide is open, so the last page asks when it shows. Without one, nobody knows where
# the deck is chosen, whatever was connected before.
last_page = tutorial_widgets.FirstCardWidget(is_tutorial=True)
for connected, uses_migaku_settings, step in (
    (False, False, "Follow the steps on the Browser Extension page first"),
    (False, True, "Follow the steps on the Browser Extension page first"),
    (True, True, "Choose a deck and create your card"),
    (True, False, "In Anki, open"),
):
    last_page.hide()
    text = page_text(last_page)
    assert step in text, (uses_migaku_settings, text)

# Settings/Help shows the same page.
assert tutorial_widgets.FirstCardWidget in SETTINGS_WIDGETS
assert page_text(tutorial_widgets.FirstCardWidget()) == text

print("setup_guide_test passed")
