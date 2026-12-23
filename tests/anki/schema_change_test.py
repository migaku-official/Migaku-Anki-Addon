"""
Adds the new note type fields with `change_and_upload()` on one of two devices that share an AnkiWeb account, and
checks that no review is lost, whatever happens in between. Anki's own sync server, started here, stands in for AnkiWeb.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/schema_change_test.py`.
"""

import importlib
import os
import shutil
import sys
import tempfile
import time
import types
from concurrent.futures import Future
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import anki.lang

anki.lang.set_lang("en_US")

import aqt
import aqt.sync
from anki.collection import Collection
from anki.errors import Interrupted, NetworkError
from aqt.qt import QApplication, QWidget

import sync_server

root = Path(__file__).parents[2]
app = QApplication([])

addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.config": config})
schema_change = importlib.import_module("addon.schema_change")
note_type_mgr = importlib.import_module("addon.note_type_mgr")
Outcome = schema_change.Outcome
is_ankiweb_unchanged = schema_change.is_ankiweb_unchanged

NAMES = ("Migaku Japanese", "My Migaku copy")


class Device(sync_server.Device):
    def has_new_fields(self):
        return note_type_mgr.missing_fields(self.col, True) == {}


class Background:
    def with_progress(self, task, on_done=None, **_):
        future = Future()
        try:
            future.set_result(task())
        except Exception as error:
            future.set_exception(error)
        on_done(future)


def main_window(device):
    window = QWidget()
    window.col = device.col
    window.pm = types.SimpleNamespace(
        sync_auth=lambda: device.auth, set_host_number=lambda number: None, set_current_sync_url=lambda url: None,
        clear_sync_auth=lambda: None,
    )
    window.taskman = Background()
    window.media_syncer = types.SimpleNamespace(start=lambda: device.col.sync_media(device.auth))
    window.reset = lambda: None

    def reopen():
        device.col.reopen()
        aqt.gui_hooks.collection_did_temporarily_close(device.col)

    window.reopen = reopen
    return window


hooks = []
aqt.gui_hooks.sync_will_start.append(lambda: hooks.append("start"))
aqt.gui_hooks.sync_did_finish.append(lambda: hooks.append("finish"))
aqt.gui_hooks.collection_will_temporarily_close.append(lambda col: hooks.append("close"))
aqt.gui_hooks.collection_did_temporarily_close.append(lambda col: hooks.append("open"))


class Case:
    """
    Two devices in step, then one new review on the computer and two on the phone, which are on AnkiWeb.
    """

    def __init__(self):
        self.ankiweb = sync_server.AnkiWeb()
        self.computer, self.phone = Device(self.ankiweb), Device(self.ankiweb)
        for name in NAMES:
            self.add_note_type(name)
        self.computer.sync("upload")
        self.phone.sync("download")
        self.made = {self.computer.review(), self.phone.review(), self.phone.review()}
        self.phone.sync()

    def add_note_type(self, name):
        models = self.computer.col.models
        note_type = models.new(name)
        for field in ("Sentence", "Target Word", "Is Vocabulary Card", "Is Audio Card"):
            models.add_field(note_type, models.new_field(field))
        template = models.new_template("Standard")
        template["qfmt"] = "{{Sentence}}"
        template["afmt"] = "{{FrontSide}}"
        models.add_template(note_type, template)
        models.add_dict(note_type)
        for number in range(6):
            note = self.computer.col.new_note(models.by_name(name))
            note["Sentence"] = f"{name} {number}"
            self.computer.col.add_note(note, 1)

    def add_fields(self, after_change=lambda: None, after_check=lambda: None):
        agreed = note_type_mgr.missing_fields(self.computer.col, True)

        def change(col):
            note_type_mgr.add_fields(col, agreed)
            after_change()

        def check(auth, synced):
            unchanged = is_ankiweb_unchanged(auth, synced)
            after_check()
            return unchanged

        schema_change.is_ankiweb_unchanged = check
        aqt.mw = main_window(self.computer)
        hooks.clear()
        answers = []
        schema_change.change_and_upload(change, lambda *answer: answers.append(answer))
        # Everything that waits while the collection is busy gets exactly one end
        assert hooks == ["start", "close", "open", "finish"], hooks
        leftover = [name for name in os.listdir(os.path.dirname(self.computer.col.path)) if name.startswith(schema_change.COPY_FOLDER)]
        assert leftover == [], leftover
        [answer] = answers
        return answer

    def end(self, fields=True):
        for name, device in (("computer", self.computer), ("phone", self.phone)):
            assert device.reviews() == self.made, f"{name}: {len(device.reviews())} of {len(self.made)} reviews"
            assert device.has_new_fields() is fields, (name, device.col.db.first("select scm, mod, usn, ls from col"))
        for device in (self.computer, self.phone):
            device.col.close()
        self.ankiweb.stop()


# Reviews on AnkiWeb and on this computer all survive, on both note types. The other device has to download.
case = Case()
assert case.add_fields() == (Outcome.DONE, "")
# The new card design, which follows the fields, needs no full sync
note_type_mgr.update_all_installed()
assert case.computer.sync() is False
assert case.phone.sync("download") is True
case.end()

# The phone syncs once more after the fields were added and before the upload: its review stays, and no field is added.
case = Case()


def phone_syncs():
    case.made.add(case.phone.review())
    case.phone.sync()


assert case.add_fields(after_change=phone_syncs) == (Outcome.COLLECTION_CHANGED, "")
assert not case.computer.has_new_fields()
assert case.computer.sync() is False and case.phone.sync() is False
# And the next try adds them
assert case.add_fields() == (Outcome.DONE, "")
assert case.phone.sync("download") is True
case.end()

# Offline: nothing changes, and Anki's message is passed on.
case = Case()
case.ankiweb.stop()
outcome, error = case.add_fields()
assert outcome is Outcome.NOT_SYNCED and error, (outcome, error)
assert not case.computer.col.schema_changed()
case.ankiweb.start()
case.computer.sync()
case.phone.sync()
case.end(fields=False)

# A cancelled sync: nothing changes, and there is no error to show.
case = Case()
real_sync = case.computer.col.sync_collection


def cancelled(auth, media):
    raise Interrupted("cancelled", None, None, None)


case.computer.col.sync_collection = cancelled
assert case.add_fields() == (Outcome.NOT_SYNCED, "")
case.computer.col.sync_collection = real_sync
assert not case.computer.col.schema_changed()
case.computer.sync()
case.phone.sync()
case.end(fields=False)

# Anki already needs a full sync, for something the user changed: nothing is added, and Anki's own question decides.
case = Case()
case.computer.sync()
# Anki tells two copies apart by milliseconds
time.sleep(0.01)
basic = case.computer.col.models.by_name("Basic")
case.computer.col.models.add_field(basic, case.computer.col.models.new_field("Mine"))
case.computer.col.models.update_dict(basic)
assert case.add_fields() == (Outcome.FULL_SYNC_PENDING, "")
assert case.computer.sync("upload") is True
assert case.phone.sync("download") is True
case.end(fields=False)

# AnkiWeb can't be reached for the check, or the upload fails: nothing changes. Both devices study on, and a normal sync
# brings their reviews together.
for step, stopped in (("after_change", Outcome.NOT_SYNCED), ("after_check", Outcome.UPLOAD_UNCONFIRMED)):
    case = Case()
    outcome, error = case.add_fields(**{step: case.ankiweb.stop})
    assert outcome is stopped and error, (step, outcome, error)
    assert not case.computer.has_new_fields() and not case.computer.col.schema_changed(), step
    case.made |= {case.computer.review(), case.phone.review()}
    case.ankiweb.start()
    for device in (case.phone, case.computer, case.phone):
        assert device.sync() is False, step
    assert case.add_fields() == (Outcome.DONE, "")
    assert case.phone.sync("download") is True
    case.end()

upload = schema_change.upload
replace = os.replace


def upload_without_an_answer(col, auth):
    upload(col, auth)
    raise NetworkError("no answer", None, None, None)


def upload_cancelled_too_late(col, auth):
    upload(col, auth)
    raise Interrupted("cancelled", None, None, None)


def replace_refused(source, target):
    raise PermissionError("in use")


# AnkiWeb has the copy, but this computer got no answer or could not put the copy in place. The phone gets the fields
# and studies. Syncing before the next review and choosing Download, as the message says, keeps everything.
for name, function, message in (
    ("upload", upload_without_an_answer, "no answer"),
    ("upload", upload_cancelled_too_late, ""),
    ("replace", replace_refused, "in use"),
):
    case = Case()
    setattr(schema_change if name == "upload" else os, name, function)
    try:
        assert case.add_fields() == (Outcome.UPLOAD_UNCONFIRMED, message)
    finally:
        schema_change.upload, os.replace = upload, replace
    assert case.phone.sync("download") is True
    case.made.add(case.phone.review())
    case.phone.sync()
    assert case.computer.sync("download") is True
    case.end()

# Anki closes in the middle, before or after AnkiWeb has the copy. The collection on disk is the one from before, and
# the next start finds the unfinished run once.
for landed in (False, True):
    case = Case()
    at_the_crash = os.path.join(tempfile.mkdtemp(), "profile")

    def crash(col, auth):
        if landed:
            upload(col, auth)
        shutil.copytree(os.path.dirname(case.computer.col.path), at_the_crash)
        raise Interrupted("closed", None, None, None)

    schema_change.upload = crash
    case.add_fields()
    schema_change.upload = upload
    assert schema_change.clear_unfinished(case.computer.col) is False
    case.computer.col.close()
    case.computer.col = Collection(os.path.join(at_the_crash, "collection.anki2"))
    assert case.computer.reviews() == case.made and not case.computer.has_new_fields()
    assert schema_change.clear_unfinished(case.computer.col) is True
    assert schema_change.clear_unfinished(case.computer.col) is False
    assert case.computer.sync("download") is landed
    assert case.phone.sync("download") is landed
    case.end(fields=landed)


# While the copy is changed and uploaded, the collection is closed and refuses a new card, so none can get lost.
def add_card():
    models = case.computer.col.models
    note = case.computer.col.new_note(models.by_name("Basic"))
    note["Front"] = "sent by the extension"
    case.computer.col.add_note(note, 1)


def card_is_refused():
    try:
        add_card()
    except Exception:
        refused.append(True)


for step in ("after_change", "after_check"):
    case = Case()
    refused = []
    assert case.add_fields(**{step: card_is_refused}) == (Outcome.DONE, "")
    assert refused == [True], step
    assert case.computer.col.note_count() == len(NAMES) * 6
    assert case.phone.sync("download") is True
    case.end()

# A card that arrives right after the sync stays, and the next try adds the fields.
case = Case()
real_sync = case.computer.col.sync_collection


def card_after_sync(auth, media):
    output = real_sync(auth, media)
    # Anki tells two copies apart by milliseconds. Within the same one, the card is part of the copy that is uploaded.
    time.sleep(0.01)
    add_card()
    return output


case.computer.col.sync_collection = card_after_sync
assert case.add_fields() == (Outcome.COLLECTION_CHANGED, "")
case.computer.col.sync_collection = real_sync
assert case.add_fields() == (Outcome.DONE, "")
assert case.computer.col.note_count() == len(NAMES) * 6 + 1
assert case.phone.sync("download") is True
case.end()

# Closing the collection stops a media sync. It starts again afterwards, and every file arrives.
case = Case()
for number in range(300):
    case.computer.col.media.write_data(f"{number}.txt", os.urandom(20000))
case.computer.col.sync_media(case.computer.auth)
assert case.computer.col.media_sync_status().active
assert case.add_fields() == (Outcome.DONE, "")
while case.computer.col.media_sync_status().active:
    time.sleep(0.05)
assert case.phone.sync("download") is True
case.phone.col.sync_media(case.phone.auth)
while case.phone.col.media_sync_status().active:
    time.sleep(0.05)
assert len(os.listdir(case.phone.col.media.dir())) == 300
case.end()

# The upload is the next thing after the check, so another device has no time to sync in between.
case = Case()
order = []
schema_change.upload = lambda *arguments: (order.append("upload"), upload(*arguments))
assert case.add_fields(after_check=lambda: order.append("check")) == (Outcome.DONE, "")
schema_change.upload = upload
assert order == ["check", "upload"], order
assert case.phone.sync("download") is True
case.end()

# A collection that is a link to a file elsewhere stays one, and the file keeps its permissions.
case = Case()
linked = case.computer.col.path
target = os.path.join(tempfile.mkdtemp(), "elsewhere.anki2")
case.computer.col.close()
shutil.move(linked, target)
os.symlink(target, linked)
os.chmod(target, 0o600)
mode = os.stat(target).st_mode
case.computer.col.reopen()
assert case.add_fields() == (Outcome.DONE, "")
assert os.path.islink(linked) and os.stat(target).st_mode == mode, oct(os.stat(target).st_mode)
leftover = os.path.join(os.path.dirname(target), f"{schema_change.COPY_FOLDER}left")
os.mkdir(leftover)
shutil.copy(target, os.path.join(leftover, schema_change.COPY_NAME))
assert schema_change.clear_unfinished(case.computer.col) is True and not os.path.exists(leftover)
assert case.phone.sync("download") is True
case.end()

# The sync before the change brings a new name for a note type, and for a field that is now called like a new one.
case = Case()
models = case.phone.col.models
renamed = models.by_name("My Migaku copy")
renamed["name"] = "My renamed copy"
renamed["flds"][0]["name"] = "source"
models.update_dict(renamed)
case.phone.sync()
assert case.add_fields() == (Outcome.DONE, "")
names = [field["name"] for field in case.computer.col.models.by_name("My renamed copy")["flds"]]
assert names[0] == "source" and names[4:] == ["Frequency", "Frequency Rank"], names
assert case.phone.sync("download") is True
case.end()

# A second computer that gets the add-on later downloads the fields, and has nothing left to add.
case = Case()
assert case.add_fields() == (Outcome.DONE, "")
second = Device(case.ankiweb)
assert second.sync("download") is True and second.has_new_fields()
second.col.close()
assert case.phone.sync("download") is True
case.end()


# An error in the change itself is raised after the sync is over, so the add-on answers again.
def broken(col):
    raise ValueError("broken")


case = Case()
aqt.mw = main_window(case.computer)
answers = []
hooks.clear()
try:
    schema_change.change_and_upload(broken, lambda *answer: answers.append(answer))
except ValueError:
    pass
else:
    raise AssertionError("the error was not raised")
assert hooks == ["start", "close", "open", "finish"] and answers == [], (hooks, answers)
case.phone.sync()
case.end(fields=False)

print("schema_change_test passed")
