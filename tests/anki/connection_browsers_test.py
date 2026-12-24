"""
Connects several browsers to the add-on over real WebSockets, and checks which one gets the requests, what happens when
one closes while a request runs, how a browser gets its name, that the choice outlives a restart of Anki, and that a
choice made while a browser connects does not freeze Anki.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/connection_browsers_test.py`.
"""

import asyncio
import faulthandler
import importlib
import json
import socket
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from aqt.qt import QCoreApplication, QObject
from aqt.taskman import TaskManager
from tornado.httpclient import HTTPRequest
from tornado.websocket import websocket_connect


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


app = QCoreApplication([])
# A lock taken twice would stop this test for good.
faulthandler.dump_traceback_later(120, exit=True)
saved_config = {}
CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
EDGE = CHROME + " Edg/159.0.0.0"
EXTENSION = "chrome-extension://lkhiljgmbeecmljiogckofcalncmfnfo"


class MainWindow(QObject):
    def weakref(self):
        return self


def start_anki():
    """
    Loads the connection as a new start of Anki does. The main window is a stand-in, the task manager is Anki's own: a
    task from another thread waits for the main thread, and a task from the main thread runs at once with all that wait.
    """
    for name in [name for name in sys.modules if name.split(".")[0] == "addon"]:
        del sys.modules[name]
    port = free_port()
    aqt.mw = MainWindow()
    aqt.mw.taskman = TaskManager(aqt.mw)
    addon = types.ModuleType("addon")
    addon.__path__ = [str(root / "src")]
    config = types.ModuleType("addon.config")
    config.get = saved_config.get
    config.set = lambda key, value, do_write=False: saved_config.__setitem__(key, value)
    sys.modules.update({"addon": addon, "addon.config": config})
    # The connection starts to listen when it is imported, and the add-on's own ports can belong to a running Anki.
    importlib.import_module("addon.util").PORTS = (port,)
    importlib.import_module("addon.migaku_connection")
    connection = aqt.mw.migaku_connection
    # The waiting time for a report needs Qt's own loop, and no test here waits that long.
    connection.card_creator_mode._start_timer = lambda ms, callback: None
    for _ in range(50):
        if connection.thread.actual_port is not None:
            break
        time.sleep(0.1)
    assert connection.thread.actual_port == port, connection.thread.actual_port
    return connection


def stop_anki(connection):
    connection.thread.loop.call_soon_threadsafe(connection.thread.loop.stop)


async def until(is_true, what):
    for _ in range(100):
        app.processEvents()
        if is_true():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"never happened: {what}")


class Extension:
    """
    The Migaku extension in one browser.
    """

    @classmethod
    async def connect(cls, connection, user_agent, uses_migaku_settings=None, name=None):
        self = cls()
        self.connection = connection
        before = len(names(connection))
        url = f"ws://127.0.0.1:{connection.thread.actual_port}/anki-connect"
        self.socket = await websocket_connect(HTTPRequest(url, headers={"User-Agent": user_agent, "Origin": EXTENSION}))
        await until(lambda: len(names(connection)) == before + 1, "the browser connects")
        if name:
            await self.send({"msg": "Migaku-Browser", "data": {"name": name}})
            await until(lambda: any(each.startswith(name) for each in names(connection)), f"the name {name}")
        if uses_migaku_settings is not None:
            await self.send({"msg": "Migaku-Card-Creator-Mode", "data": {"usesMigakuSettings": uses_migaku_settings}})
        return self

    async def send(self, message):
        await self.socket.write_message(json.dumps(message))

    async def next_message(self):
        return json.loads(await asyncio.wait_for(self.socket.read_message(), 5))

    async def answer(self, message, text):
        await self.send({"msg": "Migaku-Deliver-Syntax", "id": message["id"], "data": {"cardArray": [{"1": text}]}})

    async def close(self):
        before = len(names(self.connection))
        self.socket.close()
        await until(lambda: len(names(self.connection)) == before - 1, "the browser closes")


def names(connection):
    return [browser.name or "unnamed" for browser in connection.connected_browsers()[0]]


def choose(connection, position):
    connection.use_browser(connection.connected_browsers()[0][position])


def ask(connection):
    """
    Asks for syntax and returns the list its answers go to.
    """
    answers = []
    connection.request_syntax([{"1": "猫"}], "ja", on_done=answers.append, on_error=answers.append)
    return answers


async def closing_a_browser_fails_only_its_own_requests(connection):
    chrome = await Extension.connect(connection, CHROME, name="Chrome")
    edge = await Extension.connect(connection, EDGE)
    disconnected = []
    connection.disconnected.connect(lambda: disconnected.append(True))

    from_edge = ask(connection)
    await edge.next_message()
    choose(connection, 0)
    from_chrome = ask(connection)
    message = await chrome.next_message()

    await edge.close()
    await until(lambda: from_edge, "the request fails")
    assert from_edge == ["Browser Extension disconnected."], from_edge
    assert from_chrome == [] and connection.is_connected() and not disconnected

    await chrome.answer(message, "猫[ねこ]")
    await until(lambda: from_chrome, "the answer arrives")
    assert from_chrome == [[{"1": "猫[ねこ]"}]], from_chrome

    # The chosen one closes with a request running. The next request goes to the browser still open.
    edge = await Extension.connect(connection, EDGE)
    from_chrome = ask(connection)
    await chrome.next_message()
    await chrome.close()
    await until(lambda: from_chrome, "the request fails")
    assert from_chrome == ["Browser Extension disconnected."], from_chrome
    ask(connection)
    await edge.next_message()

    # The chosen one comes back and is used again.
    chrome = await Extension.connect(connection, CHROME, name="Chrome")
    ask(connection)
    await chrome.next_message()

    await chrome.close()
    assert not disconnected
    await edge.close()
    app.processEvents()
    assert disconnected == [True] and not connection.is_connected()


async def an_answer_arrives_after_another_browser_was_chosen(connection):
    chrome = await Extension.connect(connection, CHROME, name="Chrome")
    edge = await Extension.connect(connection, EDGE)
    choose(connection, 1)
    answers = ask(connection)
    message = await edge.next_message()
    choose(connection, 0)
    await edge.answer(message, "late")
    await until(lambda: answers, "the late answer arrives")
    assert answers == [[{"1": "late"}]], answers
    await edge.close()
    await chrome.close()


async def card_creator_mode_follows_the_browser_in_use(connection):
    chrome = await Extension.connect(connection, CHROME, uses_migaku_settings=True)
    await until(connection.card_creator_uses_migaku_settings, "Chrome's report counts")
    choose(connection, 0)
    edge = await Extension.connect(connection, EDGE, uses_migaku_settings=False)
    await until(lambda: "old" in connection.card_creator_mode._modes.values(), "Edge reports")
    assert connection.card_creator_uses_migaku_settings()
    choose(connection, 1)
    assert not connection.card_creator_uses_migaku_settings()
    await edge.close()
    await until(connection.card_creator_uses_migaku_settings, "Chrome takes over with its mode")
    await chrome.close()


async def each_browser_can_show_itself(connection):
    first = await Extension.connect(connection, CHROME)
    second = await Extension.connect(connection, CHROME)
    assert names(connection) == ["unnamed", "unnamed"]
    choose(connection, 0)
    connection.show_browser(connection.connected_browsers()[0][1])
    assert await second.next_message() == {"msg": "Migaku-Open"}
    ask(connection)
    assert (await first.next_message())["msg"] == "Migaku-Syntax"
    await second.close()
    await first.close()


async def a_choice_while_a_browser_connects_does_not_freeze(connection):
    first = await Extension.connect(connection, EDGE)
    url = f"ws://127.0.0.1:{connection.thread.actual_port}/anki-connect"
    second = await websocket_connect(HTTPRequest(url, headers={"User-Agent": CHROME, "Origin": EXTENSION}))
    while len(names(connection)) < 2:
        await asyncio.sleep(0.05)
    # What the second one's connecting queued for the main thread is still waiting there.
    await asyncio.sleep(0.2)
    choose(connection, 0)
    assert saved_config["browser"] == "Edge"
    second.close()
    await until(lambda: len(names(connection)) == 1, "the second browser closes")
    await first.close()


async def every_change_is_told(connection):
    told = []
    connection.browsers_changed.connect(lambda: told.append(names(connection)))
    brave = await Extension.connect(connection, CHROME)
    await until(lambda: told == [["unnamed"]], "connecting is told")
    await brave.send({"msg": "Migaku-Browser", "data": {"name": "Brave"}})
    await until(lambda: told[1:] == [["Brave"]], "the name is told")
    await brave.close()
    await until(lambda: told[2:] == [[]], "closing is told")


async def a_name_that_arrives_later_is_saved(connection):
    brave = await Extension.connect(connection, CHROME)
    choose(connection, 0)
    assert saved_config["browser"] == ""
    await brave.send({"msg": "Migaku-Browser", "data": {"name": "Brave"}})
    await until(lambda: saved_config["browser"] == "Brave", "the name is saved")
    await brave.close()


async def a_failing_callback_does_not_stop_the_other_requests(connection):
    edge = await Extension.connect(connection, EDGE)

    def fails(reason):
        raise RuntimeError(reason)

    connection.request_syntax([], "ja", on_error=fails)
    timed_out = []
    connection.request_syntax([], "ja", on_error=timed_out.append, timeout=1)
    await edge.next_message()
    await edge.next_message()
    await edge.close()
    await until(lambda: timed_out, "the second request is answered")


async def choose_the_first_of_two(connection):
    first = await Extension.connect(connection, CHROME, name="Brave")
    second = await Extension.connect(connection, CHROME, name="Chrome")
    choose(connection, 0)
    await second.close()
    await first.close()


async def the_choice_is_still_there(connection):
    brave = await Extension.connect(connection, CHROME, name="Brave")
    chrome = await Extension.connect(connection, CHROME, name="Chrome")
    ask(connection)
    assert (await brave.next_message())["msg"] == "Migaku-Syntax"
    await chrome.close()
    await brave.close()


for run in (
    (closing_a_browser_fails_only_its_own_requests,),
    (an_answer_arrives_after_another_browser_was_chosen,),
    (card_creator_mode_follows_the_browser_in_use,),
    (each_browser_can_show_itself,),
    (a_choice_while_a_browser_connects_does_not_freeze,),
    (every_change_is_told,),
    (a_name_that_arrives_later_is_saved,),
    (a_failing_callback_does_not_stop_the_other_requests,),
    (choose_the_first_of_two, the_choice_is_still_there),
):
    saved_config.clear()
    for part in run:
        connection = start_anki()
        asyncio.run(part(connection))
        stop_anki(connection)
print("connection_browsers_test passed")
