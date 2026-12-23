import anki
import aqt
from aqt.qt import *

from .. import util
from .. import config
from ..settings_widgets import SETTINGS_WIDGETS


class SettingsWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)

        self.setWindowTitle("Settings/Help - Migaku Anki")
        self.setWindowIcon(util.default_icon())

        lyt = QHBoxLayout()
        self.setLayout(lyt)

        self.stack = QStackedWidget()
        self.stack_selector = QListWidget()
        self.stack_selector.setMaximumWidth(225)
        self.stack_selector.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.stack_selector.currentRowChanged.connect(self.stack.setCurrentIndex)

        lyt.addWidget(self.stack_selector)
        lyt.addWidget(self.stack)

        self.widgets = []

        for wcls in SETTINGS_WIDGETS:
            w = wcls()
            w.settings_window = self
            self.widgets.append(w)
            self.stack_selector.addItem(w.TITLE)
            self.stack.addWidget(w)

        self.toggle_advanced(config.get("show_advanced", False))

    def done(self, result):
        """
        Saves every page. Qt calls this for each way to close the window, Esc included, because the window has no
        button that discards the changes.
        The window closes first and a failing page does not stop the others, so an error neither locks the user in nor
        costs them the rest of their changes.
        """
        super().done(result)
        errors = []
        for w in self.widgets:
            try:
                w.save()
            except Exception as error:
                errors.append(error)
        config.write()
        if errors:
            raise errors[0]

    def keyPressEvent(self, evt):
        # Qt would press a button of the page, such as "Manage Vacations", when the user only confirms a value.
        if evt.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            super().keyPressEvent(evt)

    def toggle_advanced(self, toggle: bool):
        for w in self.widgets:
            w.toggle_advanced(toggle)

    @classmethod
    def show_modal(cls):
        window = cls()
        window.exec()


action = QAction("Settings/Help", aqt.mw)
action.setMenuRole(QAction.MenuRole.NoRole)
action.triggered.connect(SettingsWindow.show_modal)

aqt.mw.addonManager.setConfigAction(__name__, SettingsWindow.show_modal)
