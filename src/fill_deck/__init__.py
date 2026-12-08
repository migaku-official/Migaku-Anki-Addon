"""
Fill Deck: Migaku fills the empty audio, definition and AI note fields of a deck made outside Migaku.

The browser extension generates the content with the user's Migaku account, and decides who may use it: it tells the
add-on how many notes one run may fill, and until it does, the menu items stay hidden.
"""

import aqt
from aqt.browser import Browser
from aqt.qt import QAction

from ..menu import menu
from ..user_text import FILL_DECK_MENU_ITEM
from .dialog import FillDeckDialog, register_hooks


def setup() -> None:
    register_hooks()
    action = QAction(FILL_DECK_MENU_ITEM, aqt.mw)
    action.triggered.connect(lambda: FillDeckDialog(parent=aqt.mw).exec())
    _show_when_allowed(action)
    menu.addAction(action)
    aqt.gui_hooks.browser_menus_did_init.append(_setup_browser_menu)


def _setup_browser_menu(browser: Browser) -> None:
    action = QAction(FILL_DECK_MENU_ITEM, browser)
    action.triggered.connect(lambda: _open_from_browser(browser))
    _show_when_allowed(action)
    browser.form.menu_Notes.insertAction(browser.form.actionManage_Note_Types, action)


def _open_from_browser(browser: Browser) -> None:
    """
    Opens on the deck and note type of the first selected note, so a user browsing a deck lands on it.
    """
    deck_id = note_type_id = None
    selected = browser.selected_cards()
    if selected:
        card = aqt.mw.col.get_card(selected[0])
        deck_id = card.odid or card.did
        note_type_id = card.note_type()["id"]
    FillDeckDialog(deck_id=deck_id, note_type_id=note_type_id, parent=browser).exec()


def _show_when_allowed(action: QAction) -> None:
    connection = aqt.mw.migaku_connection
    action.setVisible(connection.fill_deck_max_notes is not None)
    connection.fill_deck_changed.connect(action.setVisible)
