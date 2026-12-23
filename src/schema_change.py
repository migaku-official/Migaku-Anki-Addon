"""
Makes a change that Anki can only sync by replacing the whole copy on AnkiWeb, without losing a review.

Anki merges nothing in such a full sync: an upload deletes every review that AnkiWeb has and this computer lacks.
So the change follows a sync that left the two in step, and it is made in a copy of the collection. The copy is uploaded
as soon as AnkiWeb has confirmed that nothing arrived meanwhile, and takes the collection's place once AnkiWeb has it.
Whatever stops this before the upload leaves the collection as it was, ready for a normal sync. Once the upload has
started, only AnkiWeb knows whether it has the changed copy, so the next sync has to come before the next review.
"""

import glob
import os
import shutil
import tempfile
from enum import Enum, auto
from types import SimpleNamespace
from typing import TYPE_CHECKING, Callable, Optional

import aqt
import aqt.sync
from anki.collection import Collection
from anki.errors import Interrupted, NetworkError, SyncError, SyncErrorKind
from aqt.qt import QTimer, qconnect
from aqt.utils import tr

if TYPE_CHECKING:
    from anki.collection import SyncOutput
    from anki.sync import SyncAuth

COPY_FOLDER = "migaku-upload-"
COPY_NAME = "collection.anki2"


class Outcome(Enum):
    """
    How it ended. The change was made only with DONE.
    """

    DONE = auto()
    # AnkiWeb could not be reached or refused, or the user cancelled.
    NOT_SYNCED = auto()
    # Anki already needed a full sync, and only the user knows which copy to keep.
    FULL_SYNC_PENDING = auto()
    # Another device synced meanwhile, or this collection got a new card.
    COLLECTION_CHANGED = auto()
    # The upload failed or was cancelled. AnkiWeb may have the changed copy all the same.
    UPLOAD_UNCONFIRMED = auto()


class Run:
    """
    What the background task shares with the progress window and with its end.
    """

    output: Optional["SyncOutput"] = None
    uploading: Optional[Collection] = None
    upload_started = False


def change_and_upload(change: Callable[[Collection], None], on_done: Callable[[Outcome, str], None]) -> None:
    """
    Syncs, makes the change and uploads the collection. The profile has to be logged in to AnkiWeb.

    `change` runs in the background on the copy, so it uses nothing but the collection it gets. `on_done` gets the
    outcome and Anki's own error message, empty without an error or when the user cancelled. An error before the upload
    that has nothing to do with the sync, such as a full disk, is raised, and `on_done` is not called.
    """
    mw = aqt.mw
    auth = mw.pm.sync_auth()
    run = Run()

    def sync_and_change() -> Outcome:
        run.output = mw.col.sync_collection(auth, False)
        if run.output.required != run.output.NO_CHANGES:
            return Outcome.FULL_SYNC_PENDING
        if run.output.new_endpoint:
            auth.endpoint = run.output.new_endpoint
        synced = mw.col.db.first("select scm, mod, usn, ls from col")
        mw.col.close()
        # Beside the collection, so that putting it in place is one step on the same disk
        collection_path = os.path.realpath(mw.col.path)
        folder = tempfile.mkdtemp(prefix=COPY_FOLDER, dir=os.path.dirname(collection_path))
        try:
            path = os.path.join(folder, COPY_NAME)
            shutil.copy(collection_path, path)
            changed = Collection(path)
            try:
                change(changed)
                if not is_ankiweb_unchanged(auth, synced):
                    return Outcome.COLLECTION_CHANGED
                run.uploading = changed
                run.upload_started = True
                upload(changed, auth)
            finally:
                run.uploading = None
                changed.close()
            os.replace(path, collection_path)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return Outcome.DONE

    def on_finished(future) -> None:
        timer.stop()
        if mw.col.db is None:
            mw.reopen()
        else:
            aqt.gui_hooks.collection_did_temporarily_close(mw.col)
        mw.col._load_scheduler()
        if run.output is not None:
            mw.pm.set_host_number(run.output.host_number)
            if run.output.new_endpoint:
                mw.pm.set_current_sync_url(run.output.new_endpoint)
        error = future.exception()
        if isinstance(error, SyncError) and error.kind is SyncErrorKind.AUTH:
            mw.pm.clear_sync_auth()
        # What Anki does after its own sync
        mw.col.models._clear_cache()
        aqt.gui_hooks.sync_did_finish()
        mw.reset()
        if error is None:
            # Closing the collection stopped the one that Anki starts after its own sync
            mw.media_syncer.start()
        message = "" if isinstance(error, Interrupted) else str(error)
        if error and run.upload_started:
            on_done(Outcome.UPLOAD_UNCONFIRMED, message)
        elif isinstance(error, (Interrupted, SyncError, NetworkError)):
            on_done(Outcome.NOT_SYNCED, message)
        else:
            on_done(future.result(), "")

    def show_progress() -> None:
        # Anki's own progress texts, which also let the user cancel
        uploading = run.uploading
        if uploading is None:
            aqt.sync.on_normal_sync_timer(mw)
        else:
            window = SimpleNamespace(col=uploading, progress=mw.progress)
            aqt.sync.on_full_sync_timer(window, tr.sync_uploading_to_ankiweb())

    timer = QTimer(mw)
    qconnect(timer.timeout, show_progress)
    timer.start(150)
    aqt.gui_hooks.sync_will_start()
    aqt.gui_hooks.collection_will_temporarily_close(mw.col)
    mw.taskman.with_progress(sync_and_change, on_finished, immediate=True)


def clear_unfinished(col: Collection) -> bool:
    """
    Removes what a run leaves behind when Anki closes in the middle of it, and returns whether there was such a run.
    AnkiWeb may have the changed copy then, as with `UPLOAD_UNCONFIRMED`.
    """
    folders = glob.glob(os.path.join(glob.escape(os.path.dirname(os.path.realpath(col.path))), f"{COPY_FOLDER}*"))
    unfinished = any(os.path.exists(os.path.join(folder, COPY_NAME)) for folder in folders)
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
    return unfinished


def upload(col: Collection, auth: "SyncAuth") -> None:
    """
    Replaces the copy on AnkiWeb with this collection, which stays open. Media files go with the next normal sync.
    """
    col.close_for_full_sync()
    try:
        col.full_upload_or_download(auth=auth, server_usn=None, upload=True)
    finally:
        # Anki has opened the collection again by itself
        col.reopen(after_full_sync=True)


def is_ankiweb_unchanged(auth: "SyncAuth", synced: list) -> bool:
    """
    Whether AnkiWeb's copy is still the one this computer had when `synced` was read from its `col` row.

    Once the schema changed, Anki answers for the changed collection without asking AnkiWeb, and it remembers AnkiWeb's
    answer for some minutes. An empty collection with the same `col` row has neither problem. Asking changes nothing on
    either side.
    """
    with tempfile.TemporaryDirectory() as folder:
        stand_in = Collection(os.path.join(folder, "collection.anki2"))
        try:
            stand_in.db.execute("update col set scm = ?, mod = ?, usn = ?, ls = ?", *synced)
            status = stand_in.sync_status(auth)
            return status.required == status.NO_CHANGES
        finally:
            stand_in.close()
