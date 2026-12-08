"""
Loads the add-on's connection to the browser extension and Fill Deck's menu items, with Qt offscreen, and checks how
the extension's Fill Deck messages reach a pending request and the menus.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/fill_deck_connection_test.py`.
"""

import importlib
import os
import socket
import sys
import time
import types
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from aqt.qt import QAction, QApplication, QMenu, QMessageBox, QObject, QWidget


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


port = free_port()
app = QApplication([])

# The connection module builds its server for Anki's main window when it is imported, so the window is a stand-in.
aqt.mw = QObject()
aqt.mw.taskman = types.SimpleNamespace(run_on_main=lambda task: task())
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: port if key == "port" else default
config.set = lambda key, value, do_write=False: None
# Fill Deck adds its item to the add-on's Migaku menu, which needs the whole add-on loaded.
menu_module = types.ModuleType("addon.menu")
menu_module.menu = QMenu()
sys.modules.update({"addon": addon, "addon.config": config, "addon.menu": menu_module})
connection_module = importlib.import_module("addon.migaku_connection")
fill_deck = importlib.import_module("addon.fill_deck")
fill_deck_messages = importlib.import_module("addon.migaku_connection.fill_deck_messages")
extension_refusal = importlib.import_module("addon.migaku_connection.extension_refusal")

connection = aqt.mw.migaku_connection
for _ in range(50):
    if connection.thread.loop is not None:
        break
    time.sleep(0.1)


class Extension:
    def __init__(self):
        self.sent = []

    def send_data(self, data):
        self.sent.append(data)


def connect():
    extension = Extension()
    connection._set_connector(extension)
    return extension


def ask():
    """
    Sends one Fill Deck request and returns its id and what its caller hears back.
    """
    heard = []
    connection.request_fill_notes(
        [{"noteId": "1", "text": "猫", "kinds": ["definitions"]}],
        "zh_CN",
        on_done=lambda results: heard.append(("done", results)),
        on_error=lambda reason: heard.append(("error", reason)),
        timeout=60,
    )
    return connection.msg_id, heard


def test_request_names_the_language_without_its_region():
    extension = connect()
    msg_id, _ = ask()
    assert extension.sent[-1] == {
        "msg": "Migaku-Fill-Notes",
        "id": msg_id,
        "data": {"languageCode": "zh", "notes": [{"noteId": "1", "text": "猫", "kinds": ["definitions"]}]},
    }
    connection._unset_connector(extension)


def test_answers_reach_the_request():
    extension = connect()
    msg_id, heard = ask()
    connection._recv_data({"msg": "Migaku-Deliver-Fill-Notes", "id": msg_id, "data": {"results": [{"noteId": "1"}]}})
    assert heard == [("done", [{"noteId": "1"}])]

    msg_id, heard = ask()
    connection._recv_data({"msg": "Migaku-Deliver-Fill-Notes", "id": msg_id, "error": "not_allowed"})
    assert [kind for kind, _ in heard] == ["error"] and heard[0][1].code == "not_allowed"

    # A reply under another name, which no code reads, still ends the request.
    msg_id, heard = ask()
    connection._recv_data({"msg": "Migaku-Deliver-Syntax", "id": msg_id, "data": {}})
    assert [kind for kind, _ in heard] == ["error"] and heard[0][1].code == "invalid_answer"
    assert str(heard[0][1]) == "The browser extension could not answer this request."
    connection._unset_connector(extension)


def test_menu_items_show_only_while_the_extension_allows_fill_deck():
    fill_deck.setup()
    menu_item = menu_module.menu.actions()[-1]
    assert not menu_item.isVisible()

    extension = connect()
    connection._recv_data({"msg": "Migaku-Fill-Deck", "data": {"maxNotes": 50}})
    assert connection.fill_deck_max_notes == 50
    assert menu_item.isVisible()

    connection._recv_data({"msg": "Migaku-Fill-Deck", "data": None})
    assert connection.fill_deck_max_notes is None
    assert not menu_item.isVisible()

    connection._recv_data({"msg": "Migaku-Fill-Deck", "data": {"maxNotes": 50}})
    connection._unset_connector(extension)
    assert connection.fill_deck_max_notes is None
    assert not menu_item.isVisible()


class Browser(QWidget):
    """
    Anki's Browse window, with the Notes menu Fill Deck adds to and the cards the user selected.
    """

    def __init__(self, cards):
        super().__init__()
        self.cards = cards
        notes_menu = QMenu()
        manage = QAction("Manage Note Types", self)
        notes_menu.addAction(manage)
        self.form = types.SimpleNamespace(menu_Notes=notes_menu, actionManage_Note_Types=manage)

    def selected_cards(self):
        return [card.id for card in self.cards]


def test_browse_menu_item_shows_only_while_the_extension_allows_fill_deck():
    browser = Browser([])
    fill_deck._setup_browser_menu(browser)
    (menu_item,) = [action for action in browser.form.menu_Notes.actions() if action.text().startswith("Fill Deck")]
    assert not menu_item.isVisible()
    extension = connect()
    connection._recv_data({"msg": "Migaku-Fill-Deck", "data": {"maxNotes": 50}})
    assert menu_item.isVisible()
    connection._unset_connector(extension)
    assert not menu_item.isVisible()


def test_browse_opens_on_the_home_deck_of_a_card_in_a_filtered_deck():
    opened = []
    fill_deck.FillDeckDialog = lambda **picks: types.SimpleNamespace(exec=lambda: opened.append(picks))
    card = types.SimpleNamespace(id=1, did=99, odid=7, note_type=lambda: {"id": 5})
    aqt.mw.col = types.SimpleNamespace(get_card=lambda card_id: card)
    browser = Browser([card])
    fill_deck._open_from_browser(browser)
    assert opened == [{"deck_id": 7, "note_type_id": 5, "parent": browser}]


def test_a_refusal_shows_as_text_in_the_add_ons_older_dialogs():
    shown = []
    QMessageBox.exec = lambda box: shown.append(box.text()) or 0
    util = importlib.import_module("addon.util")
    util.show_critical(extension_refusal.ExtensionRefusal("invalid_answer"), parent=QWidget())
    assert shown == ["The browser extension could not answer this request."]


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
connection.thread.loop.call_soon_threadsafe(connection.thread.loop.stop)
print("fill_deck_connection_test passed")
