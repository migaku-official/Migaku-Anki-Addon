"""
Runs Reset Card Ease on one of two devices that share an AnkiWeb account, and checks that every review keeps its place
in the history and its card's interval, whichever device synced first.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/ease_reset_test.py`.
"""

import importlib
import os
import sys
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from aqt.qt import QApplication, QEvent, QIcon, QKeyEvent, QMessageBox, Qt, QTimer, QWidget

import sync_server

root = Path(__file__).parents[2]
app = QApplication([])

# Load the menu item without the menu's own __init__ and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
menu = types.ModuleType("addon.menu")
menu.__path__ = [str(root / "src" / "menu")]
config = types.ModuleType("addon.config")
settings = {}
config.get = lambda key, default=None: settings.get(key, default)
sys.modules.update({"addon": addon, "addon.menu": menu, "addon.config": config})
aqt.mw = QWidget()
importlib.import_module("addon.util").default_icon = QIcon
ease_reset = importlib.import_module("addon.menu.ease_reset")

windows = []


def answer_with(press):
    def exec_box(box):
        windows.append(box)
        QTimer.singleShot(0, lambda: press(box))
        return exec_dialog(box)

    QMessageBox.exec = exec_box


def confirm(box):
    [button] = [button for button in box.buttons() if button.text() == "Reset Card Ease"]
    button.click()


exec_dialog = QMessageBox.exec
answer_with(confirm)

STUDIED = "select id, due, ivl, reps from cards where type != 0 order by id"


def reset_ease_on(device, logged_in=True):
    aqt.mw = QWidget()
    aqt.mw.col = device.col
    aqt.mw.pm = types.SimpleNamespace(sync_auth=lambda: device.auth if logged_in else None)
    done = []
    aqt.mw.on_sync_button_clicked = lambda: (done.append("sync"), device.sync())
    aqt.mw.reset = lambda: done.append("reset")
    ease_reset.reset_ease()
    return done


def two_devices():
    ankiweb = sync_server.AnkiWeb()
    computer, phone = sync_server.Device(ankiweb), sync_server.Device(ankiweb)
    basic = computer.col.models.by_name("Basic")
    for number in range(4):
        note = computer.col.new_note(basic)
        note["Front"] = str(number)
        computer.col.add_note(note, 1)
    # Two cards that are due for review with an old ease, and two new ones
    old = computer.col.db.list("select id from cards order by id limit 2")
    computer.col.sched.set_due_date(old, "0")
    computer.col.db.execute("update cards set factor = 1300, ivl = 10 where type = 2")
    computer.sync("upload")
    phone.sync("download")
    computer.sync()
    # Card times are whole seconds, and a review has to be later than the card's last change
    time.sleep(1.1)
    return ankiweb, computer, phone, old


def ease(device):
    return device.col.db.list("select factor from cards where type != 0 order by id")


for phone_synced in (True, False):
    ankiweb, computer, phone, old = two_devices()
    review = phone.review()
    reviewed = phone.col.db.scalar("select cid from revlog where id = ?", review)
    interval = phone.col.get_card(reviewed).ivl
    assert reviewed in old and interval > 10, (reviewed, interval)
    if phone_synced:
        phone.sync()
    time.sleep(1.1)

    # Neither the sync that reset_ease() starts nor a later one is a full sync: sync() raises when Anki asks for one.
    # The reset loads the card under review again, before a sync that may not start.
    assert reset_ease_on(computer) == ["reset", "sync"]
    phone.sync()
    computer.sync()
    for device in (computer, phone):
        assert review in device.reviews(), phone_synced
        assert device.col.get_card(reviewed).ivl == interval, (phone_synced, device.col.get_card(reviewed).ivl)
        [other] = [card for card in old if card != reviewed]
        assert device.col.get_card(other).factor == 2500, phone_synced
        assert device.col.db.list("select distinct factor from cards where type = 0") == [0]
    assert computer.col.db.all(STUDIED) == phone.col.db.all(STUDIED)
    computer.col.close()
    phone.col.close()
    ankiweb.stop()

# With both in step, every studied card gets the ease on both. Without a login nothing syncs until the user logs in.
ankiweb, computer, phone, old = two_devices()


def press_key(key):
    def press(box):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            app.sendEvent(box.focusWidget() or box, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

    return press


# Cancel, Esc and closing the window change nothing and start no sync.
before = computer.col.db.first("select mod, usn from col"), computer.col.db.all("select * from cards")
for press in (lambda box: box.defaultButton().click(), press_key(Qt.Key.Key_Escape), lambda box: box.close()):
    answer_with(press)
    assert reset_ease_on(computer) == []
    assert windows[-1].defaultButton().text() == "Cancel"
    assert before == (computer.col.db.first("select mod, usn from col"), computer.col.db.all("select * from cards"))

# The question names the ease that the cards get.
assert "250%" in windows[-1].text(), windows[-1].text()
answer_with(confirm)
settings["maintain_ease_factor"] = 2.35
reset_ease_on(computer, logged_in=False)
assert "235%" in windows[-1].text() and ease(computer) == [2350, 2350], windows[-1].text()
settings.clear()
assert reset_ease_on(computer, logged_in=False) == ["reset"]
assert ease(computer) == [2500, 2500] and ease(phone) == [1300, 1300]
computer.sync()
phone.sync()
assert ease(phone) == [2500, 2500], ease(phone)
computer.col.close()
phone.col.close()
ankiweb.stop()

print("ease_reset_test passed")
