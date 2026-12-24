import aqt
from aqt.qt import QButtonGroup, QGridLayout, QLabel, QPushButton, QRadioButton, QVBoxLayout, QWidget

from . import user_text


def label_of(browser) -> str:
    if browser.name is None:
        return user_text.BROWSER_UNNAMED.format(number=browser.number)
    if browser.number == 1:
        return browser.name
    return user_text.BROWSER_SAME_NAME.format(name=browser.name, number=browser.number)


def status_text(browsers) -> str:
    if not browsers:
        return user_text.EXTENSION_NOT_CONNECTED_SHORT
    if len(browsers) > 1:
        return user_text.BROWSERS_CONNECTED.format(count=len(browsers))
    name = browsers[0].name
    return user_text.BROWSER_CONNECTED.format(name=name) if name else user_text.EXTENSION_CONNECTED


class BrowserChoice(QWidget):
    """
    Says which browser is connected. With two or more, the user chooses the one Anki uses, and can make each of them
    show itself.
    """

    def __init__(self):
        super().__init__()
        self._connection = aqt.mw.migaku_connection
        self._status = QLabel()
        self._status.setWordWrap(True)
        self._text = QLabel(user_text.BROWSERS_TEXT)
        self._text.setWordWrap(True)
        self._rows = QWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        for widget in (self._status, self._text, self._rows):
            layout.addWidget(widget)

        self._connection.browsers_changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        browsers, in_use = self._connection.connected_browsers()
        self._status.setText(status_text(browsers))
        self._status.setStyleSheet("color: green" if browsers else "color: red")
        can_choose = len(browsers) > 1
        self._text.setVisible(can_choose)

        rows = self._make_rows(browsers if can_choose else [], in_use)
        self.layout().replaceWidget(self._rows, rows)
        self._rows.hide()
        self._rows.deleteLater()
        self._rows = rows
        rows.setVisible(can_choose)

    def _make_rows(self, browsers, in_use) -> QWidget:
        rows = QWidget(self)
        grid = QGridLayout(rows)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setColumnStretch(2, 1)
        group = QButtonGroup(rows)
        for row, browser in enumerate(browsers):
            choice = QRadioButton(label_of(browser))
            choice.setChecked(browser is in_use)
            choice.clicked.connect(lambda _checked, chosen=browser: self._connection.use_browser(chosen))
            group.addButton(choice)
            grid.addWidget(choice, row, 0)

            show = QPushButton(user_text.BROWSER_SHOW_BUTTON)
            show.setAutoDefault(False)
            show.clicked.connect(lambda _checked, shown=browser: self._connection.show_browser(shown))
            grid.addWidget(show, row, 1)
        return rows
