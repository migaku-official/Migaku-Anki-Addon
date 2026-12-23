import aqt
from aqt.qt import *
from ..editor.current_editor import get_add_cards
from ..config import set
from .. import note_fields_dialog

from . import (
    settings_window,
    ease_reset,
    retirement,
    balance_scheduler,
    dayoff_window,
    vacation_window,
    export_logs,
)

menu = QMenu("Migaku", aqt.mw)

titleItem = QAction("Map Fields…", aqt.mw)
titleItem.triggered.connect(lambda: aqt.mw.onAddCard())

typeItem = QAction("", aqt.mw)
typeItem.setEnabled(False)


def notetypeTrigger():
    aqt.mw.onAddCard()
    addcards = get_add_cards()["addcards"]
    addcards.show_notetype_selector()


typeItem.triggered.connect(notetypeTrigger)


deckItem = QAction("", aqt.mw)
deckItem.setEnabled(False)


def deckTrigger():
    aqt.mw.onAddCard()
    addcards = get_add_cards()["addcards"]
    addcards.deck_chooser.choose_deck()


deckItem.triggered.connect(deckTrigger)


def setup_menu():
    menu.addAction(settings_window.action)
    menu.addAction(export_logs.action)
    menu.addAction(note_fields_dialog.action)

    menu.addSeparator()
    menu.addAction(ease_reset.action)
    menu.addAction(retirement.action)
    menu.addAction(balance_scheduler.action)
    menu.addAction(vacation_window.action)
    menu.addAction(dayoff_window.action)

    card_settings_separator = menu.addSeparator()
    menu.addAction(titleItem)
    menu.addAction(typeItem)
    menu.addAction(deckItem)

    def show_card_settings_for_older_extensions():
        # With an extension that uses Migaku's own settings, these decide nothing about where its cards go
        shown = not aqt.mw.migaku_connection.card_creator_uses_migaku_settings()
        for item in (card_settings_separator, titleItem, typeItem, deckItem):
            item.setVisible(shown)

    menu.aboutToShow.connect(show_card_settings_for_older_extensions)
    menu.aboutToShow.connect(note_fields_dialog.show_action_when_needed)

    aqt.mw.form.menubar.insertMenu(aqt.mw.form.menuHelp.menuAction(), menu)


def activate_deck_type():
    pass


def deactivate_deck_type():
    pass


def set_type_name(name, id):
    set("migakuNotetypeId", id, do_write=True)
    typeItem.setText(f"Type: {name}")


def set_deck_name(name, id):
    set("migakuDeckId", id, do_write=True)
    deckItem.setText(f"Deck: {name}")
