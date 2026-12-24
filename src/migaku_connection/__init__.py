import asyncio
import logging
import os
import tornado
from contextlib import contextmanager
from pathlib import Path

import aqt
import anki.buildinfo
from aqt.qt import *

from .. import user_text

from .migaku_connector import MigakuConnector
from . import request_guard
from .server_thread import MigakuServerThread
from .card_creator import CardCreator
from .card_receiver import CardReceiver
from .program_manager import ProgramManager
from .review_data_handlers import DecksHandler, NoteTypesHandler, ReviewDaysHandler, ReviewedCardsHandler
from .add_note_handler import AddNoteHandler
from .existing_notes_handlers import CardNotesHandler, FindNotesHandler, FillNoteHandler, OpenNotesHandler
from . import sync_status
from . import browsers
from . import card_creator_mode
from .srs_import import (
    SrsCheckHandler,
    SrsImportInfoHandler,
    SrsSampleCardHandler,
    SrsImportHandler,
)

from .. import config

# Set up logging for connection debugging
logger = logging.getLogger("migaku.connection")


def with_connector_silent(func):
    def decorated(self, *args, **kwargs):
        self.connector_lock.lock()

        if self.connector:
            func(self, *args, **kwargs)
        self.connector_lock.unlock()
        return True

    return decorated


def with_connector_msg_callback(func):
    def decorated(self, *args, **kwargs):
        self.connector_lock.lock()

        msg_id = self._get_msg_id()

        msg_handler = self.MessageHandler(
            on_done=kwargs.get("on_done"),
            on_error=kwargs.get("on_error"),
            on_timeout=kwargs.get("on_timeout"),
            callback_on_main_thread=kwargs.get("callback_on_main_thread", False),
            connector=self.connector,
        )

        self.msg_handlers[msg_id] = msg_handler

        timeout = kwargs.get("timeout", None)
        if timeout is not None:
            loop = self.thread.loop
            loop.call_soon_threadsafe(
                loop.call_later, timeout, self._msg_request_timed_out, msg_id
            )

        for strip_arg in [
            "on_done",
            "on_error",
            "on_timeout",
            "callback_on_main_thread",
            "timeout",
        ]:
            kwargs.pop(strip_arg, None)

        kwargs["msg_id"] = msg_id

        connected = self.connector is not None
        if connected:
            func(self, *args, **kwargs)
        else:
            # Answered below, so its timeout must find nothing left to answer a second time.
            del self.msg_handlers[msg_id]

        self.connector_lock.unlock()

        # The caller's error callback can open a message box, which would keep the lock and stall the server thread,
        # or take the lock again and deadlock, so it runs only once the lock is free.
        if not connected:
            msg_handler.error("Browser Extension is not connected.")

    return decorated


class MigakuConnection(QObject):
    class MessageHandler:
        def __init__(
            self,
            on_done=None,
            on_error=None,
            on_timeout=None,
            callback_on_main_thread=False,
            connector=None,
        ):
            self.on_done = on_done
            self.on_error = on_error
            self.on_timeout = on_timeout
            self.callback_on_main_thread = callback_on_main_thread
            # The browser the request goes to. When it closes, only its own requests fail.
            self.connector = connector

        def _call(self, func, *args, **kwargs):
            if func:
                if self.callback_on_main_thread:
                    aqt.mw.taskman.run_on_main(lambda: func(*args, **kwargs))
                else:
                    func(*args, **kwargs)

        def done(self, *args, **kwargs):
            self._call(self.on_done, *args, **kwargs)

        def error(self, *args, **kwargs):
            self._call(self.on_error, *args, **kwargs)

        def timeout(self, *args, **kwargs):
            if self.on_timeout:
                self._call(self.on_timeout, *args, **kwargs)
            else:
                self.error(*args, **kwargs)

    connected = pyqtSignal()
    # The last connected browser closed.
    disconnected = pyqtSignal()
    # A browser connected, closed or got its name.
    browsers_changed = pyqtSignal()

    handlers = [
        ("/anki-connect", MigakuConnector),
        ("/create", CardCreator),
        ("/receive", CardReceiver),
        ("/srs-check", SrsCheckHandler),
        ("/srs-import-info", SrsImportInfoHandler),
        ("/srs-sample-card", SrsSampleCardHandler),
        ("/srs-import", SrsImportHandler),
        ("/anki-decks", DecksHandler),
        ("/anki-note-types", NoteTypesHandler),
        ("/anki-reviewed-cards", ReviewedCardsHandler),
        ("/anki-review-days", ReviewDaysHandler),
        ("/anki-add-note", AddNoteHandler),
        ("/anki-card-notes", CardNotesHandler),
        ("/anki-find-notes", FindNotesHandler),
        ("/anki-fill-note", FillNoteHandler),
        ("/anki-open-notes", OpenNotesHandler),
    ]

    PROTOCOL_VERSION = 2

    def __init__(self, parent=None):
        super().__init__(parent)

        logger.info("Initializing Migaku connection...")

        try:
            logger.info("Setting up ffmpeg/ffprobe program managers...")
            self.ffmpeg = ProgramManager("ffmpeg", self)
            self.ffprobe = ProgramManager("ffprobe", self)
            os.environ["PATH"] += os.pathsep + str(Path(self.ffmpeg.program_path).parent)
            os.environ["PATH"] += os.pathsep + str(Path(self.ffprobe.program_path).parent)
            logger.info(f"ffmpeg path: {self.ffmpeg.program_path}")
            logger.info(f"ffprobe path: {self.ffprobe.program_path}")
        except Exception as e:
            logger.warning(f"Failed to set up ffmpeg/ffprobe: {type(e).__name__}: {e}", exc_info=True)

        sync_status.register_hooks()

        self.connector_lock = QMutex()
        self.browsers = browsers.Browsers(saved=config.get(browsers.CONFIG_KEY))

        self.msg_id = 0
        self.msg_handlers = {}

        self.card_creator_mode = card_creator_mode.CardCreatorMode(
            read=lambda: config.get(card_creator_mode.CONFIG_KEY),
            write=lambda mode: config.set(card_creator_mode.CONFIG_KEY, mode, do_write=True),
            start_timer=lambda ms, callback: QTimer.singleShot(ms, callback),
        )

        try:
            logger.info("Starting Tornado web server thread...")
            self.server = tornado.web.Application(
                self.handlers,
                connection=self,
                anki_version=anki.buildinfo.version,
                extra_browser_extension_ids=request_guard.extension_ids_from_config(
                    config.get(request_guard.CONFIG_KEY)
                ),
            )
            self.thread = MigakuServerThread(self.server)
            self.thread.start()
            logger.info("Web server thread started successfully")
        except Exception as e:
            logger.error(f"Failed to start web server: {type(e).__name__}: {e}", exc_info=True)
            raise

    @property
    def connector(self):
        """
        The connection of the browser requests go to, or None. Read while holding `connector_lock`.
        """
        browser = self.browsers.in_use()
        return browser and browser.connector

    def connected_browsers(self):
        """
        Every connected browser, and the one requests go to.
        """
        with self._locked():
            return self.browsers.connected(), self.browsers.in_use()

    def use_browser(self, browser) -> None:
        with self._locked():
            self.browsers.choose(browser.connector)
        self._follow_browser_in_use()

    def show_browser(self, browser) -> None:
        """
        Opens the Migaku dictionary in this browser, whichever one is in use.
        """
        browser.connector.send_data({"msg": "Migaku-Open"})

    @contextmanager
    def _locked(self):
        """
        Holds `connector_lock`. Nothing inside may call `run_on_main`: on the main thread it runs every waiting task at
        once, and one that needs this lock would freeze Anki.
        """
        self.connector_lock.lock()
        try:
            yield
        finally:
            self.connector_lock.unlock()

    def _follow_browser_in_use(self):
        """
        Tells the card creator mode which browser is in use, and keeps the user's choice in the config.
        """
        def follow():
            # Read when it runs, since the user can choose another browser while it waits for the main thread.
            with self._locked():
                connector = self.connector
                saved = self.browsers.saved
            self.card_creator_mode.on_browser_in_use(connector)
            if saved != config.get(browsers.CONFIG_KEY):
                config.set(browsers.CONFIG_KEY, saved, do_write=True)

        aqt.mw.taskman.run_on_main(follow)

    def _get_msg_id(self):
        self.msg_id += 1
        return self.msg_id

    def _set_connector(self, connector, name=None):
        with self._locked():
            self.browsers.add(connector, name)
            logger.info("Browser extension WebSocket connected")
        aqt.mw.taskman.run_on_main(lambda: self.card_creator_mode.on_connected(connector))
        self._follow_browser_in_use()
        self.connected.emit()
        self.browsers_changed.emit()

    def _unset_connector(self, connector):
        with self._locked():
            self.browsers.remove(connector)
            logger.info("Browser extension WebSocket disconnected")
            is_last = self.connector is None
            lost = [msg_id for msg_id, handler in self.msg_handlers.items() if handler.connector is connector]
        aqt.mw.taskman.run_on_main(lambda: self.card_creator_mode.on_disconnected(connector))
        self._follow_browser_in_use()
        if is_last:
            self.disconnected.emit()
        self.browsers_changed.emit()
        for msg_id in lost:
            # Taken out just before its answer, so its timeout does not answer it again. A callback that raises ends
            # this loop, and the requests left are then answered by their timeouts.
            self.msg_handlers.pop(msg_id).error("Browser Extension disconnected.")

    def _set_browser_name(self, connector, name):
        if name is None:
            return
        with self._locked():
            self.browsers.rename(connector, name)
        self._follow_browser_in_use()
        self.browsers_changed.emit()

    def _msg_request_timed_out(self, msg_id):
        self.connector_lock.lock()
        try:
            if msg_id in self.msg_handlers:
                msg_handler = self.msg_handlers[msg_id]
                del self.msg_handlers[msg_id]
                msg_handler.timeout("Request timed out.")
        finally:
            self.connector_lock.unlock()

    def _recv_data(self, data, connector=None):
        if data.get("msg") == browsers.MESSAGE:
            self._set_browser_name(connector, browsers.name_from_message(data.get("data")))
            return

        if data.get("msg") == card_creator_mode.MESSAGE:
            report = data.get("data")
            aqt.mw.taskman.run_on_main(lambda: self.card_creator_mode.on_report(connector, report))
            return

        if "id" in data and "msg" in data:
            msg_id = data["id"]
            msg = data["msg"]

            if msg_id in self.msg_handlers:
                msg_handler = self.msg_handlers[msg_id]
                del self.msg_handlers[msg_id]

                if msg == "Migaku-Deliver-Syntax":
                    card_data = data.get("data", {}).get("cardArray")
                    msg_handler.done(card_data)

                elif msg == "Migaku-Deliver-Definitions":
                    card_data = data.get("data", {})
                    msg_handler.done(card_data)

    def card_creator_uses_migaku_settings(self) -> bool:
        """
        Whether the extension in the browser Anki uses, or used last, follows Migaku's own Anki settings, so this
        add-on's settings for where and how its cards go do nothing. False before any extension reported, and for an
        older one.
        """
        return self.card_creator_mode.uses_migaku_settings()

    def is_connected(self) -> bool:
        self.connector_lock.lock()
        r = self.connector is not None
        self.connector_lock.unlock()
        return r

    @with_connector_silent
    def open_dict(self) -> None:
        self.connector.send_data({"msg": "Migaku-Open"})

    @with_connector_silent
    def search_dict(self, term: str) -> None:
        self.connector.send_data({"msg": "Migaku-Search", "data": {"term": term}})

    @with_connector_silent
    def set_sentence(self, sentence: str) -> None:
        self.connector.send_data(
            {"msg": "Migaku-Sentence", "data": {"sentence": sentence}}
        )

    @with_connector_silent
    def add_definition(self, definition: str) -> None:
        self.connector.send_data(
            {"msg": "Migaku-Definition", "data": {"definition": definition}}
        )

    @with_connector_silent
    def play_audio(self, lang_code: str, word: str) -> None:
        idx = lang_code.find("_")
        if idx >= 0:
            lang_code = lang_code[:idx]

        self.connector.send_data(
            {
                "msg": "Migaku-Play-Audio",
                "data": {
                    "languageCode": lang_code,
                    "text": word,
                },
                "id": -1,
            }
        )

    @with_connector_msg_callback
    def request_syntax(self, data, lang_code, alternate_reading=False, msg_id=None):
        idx = lang_code.find("_")
        if idx >= 0:
            lang_code = lang_code[:idx]

        self.connector.send_data(
            {
                "msg": "Migaku-Syntax",
                "id": msg_id,
                "data": {
                    "languageCode": lang_code,
                    "readingType": alternate_reading,
                    "cardArray": data,
                },
            }
        )

    @with_connector_msg_callback
    def request_definitions(
        self, cards, lang_code, alternate_reading=False, msg_id=None
    ):
        idx = lang_code.find("_")
        if idx >= 0:
            lang_code = lang_code[:idx]

        self.connector.send_data(
            {
                "msg": "Migaku-Request-Definitions",
                "data": {
                    "languageCode": lang_code,
                    "readingType": alternate_reading,
                    "cardIdWords": cards,
                    "syntax": True,
                },
                "id": msg_id,
            }
        )


aqt.mw.migaku_connection = MigakuConnection(aqt.mw)


class ConnectionStatusLabel(QLabel):
    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        aqt.mw.migaku_connection.connected.connect(self.set_connected)
        aqt.mw.migaku_connection.disconnected.connect(self.set_disconnected)
        self.set_status(aqt.mw.migaku_connection.is_connected())

    def set_status(self, status):
        if status:
            self.set_connected()
        else:
            self.set_disconnected()

    def set_connected(self):
        self.setText(user_text.EXTENSION_CONNECTED)
        self.setStyleSheet("color: green")

    def set_disconnected(self):
        self.setText(user_text.EXTENSION_NOT_CONNECTED)
        self.setStyleSheet("color: red")
