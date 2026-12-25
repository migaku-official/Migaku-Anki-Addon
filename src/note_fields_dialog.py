"""
Asks the user before adding fields to their Migaku note types: the newest ones, and any that went missing.
`fields_to_offer()` decides which, for the dialog and for its menu item, which shows only while there are any.

Adding fields replaces the whole collection on AnkiWeb, so for a profile logged in to AnkiWeb the button adds them
through `change_and_upload()`, which syncs first and uploads at once. The dialog opens only once this computer is in
step with AnkiWeb: after a sync, and after AnkiWeb confirms nothing is left to sync.

On profile open the dialog waits for the first such sync of the session, automatic or started by the user,
unless the user skipped all of these fields on this profile before. The menu item starts a sync and asks after it.
A profile without an AnkiWeb login is asked at once. Once it has synced before, the dialog says to log in first when
there are other devices, because the next sync after adding fields keeps only one of the two copies.
"""

from html import escape
from typing import Dict, List, Set

import aqt
from aqt.qt import QAction, QMessageBox, QTimer
from aqt.utils import tooltip

from . import config
from .message_box import ask_user, show_message
from .migaku_connection import sync_status
from .note_fields import ADDED_FIELDS
from .note_type_mgr import add_fields, missing_fields, update_all_installed
from .schema_change import Outcome, change_and_upload, clear_unfinished
from .user_text import (
    FIELDS_ADD_BUTTON,
    FIELDS_COLLECTION_CHANGED_TEXT,
    FIELDS_FULL_SYNC_PENDING_TEXT,
    FIELDS_LATER_TEXT,
    FIELDS_LOGGED_OUT_TEXT,
    FIELDS_MENU_ITEM,
    FIELDS_NOT_IN_SYNC_TOOLTIP,
    FIELDS_NOT_SYNCED_TEXT,
    FIELDS_OWN_TEXT,
    FIELDS_SKIP_BUTTON,
    FIELDS_STILL_SYNCING_TOOLTIP,
    FIELDS_SYNC_TEXT,
    FIELDS_TEXT,
    FIELDS_TITLE,
    FIELDS_UPLOAD_UNCONFIRMED_TEXT,
    FIELDS_UPLOADED_TEXT,
)

# The names of the fields the user skipped, by profile
SKIPPED_FIELDS_KEY = "skipped_fields"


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
    if clear_unfinished(aqt.mw.col):
        # Anki syncs right after this, and may ask which copy to keep
        on_outcome(Outcome.UPLOAD_UNCONFIRMED, "")
    if names_in(fields_to_offer()) <= skipped_fields():
        return
    if logged_in():
        State.profile_open = True
    else:
        ask()


def on_profile_will_close() -> None:
    # The sync Anki runs on close must not open the dialog.
    end_waits()


def ask_from_menu() -> None:
    if not logged_in():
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
        # Anki calls this inside `sync_did_finish` when the answer is quick, and only refreshes its window afterwards
        QTimer.singleShot(0, lambda: answer(future))

    def answer(future) -> None:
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
        if fields_to_offer():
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


def fields_to_offer() -> Dict[int, List[str]]:
    """
    Returns the fields the user can add now, by note type id.
    Source, Frequency and Frequency Rank are among them once a browser extension that fills them has connected. Only
    one whose card creator uses Migaku's own Anki settings does.
    """
    return missing_fields(aqt.mw.col, aqt.mw.migaku_connection.card_creator_uses_migaku_settings())


def names_in(fields: Dict[int, List[str]]) -> Set[str]:
    return {name for names in fields.values() for name in names}


def skipped_fields() -> Set[str]:
    return set(config.get(SKIPPED_FIELDS_KEY, {}).get(aqt.mw.pm.name, []))


def remember_skipped(names: Set[str]) -> None:
    config.set(SKIPPED_FIELDS_KEY, {**config.get(SKIPPED_FIELDS_KEY, {}), aqt.mw.pm.name: sorted(names)}, do_write=True)


def show_action_when_needed() -> None:
    # The menu can open while a sync has the collection closed
    action.setVisible(collection_open() and bool(fields_to_offer()))


def ask() -> None:
    # Whatever opened it, the dialog answers every wait of the session.
    end_waits()
    uploads = logged_in()
    fields = fields_to_offer()
    by_name = {aqt.mw.col.models.get(note_type_id)["name"]: names for note_type_id, names in fields.items()}
    parts = [question(by_name), sync_text(), FIELDS_LATER_TEXT]
    text = "\n\n".join(part for part in parts if part)
    adds = ask_user(FIELDS_TITLE, text, accept=FIELDS_ADD_BUTTON, reject=FIELDS_SKIP_BUTTON)
    remember_skipped(set() if adds else skipped_fields() | names_in(fields))
    if adds and uploads:
        change_and_upload(lambda col: add_fields(col, fields), on_outcome)
    elif adds:
        add_fields(aqt.mw.col, fields)
        update_all_installed()


def sync_text() -> str:
    """
    What adding fields means for the user's other devices. Nothing for a collection that never synced.
    """
    if logged_in():
        return FIELDS_SYNC_TEXT
    has_synced = aqt.mw.col.db.scalar("SELECT ls FROM col") > 0
    return FIELDS_LOGGED_OUT_TEXT if has_synced else ""


def question(fields: Dict[str, List[str]]) -> str:
    """
    Names the fields to add, given by note type name.
    """
    parts = []
    lacking_new = [note_type for note_type, names in fields.items() if set(names) & set(ADDED_FIELDS)]
    if lacking_new:
        parts.append(FIELDS_TEXT.format(note_types=escape(", ".join(lacking_new))))
    own_fields = {note_type: [name for name in names if name not in ADDED_FIELDS] for note_type, names in fields.items()}
    lacking_own = [
        f"• {escape(note_type)}: {', '.join(f'<b>{escape(name)}</b>' for name in names)}"
        for note_type, names in own_fields.items()
        if names
    ]
    if lacking_own:
        parts.append(FIELDS_OWN_TEXT.format(note_types="\n".join(lacking_own)))
    return "\n\n".join(parts)


def on_outcome(outcome: Outcome, error: str) -> None:
    if outcome is Outcome.DONE:
        update_all_installed()
        show_message(FIELDS_TITLE, FIELDS_UPLOADED_TEXT, QMessageBox.Icon.Information)
        return
    text = {
        Outcome.NOT_SYNCED: FIELDS_NOT_SYNCED_TEXT,
        Outcome.FULL_SYNC_PENDING: FIELDS_FULL_SYNC_PENDING_TEXT,
        Outcome.COLLECTION_CHANGED: FIELDS_COLLECTION_CHANGED_TEXT,
        Outcome.UPLOAD_UNCONFIRMED: FIELDS_UPLOAD_UNCONFIRMED_TEXT,
    }[outcome]
    text = text.format(error=f"{escape(error)}\n\n" if error else "")
    show_message(FIELDS_TITLE, text, QMessageBox.Icon.Warning)


action = QAction(FIELDS_MENU_ITEM, aqt.mw)
action.triggered.connect(ask_from_menu)
