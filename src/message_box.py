"""
Migaku's own message windows, for texts that need more room than a tooltip.

A text is rich text with plain line breaks: `<b>` marks what stands out, and a name or an error message put into it
has to be escaped. The first paragraph is the heading, which is bold as a whole, so it is one sentence.
"""

import aqt
from aqt.qt import QMessageBox

from .util import default_icon


def ask_user(title: str, text: str, accept: str, reject: str) -> bool:
    """
    Asks a question with two named buttons, and returns whether `accept` was clicked.
    Enter, Esc and closing the window all reject, so `accept` only ever follows a deliberate click.
    """
    box = message_box(title, text)
    accept_button = box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
    reject_button = box.addButton(reject, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(reject_button)
    box.exec()
    return box.clickedButton() == accept_button


def show_message(title: str, text: str, icon: QMessageBox.Icon) -> None:
    box = message_box(title, text)
    box.setIcon(icon)
    box.exec()


def message_box(title: str, text: str) -> QMessageBox:
    heading, _, details = text.partition("\n\n")
    box = QMessageBox(aqt.mw)
    box.setWindowTitle(title)
    box.setWindowIcon(default_icon())
    box.setText(f"<b>{heading}</b>")
    box.setInformativeText(details.replace("\n", "<br>"))
    return box
