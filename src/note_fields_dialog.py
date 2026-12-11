"""
Asks the user before adding the new fields to their Migaku note types.

Adding fields makes the next AnkiWeb sync replace the whole collection on one side, and the dialog tells the user
to upload. An upload from a computer that has not pulled the latest reviews from AnkiWeb would overwrite them,
so for a profile logged in to AnkiWeb the dialog only opens once this computer is in step with AnkiWeb:
after a sync, and after AnkiWeb confirms nothing is left to sync.

On profile open the dialog waits for the first such sync of the session, automatic or started by the user,
unless the user skipped it on this profile before. The menu item starts a sync and asks after it.
A profile without an AnkiWeb login has nothing to overwrite, and is asked at once.
"""

import aqt
from aqt.qt import QAction, QMessageBox
from aqt.utils import tooltip

from . import config
from .migaku_connection import sync_status
from .note_fields import add_missing_fields, migaku_note_types, note_types_missing_fields
from .user_text import (
    FIELDS_ADD_BUTTON,
    FIELDS_LATER_TEXT,
    FIELDS_MENU_ITEM,
    FIELDS_NO_NOTE_TYPES_TOOLTIP,
    FIELDS_NOT_IN_SYNC_TOOLTIP,
    FIELDS_NOTHING_TO_ADD_TOOLTIP,
    FIELDS_SKIP_BUTTON,
    FIELDS_STILL_SYNCING_TOOLTIP,
    FIELDS_SYNC_TEXT,
    FIELDS_TEXT,
    FIELDS_TITLE,
)
from .util import default_icon

SKIPPED_PROFILES_KEY = "new_fields_skipped_profiles"


class State:
    """
    What the dialog waits for, and the AnkiWeb check in flight.
    """

    # Each sync that starts and each end of a wait (end_waits) begins a new generation.
    # A check's answer only counts in the generation that asked, since anything newer decides for itself.
    generation = 0
    profile_open = False
    menu = False
    # At most one check runs at a time. A sync that ends meanwhile asks for another check once it returns.
    checking = False
    recheck = False


def register_hooks() -> None:
    # An AnkiWeb answer can arrive inside a sync's end, so the syncing flag must update before these hooks run.
    sync_status.register_hooks()
    aqt.gui_hooks.profile_did_open.append(on_profile_did_open)
    aqt.gui_hooks.profile_will_close.append(on_profile_will_close)
    aqt.gui_hooks.sync_will_start.append(on_sync_will_start)
    aqt.gui_hooks.sync_did_finish.append(on_sync_did_finish)


def on_profile_did_open() -> None:
    end_waits()
    if aqt.mw.pm.name in config.get(SKIPPED_PROFILES_KEY, []) or not note_types_missing_fields(aqt.mw.col):
        return
    if logged_in():
        State.profile_open = True
    else:
        ask()


def on_profile_will_close() -> None:
    # The sync Anki runs on close must not open the dialog.
    end_waits()


def ask_from_menu() -> None:
    if not migaku_note_types(aqt.mw.col):
        tooltip(FIELDS_NO_NOTE_TYPES_TOOLTIP)
    elif not note_types_missing_fields(aqt.mw.col):
        tooltip(FIELDS_NOTHING_TO_ADD_TOOLTIP)
    elif not logged_in():
        ask()
    elif aqt.mw.media_syncer.is_syncing():
        # Anki's sync button only shows the media sync log while one runs, so no sync would follow.
        tooltip(FIELDS_STILL_SYNCING_TOOLTIP)
    else:
        State.menu = True
        aqt.mw.on_sync_button_clicked()


def on_sync_will_start() -> None:
    State.generation += 1


def on_sync_did_finish() -> None:
    if not waiting():
        return
    if State.checking:
        State.recheck = True
    else:
        check_in_sync()


def check_in_sync() -> None:
    """
    Asks AnkiWeb in the background whether this collection has anything left to sync.
    It stays off Anki's collection queue, so collection work never waits on the round trip.
    Any failure to reach AnkiWeb counts as not in step.
    """
    col = aqt.mw.col
    auth = aqt.mw.pm.sync_auth()
    generation = State.generation
    State.checking = True

    def check() -> bool:
        status = col.sync_status(auth)
        return status.required == status.NO_CHANGES

    def done(future) -> None:
        State.checking = False
        try:
            in_sync = future.result()
        except Exception:
            in_sync = False
        on_checked(in_sync, generation)

    aqt.mw.taskman.run_in_background(check, done, uses_collection=False)


def on_checked(in_sync: bool, generation: int) -> None:
    if generation != State.generation:
        # Something newer happened while the check was out. A sync that also ended meanwhile is checked now;
        # one still running is checked when it ends.
        if State.recheck and waiting() and collection_open() and not sync_status.syncing:
            check_in_sync()
        return
    # A check only starts while something waits, and a wait only ends in end_waits() or in this answer.
    if not collection_open():
        return
    if in_sync:
        if note_types_missing_fields(aqt.mw.col):
            ask()
        else:
            end_waits()
    elif State.menu:
        # A profile-open wait carries on to the next sync; a menu request gets an answer now.
        State.menu = False
        tooltip(FIELDS_NOT_IN_SYNC_TOOLTIP)


def end_waits() -> None:
    """
    Stops waiting for a sync, and makes any AnkiWeb answer still out stale.
    """
    State.generation += 1
    State.profile_open = False
    State.menu = False
    # A sync that ended for the old wait gives the new one nothing to check.
    State.recheck = False


def waiting() -> bool:
    return State.profile_open or State.menu


def collection_open() -> bool:
    return aqt.mw.col is not None and aqt.mw.col.db is not None


def logged_in() -> bool:
    return aqt.mw.pm.sync_auth() is not None


def ask() -> None:
    # Whatever opened it, the dialog answers every wait of the session.
    end_waits()
    note_types = note_types_missing_fields(aqt.mw.col)
    box = QMessageBox(aqt.mw)
    box.setWindowTitle(FIELDS_TITLE)
    box.setWindowIcon(default_icon())
    box.setText(FIELDS_TEXT.format(note_types=", ".join(note_type["name"] for note_type in note_types)))
    box.setInformativeText(f"{FIELDS_SYNC_TEXT}\n\n{FIELDS_LATER_TEXT}" if logged_in() else FIELDS_LATER_TEXT)
    add_button = box.addButton(FIELDS_ADD_BUTTON, QMessageBox.ButtonRole.AcceptRole)
    skip_button = box.addButton(FIELDS_SKIP_BUTTON, QMessageBox.ButtonRole.RejectRole)
    # Enter skips, so a full sync only ever starts from a deliberate click.
    box.setDefaultButton(skip_button)
    box.exec()

    skipped = config.get(SKIPPED_PROFILES_KEY, [])
    if box.clickedButton() == add_button:
        add_missing_fields(aqt.mw.col, note_types)
        skipped = [name for name in skipped if name != aqt.mw.pm.name]
    else:
        skipped = sorted(set(skipped) | {aqt.mw.pm.name})
    config.set(SKIPPED_PROFILES_KEY, skipped, do_write=True)


action = QAction(FIELDS_MENU_ITEM, aqt.mw)
action.triggered.connect(ask_from_menu)
