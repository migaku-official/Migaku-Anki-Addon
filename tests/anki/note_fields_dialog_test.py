"""
Drives the dialog that adds the new fields to Migaku note types through Anki's own profile and sync hooks,
with a real collection and Qt offscreen. AnkiWeb's answer on whether the collection is in step is simulated.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/note_fields_dialog_test.py`.
"""

import importlib
import os
import sys
import tempfile
import types
from concurrent.futures import Future
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QIcon, QMessageBox, QWidget

root = Path(__file__).parents[2]

app = QApplication([])

# Load the dialog without the add-on's package __init__ and config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config_values = {}
config.get = lambda key, default=None: config_values.get(key, default)
config.set = lambda key, value, do_write=False: config_values.__setitem__(key, value)
util = types.ModuleType("addon.util")
util.default_icon = QIcon
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
sys.modules.update({"addon": addon, "addon.config": config, "addon.util": util, "addon.migaku_connection": connection})
note_fields = importlib.import_module("addon.note_fields")
dialog = importlib.import_module("addon.note_fields_dialog")
user_text = importlib.import_module("addon.user_text")
sync_tracking = importlib.import_module("addon.migaku_connection.sync_status")

events = []
answer = {"button": user_text.FIELDS_ADD_BUTTON}
ankiweb = {"in_sync": True, "fails": False}


def exec_and_click(box):
    events.append({"dialog": box.text(), "details": box.informativeText(), "default": box.defaultButton().text()})
    for button in box.buttons():
        if button.text() == answer["button"]:
            box._clicked = button
    return 0


QMessageBox.exec = exec_and_click
QMessageBox.clickedButton = lambda box: box._clicked
dialog.tooltip = lambda text: events.append({"tooltip": text})


class SyncStatus:
    NO_CHANGES = 0
    NORMAL_SYNC = 1

    def __init__(self, required):
        self.required = required


def sync_status(auth):
    if ankiweb["fails"]:
        raise OSError("AnkiWeb is unreachable")
    return SyncStatus(SyncStatus.NO_CHANGES if ankiweb["in_sync"] else SyncStatus.NORMAL_SYNC)


class TaskManager:
    """
    Runs background tasks at once, or holds their callbacks until release() while hold is set,
    the way a slow AnkiWeb answer arrives after other things happened.
    """

    hold = False
    held = []
    on_collection_queue = []

    def run_in_background(self, task, on_done, uses_collection=True):
        self.on_collection_queue.append(uses_collection)
        future = Future()
        try:
            future.set_result(task())
        except Exception as error:
            future.set_exception(error)
        if self.hold:
            self.held.append(lambda: on_done(future))
        else:
            on_done(future)

    def release(self):
        callbacks, TaskManager.held = TaskManager.held, []
        for callback in callbacks:
            callback()


class MediaSyncer:
    syncing = False

    def is_syncing(self):
        return self.syncing


def sync():
    """
    What Anki does when it syncs, automatically or from its sync button.
    """
    events.append("sync")
    aqt.gui_hooks.sync_will_start()
    aqt.gui_hooks.sync_did_finish()


def new_collection():
    col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    for name in ("Migaku Japanese", "Migaku Japanese Custom"):
        note_type = col.models.new(name)
        for field in ("Sentence", "Target Word"):
            col.models.add_field(note_type, col.models.new_field(field))
        template = col.models.new_template("Standard")
        template["qfmt"] = "{{Sentence}}"
        template["afmt"] = "{{FrontSide}}"
        col.models.add_template(note_type, template)
        col.models.add_dict(note_type)
    col.sync_status = sync_status
    return col


def field_names(col, name):
    return [field["name"] for field in col.models.by_name(name)["flds"]]


def open_profile(col, profile, logged_in):
    aqt.mw = QWidget()
    aqt.mw.col = col
    aqt.mw.pm = types.SimpleNamespace(name=profile, sync_auth=lambda: object() if logged_in else None)
    aqt.mw.taskman = TaskManager()
    aqt.mw.media_syncer = MediaSyncer()
    aqt.mw.on_sync_button_clicked = sync
    events.clear()
    aqt.gui_hooks.profile_did_open()


def dialogs():
    return [event for event in events if isinstance(event, dict) and "dialog" in event]


dialog.register_hooks()

# The syncing flag updates before the dialog's own hooks run, whatever else registered first.
for hook, tracking_handler, dialog_handler in (
    (aqt.gui_hooks.sync_will_start, sync_tracking.on_sync_will_start, dialog.on_sync_will_start),
    (aqt.gui_hooks.sync_did_finish, sync_tracking.on_sync_did_finish, dialog.on_sync_did_finish),
):
    assert hook._hooks.index(tracking_handler) < hook._hooks.index(dialog_handler), hook._hooks


# Logged in: nothing shows on open; a sync that leaves the collection behind AnkiWeb keeps it waiting.
col = new_collection()
open_profile(col, "Main", logged_in=True)
assert dialogs() == [], events
ankiweb["in_sync"] = False
events.clear()
sync()
assert events == ["sync"], events

# A sync after which AnkiWeb has nothing left shows it, with the sync steps and the note types it changes.
ankiweb["in_sync"] = True
answer["button"] = user_text.FIELDS_SKIP_BUTTON
sync()
[shown] = dialogs()
assert shown["dialog"] == user_text.FIELDS_TEXT.format(note_types="Migaku Japanese, Migaku Japanese Custom"), shown
assert shown["details"] == user_text.FIELDS_SYNC_TEXT + "\n\n" + user_text.FIELDS_LATER_TEXT, shown
# Pressing Enter skips, so nobody starts a full sync without choosing to
assert shown["default"] == user_text.FIELDS_SKIP_BUTTON, shown
# The dialog already said where to find the fields later, so skipping says nothing more
assert not any("tooltip" in event for event in events if isinstance(event, dict)), events
assert config_values[dialog.SKIPPED_PROFILES_KEY] == ["Main"]
assert field_names(col, "Migaku Japanese") == ["Sentence", "Target Word"]

# It shows once a session: later syncs ask nothing.
events.clear()
sync()
assert dialogs() == [], events

# A skipped profile is not asked again when it opens, whatever the syncs say.
open_profile(col, "Main", logged_in=True)
sync()
assert dialogs() == [], events

# The menu starts a sync and asks after it; Add Fields adds them to every Migaku note type and forgets the skip.
answer["button"] = user_text.FIELDS_ADD_BUTTON
events.clear()
dialog.ask_from_menu()
assert events[0] == "sync", events
assert len(dialogs()) == 1, events
for name in ("Migaku Japanese", "Migaku Japanese Custom"):
    assert field_names(col, name) == ["Sentence", "Target Word"] + note_fields.ADDED_FIELDS, field_names(col, name)
assert config_values[dialog.SKIPPED_PROFILES_KEY] == []

# Nothing left to add.
events.clear()
dialog.ask_from_menu()
assert events == [{"tooltip": user_text.FIELDS_NOTHING_TO_ADD_TOOLTIP}], events
col.close()

# The menu after a sync that did not leave the collection in step, or with AnkiWeb unreachable: a tooltip, no dialog.
col = new_collection()
open_profile(col, "Second", logged_in=True)
for state in ({"in_sync": False, "fails": False}, {"in_sync": True, "fails": True}):
    ankiweb.update(state)
    events.clear()
    dialog.ask_from_menu()
    assert events == ["sync", {"tooltip": user_text.FIELDS_NOT_IN_SYNC_TOOLTIP}], events
ankiweb.update({"in_sync": True, "fails": False})

# The profile-open wait outlives a failed menu request, and the sync Anki runs on close opens nothing.
aqt.gui_hooks.profile_will_close()
events.clear()
sync()
assert dialogs() == [], events
col.close()

# Without an AnkiWeb login there is nothing to overwrite: it asks at once, without the sync steps.
col = new_collection()
answer["button"] = user_text.FIELDS_SKIP_BUTTON
open_profile(col, "Offline", logged_in=False)
[shown] = dialogs()
assert shown["details"] == user_text.FIELDS_LATER_TEXT, shown
assert shown["default"] == user_text.FIELDS_SKIP_BUTTON, shown
col.close()

# The AnkiWeb check never runs on Anki's collection queue.
assert TaskManager.on_collection_queue and not any(TaskManager.on_collection_queue), TaskManager.on_collection_queue


def held_check_then(action):
    """
    Opens a waiting profile, lets a sync start a check whose answer is held, runs action, then releases the answer.
    """
    col = new_collection()
    answer["button"] = user_text.FIELDS_SKIP_BUTTON
    open_profile(col, f"Held {action.__name__}", logged_in=True)
    TaskManager.hold = True
    sync()
    action(col)
    TaskManager.hold = False
    events.clear()
    aqt.mw.taskman.release()
    return col


# An answer that arrives after the profile closed opens nothing, also with the collection closed.
def close(col):
    aqt.gui_hooks.profile_will_close()
    col.close()
    aqt.mw.col = None


held_check_then(close)
assert dialogs() == [], events


# An answer that arrives after the profile started closing, while Anki runs the close sync on the open collection.
def start_closing(col):
    aqt.gui_hooks.profile_will_close()


held_check_then(start_closing)
assert dialogs() == [], events


# An answer for a profile that was switched away from opens nothing, and the new profile keeps waiting for its own sync.
def switch_profile(col):
    open_profile(new_collection(), "Switched to", logged_in=True)


col = held_check_then(switch_profile)
assert dialogs() == [], events
sync()
assert len(dialogs()) == 1, events


# A sync that ends while a check is out starts no second check at once, but one more after the answer.
def second_sync(col):
    ankiweb["in_sync"] = True
    before = len(TaskManager.on_collection_queue)
    sync()
    assert len(TaskManager.on_collection_queue) == before, "a second check ran while one was out"


ankiweb["in_sync"] = False
TaskManager.hold = True
col = new_collection()
open_profile(col, "Rechecked", logged_in=True)
sync()
second_sync(col)
TaskManager.hold = False
events.clear()
aqt.mw.taskman.release()
assert len(dialogs()) == 1, events

# The menu while a media sync runs: a tooltip, and no wait that a later sync would answer.
col = new_collection()
open_profile(col, "Media", logged_in=True)
aqt.gui_hooks.profile_will_close()
aqt.mw.media_syncer.syncing = True
events.clear()
dialog.ask_from_menu()
assert events == [{"tooltip": user_text.FIELDS_STILL_SYNCING_TOOLTIP}], events
aqt.mw.media_syncer.syncing = False
sync()
assert dialogs() == [], events

# A menu request that fails leaves the profile-open wait in place, and the next in-step sync asks once, with no tooltip.
col = new_collection()
open_profile(col, "After failed menu", logged_in=True)
ankiweb["in_sync"] = False
dialog.ask_from_menu()
ankiweb["in_sync"] = True
events.clear()
sync()
assert len(dialogs()) == 1 and not [event for event in events if isinstance(event, dict) and "tooltip" in event and event["tooltip"] == user_text.FIELDS_NOT_IN_SYNC_TOOLTIP], events
ankiweb["in_sync"] = False
events.clear()
sync()
assert events == ["sync"], events
ankiweb["in_sync"] = True

# After a menu request is answered, a later out-of-step sync shows no tooltip.
col = new_collection()
open_profile(col, "Menu answered", logged_in=True)
aqt.gui_hooks.profile_will_close()
dialog.ask_from_menu()
ankiweb["in_sync"] = False
events.clear()
sync()
assert events == ["sync"], events
ankiweb["in_sync"] = True

# Fields that arrived some other way before the in-step sync: nothing to ask.
col = new_collection()
open_profile(col, "Already added", logged_in=True)
note_fields.add_missing_fields(col, note_fields.note_types_missing_fields(col))
events.clear()
sync()
assert dialogs() == [], events
# Nothing is left to ask, so later syncs ask AnkiWeb nothing.
before = len(TaskManager.on_collection_queue)
sync()
assert len(TaskManager.on_collection_queue) == before, "a check ran after nothing was left to ask"

def checks_started():
    return len(TaskManager.on_collection_queue)


def waiting_profile_with_held_check(name):
    """
    Opens a waiting profile and lets a first sync end with its AnkiWeb answer held.
    """
    col = new_collection()
    answer["button"] = user_text.FIELDS_SKIP_BUTTON
    open_profile(col, name, logged_in=True)
    TaskManager.hold = True
    sync()
    return col


def release():
    TaskManager.hold = False
    events.clear()
    aqt.mw.taskman.release()


# An answer that arrives while a newer sync runs opens nothing; that sync's end asks AnkiWeb again.
col = waiting_profile_with_held_check("Sync during check")
aqt.gui_hooks.sync_will_start()
release()
assert dialogs() == [], events
aqt.gui_hooks.sync_did_finish()
assert len(dialogs()) == 1, events

# An answer that arrives after the collection closed under it, as a backup restore does, opens nothing.
col = waiting_profile_with_held_check("Collection closed during check")
database = col.db
col.db = None
release()
assert dialogs() == [], events
col.db = database

# A menu answer made stale by a newer sync shows no tooltip; the newer sync's answer decides, once.
col = new_collection()
open_profile(col, "Stale menu", logged_in=True)
aqt.gui_hooks.profile_will_close()
answer["button"] = user_text.FIELDS_SKIP_BUTTON
ankiweb["in_sync"] = False
TaskManager.hold = True
dialog.ask_from_menu()
ankiweb["in_sync"] = True
sync()
before = checks_started()
release()
assert not [event for event in events if isinstance(event, dict) and event.get("tooltip") == user_text.FIELDS_NOT_IN_SYNC_TOOLTIP], events
assert checks_started() == before + 1, "the newer sync was not checked"
assert len(dialogs()) == 1, events

# A stale answer starts no further check when nothing waits any more, when the collection closed,
# or while yet another sync runs; that sync's end checks instead.
for name, change in (
    ("No wait left", lambda col: aqt.gui_hooks.profile_will_close()),
    ("Closed before recheck", lambda col: setattr(col, "db", None)),
    ("Another sync running", lambda col: aqt.gui_hooks.sync_will_start()),
):
    col = waiting_profile_with_held_check(name)
    sync()
    database = col.db
    change(col)
    before = checks_started()
    release()
    assert checks_started() == before, f"{name}: a check started"
    assert dialogs() == [], events
    col.db = database
    if name == "Another sync running":
        aqt.gui_hooks.sync_did_finish()
        assert checks_started() == before + 1 and len(dialogs()) == 1, events

# A sync that ended while a check was out, before the profile was closed and opened again, makes the stale answer
# check nothing for the reopened profile: it waits for its own first sync.
col = waiting_profile_with_held_check("Reopened during check")
sync()
aqt.gui_hooks.profile_will_close()
aqt.gui_hooks.profile_did_open()
before = checks_started()
release()
assert checks_started() == before, "a check ran for the reopened profile before its own sync"
assert dialogs() == [], events
sync()
assert len(dialogs()) == 1, events

# The dialog shows once a session, also when it was first shown at once after a logout.
col = new_collection()
open_profile(col, "Logged out midway", logged_in=True)
answer["button"] = user_text.FIELDS_SKIP_BUTTON
aqt.mw.pm.sync_auth = lambda: None
events.clear()
dialog.ask_from_menu()
assert len(dialogs()) == 1, events
aqt.mw.pm.sync_auth = lambda: object()
events.clear()
sync()
assert dialogs() == [], events

# The same with an AnkiWeb answer from before the logout still out.
col = waiting_profile_with_held_check("Logged out with a check out")
aqt.mw.pm.sync_auth = lambda: None
events.clear()
dialog.ask_from_menu()
assert len(dialogs()) == 1, events
aqt.mw.pm.sync_auth = lambda: object()
release()
assert dialogs() == [], events

# After the menu's "not in step" tooltip, a later out-of-step sync shows no second one.
col = new_collection()
open_profile(col, "One tooltip", logged_in=True)
aqt.gui_hooks.profile_will_close()
ankiweb["in_sync"] = False
events.clear()
dialog.ask_from_menu()
assert events == ["sync", {"tooltip": user_text.FIELDS_NOT_IN_SYNC_TOOLTIP}], events
events.clear()
sync()
assert events == ["sync"], events
ankiweb["in_sync"] = True

# No Migaku note types at all.
col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
open_profile(col, "Empty", logged_in=False)
events.clear()
dialog.ask_from_menu()
assert events == [{"tooltip": user_text.FIELDS_NO_NOTE_TYPES_TOOLTIP}], events
col.close()

print("note_fields_dialog_test passed")
