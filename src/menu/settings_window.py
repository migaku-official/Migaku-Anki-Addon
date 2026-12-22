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

        uses_migaku_settings = aqt.mw.migaku_connection.card_creator_uses_migaku_settings()
        for wcls in SETTINGS_WIDGETS:
            if wcls.FOR_OLDER_EXTENSIONS_ONLY and uses_migaku_settings:
                continue
            w = wcls()
            w.settings_window = self
            self.widgets.append(w)
            self.stack_selector.addItem(w.TITLE)
            self.stack.addWidget(w)

        self.toggle_advanced(config.get("show_advanced", False))

    def closeEvent(self, _evt):
        self.accept()

    def accept(self):
        for w in self.widgets:
            w.save()
        super().accept()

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
