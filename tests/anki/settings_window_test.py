"""
Changes every setting in the Settings/Help window, closes it with its close button, Esc or `accept`, and checks that
all of them are still there after a restart of Anki. Also checks what happens when saving fails, that a window closed
without a change leaves the collection alone, that Enter presses no button by itself, and that the page for media files
says why ffmpeg is missing.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/settings_window_test.py`.
"""

import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]
folder = Path(tempfile.mkdtemp())
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from anki.collection import Collection
from aqt.qt import (
    QAbstractSlider,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QEvent,
    QKeyEvent,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    Qt,
    QTimer,
    QWidget,
)
from aqt.theme import WidgetStyle

app = QApplication([])


def module(name, **contents):
    made = types.ModuleType(name)
    made.__dict__.update(contents)
    sys.modules[name] = made
    return made


class AddonManager:
    """
    Keeps the add-on's config in a file, as Anki does.
    """

    file = folder / "meta.json"
    writes = 0

    def getConfig(self, _module):
        return json.loads(self.file.read_text()) if self.file.exists() else {}

    def writeConfig(self, _module, config):
        self.writes += 1
        self.file.write_text(json.dumps(config))

    def setConfigAction(self, _module, _action):
        pass


installed = set()
aqt.mw = QWidget()
aqt.mw.pm = types.SimpleNamespace(get_widget_style=lambda: WidgetStyle.ANKI)
aqt.mw.addonManager = AddonManager()
aqt.mw.migaku_connection = types.SimpleNamespace(card_creator_uses_migaku_settings=lambda: False)
aqt.mw.col = Collection(str(folder / "collection.anki2"))
aqt.mw.col.decks.id("Other deck")
aqt.mw.col.decks.add_config("Other group")


def start_anki():
    """
    Loads the settings window as a new start of Anki does, without the parts of the add-on that need its main window.
    """
    for name in [name for name in sys.modules if name.split(".")[0] == "addon"]:
        del sys.modules[name]
    module("addon").__path__ = [str(root / "src")]
    module("addon.note_type_mgr", is_installed=lambda lang: lang.code in installed, install=lambda lang: installed.add(lang.code))
    module("addon.global_hotkeys", HotkeyConfigWidget=lambda handler: QWidget(), hotkey_handler=types.SimpleNamespace(is_available=lambda: True))
    module("addon.migaku_connection", ConnectionStatusLabel=QLabel).__path__ = [str(root / "src" / "migaku_connection")]
    module("addon.menu").__path__ = [str(root / "src" / "menu")]
    module("addon.menu.vacation_window", BalanceSchedulerVacationWindow=None)
    module("addon.inplace_editor", update_show_empty_fields=lambda: None)
    module("addon.version", VERSION_STRING="")
    return importlib.import_module("addon.menu.settings_window").SettingsWindow


def with_window(action):
    """
    Opens the window as the menu does, runs the action in it, and returns the action's answer once the window is closed.
    """
    answers = []

    def act():
        window = app.activeModalWidget()
        try:
            answers.append(action(window))
        finally:
            if window.isVisible():
                window.hide()

    SettingsWindow = start_anki()
    QTimer.singleShot(0, act)
    SettingsWindow.show_modal()
    assert answers, "the action failed"
    return answers[0]


def press(widget, key):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        app.sendEvent(widget, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))


def page(window, title):
    return next(widget for widget in window.widgets if widget.TITLE == title)


def is_in_spin_box(widget):
    return isinstance(widget.parent(), (QSpinBox, QDoubleSpinBox))


def controls(window):
    """
    Every control that holds a setting, with how to read and how to change it.
    """
    for number, widget in enumerate(window.widgets):
        selector = getattr(widget, "selector", None)
        for kind, read, change in (
            (QCheckBox, lambda c: c.isChecked(), lambda c: c.setChecked(not c.isChecked())),
            (QAbstractSlider, lambda c: c.value(), lambda c: c.setValue(c.value() - 200 if c.value() > 500 else c.value() + 200)),
            (QSpinBox, lambda c: c.value(), lambda c: c.setValue(c.value() + 3)),
            (QDoubleSpinBox, lambda c: c.value(), lambda c: c.setValue(c.value() + 0.5)),
            (QComboBox, lambda c: c.currentIndex(), lambda c: c.setCurrentIndex(1 - min(c.currentIndex(), 1))),
            (QLineEdit, lambda c: c.text(), lambda c: c.setText(c.text() + "x")),
        ):
            for control in widget.findChildren(kind):
                is_scroll_bar = type(control).__name__ == "QScrollBar"
                if control is not selector and not is_scroll_bar and not is_in_spin_box(control):
                    yield f"{number} {widget.TITLE} {kind.__name__}", control, read, change


def settings(window):
    return [(name, read(control)) for name, control, read, _ in controls(window)]


def add_rule(window):
    window_page = page(window, "Field Settings")
    next(button for button in window_page.findChildren(QPushButton) if button.text() == "Add").click()


def close(window):
    window.close()


def escape(window):
    press(window, Qt.Key.Key_Escape)


def accept(window):
    window.accept()


for way in (close, escape, accept):

    def change_everything(window):
        add_rule(window)
        before = settings(window)
        for _, control, _, change in list(controls(window)):
            change(control)
        after = settings(window)
        unchanged = [old for old, new in zip(before, after) if old == new]
        assert not unchanged, unchanged
        languages = page(window, "Language Selection").lang_list
        languages.item(len(installed)).setCheckState(Qt.CheckState.Checked)
        aqt.mw.addonManager.writes = 0
        way(window)
        assert not window.isVisible(), way.__name__
        return after

    languages_before = len(installed)
    changed = with_window(change_everything)
    writes = aqt.mw.addonManager.writes
    assert len(installed) == languages_before + 1, way.__name__
    kept = with_window(settings)
    lost = [(new, old) for new, old in zip(changed, kept) if new != old]
    assert len(changed) == len(kept) and not lost, (way.__name__, len(changed), len(kept), lost)
    assert writes == 1, (way.__name__, writes)

    def remove_rule(window):
        table = page(window, "Field Settings").regex_table
        rows = table.rowCount()
        table.cellWidget(rows - 1, 3).click()
        way(window)
        return rows - 1

    rows = with_window(remove_rule)
    assert with_window(lambda window: page(window, "Field Settings").regex_table.rowCount()) == rows, way.__name__


def change_one(number):
    def action(window):
        name, control, read, change = list(controls(window))[number]
        change(control)
        close(window)
        return name, read(control)

    return action


# One control at a time, because the pages for options groups save all their controls when one of them changes.
for number in range(len(with_window(settings))):
    changed = with_window(change_one(number))
    kept = with_window(settings)[number]
    assert changed == kept, (changed, kept)


def change_factor_and_switch_group(window):
    promotion = page(window, "Card Promotion")
    changed = promotion.factor.value() + 1
    promotion.factor.setValue(changed)
    promotion.selector.setCurrentIndex(1)
    promotion.selector.setCurrentIndex(0)
    return changed, promotion.factor.value()


changed, kept = with_window(change_factor_and_switch_group)
assert changed == kept, (changed, kept)


def close_with_errors(window):
    """
    Closes the window with Esc while an error is expected, and returns the messages Anki would show.
    """
    messages = []
    hook, sys.excepthook = sys.excepthook, lambda _type, error, _trace: messages.append(str(error))
    escape(window)
    sys.excepthook = hook
    assert not window.isVisible()
    return messages


def rule_count(window):
    return page(window, "Field Settings").regex_table.rowCount()


def close_with_a_page_that_fails(window):
    def fail():
        raise RuntimeError("this page cannot be saved")

    add_rule(window)
    page(window, "Language Selection").save = fail
    return rule_count(window), close_with_errors(window)


rules, messages = with_window(close_with_a_page_that_fails)
assert messages == ["this page cannot be saved"], messages
assert with_window(rule_count) == rules


def close_with_a_config_that_cannot_be_written(window):
    def fail(_module, _config):
        raise PermissionError("the config cannot be written")

    aqt.mw.addonManager.writeConfig = fail
    messages = close_with_errors(window)
    del aqt.mw.addonManager.writeConfig
    return messages


messages = with_window(close_with_a_config_that_cannot_be_written)
assert messages == ["the config cannot be written"], messages

# A window closed without a change leaves the collection alone, also when a chosen deck has another name by now.
decks = aqt.mw.col.decks
group = decks.all_config()[0]
group.update(promotion_deck="Renamed deck", retirement_deck="Renamed deck")
decks.update_config(group)
groups_before = decks.all_config()
aqt.mw.col.add_note(aqt.mw.col.new_note(aqt.mw.col.models.by_name("Basic")), decks.id("Default"))
undo_before = aqt.mw.col.undo_status().undo
assert undo_before
for way in (close, escape):
    with_window(way)
    assert decks.all_config() == groups_before, way.__name__
    assert aqt.mw.col.undo_status().undo == undo_before, way.__name__


def press_enter_everywhere(window):
    """
    Presses Enter in each text field of a rule, and on each page, and returns the clicks this caused.
    """
    fields = page(window, "Field Settings")
    add_rule(window)
    add_rule(window)
    clicks = []
    for button in window.findChildren(QPushButton):
        button.clicked.connect(lambda _=False, text=button.text(): clicks.append(text))
    for number in range(window.stack.count()):
        window.stack_selector.setCurrentRow(number)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            press(window, key)
    for row in range(fields.regex_table.rowCount()):
        for column in range(3):
            edit = fields.regex_table.cellWidget(row, column)
            edit.setFocus()
            press(edit, Qt.Key.Key_Return)
    assert window.isVisible()
    return clicks


assert with_window(press_enter_everywhere) == []


def media_texts(window):
    return [label.text() for label in page(window, "Media Files").findChildren(QLabel)]


def media_texts_with_a_problem(window):
    ProgramManager = sys.modules["addon.migaku_connection.program_manager"].ProgramManager
    ProgramManager.problem = "Downloading ffmpeg failed.\n\nRestart Anki."
    return media_texts(type(window)())


texts = with_window(media_texts)
assert with_window(media_texts_with_a_problem) == [
    '<span style="color: red">Downloading ffmpeg failed.<br><br>Restart Anki.</span>', *texts
]

aqt.mw.col.close()
print("settings_window_test passed")
