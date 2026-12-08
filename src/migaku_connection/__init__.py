import asyncio
import logging
import os
import tornado
from pathlib import Path

import aqt
import anki.buildinfo
from aqt.qt import *

from ..util import DEFAULT_PORT

from .migaku_connector import MigakuConnector
from . import request_guard
from .server_thread import MigakuServerThread
from .card_creator import CardCreator
from .card_receiver import CardReceiver
from .program_manager import ProgramManager
from .review_data_handlers import DecksHandler, ReviewedCardsHandler
from .add_note_handler import AddNoteHandler
from .existing_notes_handlers import FindNotesHandler, FillNoteHandler
from . import fill_deck_messages
from .extension_refusal import ExtensionRefusal
from . import sync_status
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


def with_connector_msg_callback(reply):
    """
    Makes a method a request to the extension, answered by the message named `reply` with the request's id.
    """
    return lambda func: _request(func, reply)


def _request(func, reply):
    def decorated(self, *args, **kwargs):
        self.connector_lock.lock()

        msg_id = self._get_msg_id()

        msg_handler = self.MessageHandler(
            reply=reply,
            on_done=kwargs.get("on_done"),
            on_error=kwargs.get("on_error"),
            on_timeout=kwargs.get("on_timeout"),
            callback_on_main_thread=kwargs.get("callback_on_main_thread", False),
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
            reply,
            on_done=None,
            on_error=None,
            on_timeout=None,
            callback_on_main_thread=False,
        ):
            self.reply = reply
            self.on_done = on_done
            self.on_error = on_error
            self.on_timeout = on_timeout
            self.callback_on_main_thread = callback_on_main_thread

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
    disconnected = pyqtSignal()
    # Whether this user may fill decks, emitted when the extension says so and when the extension goes away.
    fill_deck_changed = pyqtSignal(bool)

    handlers = [
        ("/anki-connect", MigakuConnector),
        ("/create", CardCreator),
        ("/receive", CardReceiver),
        ("/srs-check", SrsCheckHandler),
        ("/srs-import-info", SrsImportInfoHandler),
        ("/srs-sample-card", SrsSampleCardHandler),
        ("/srs-import", SrsImportHandler),
        ("/anki-decks", DecksHandler),
        ("/anki-reviewed-cards", ReviewedCardsHandler),
        ("/anki-add-note", AddNoteHandler),
        ("/anki-find-notes", FindNotesHandler),
        ("/anki-fill-note", FillNoteHandler),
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
        self.connector = None

        self.msg_id = 0
        self.msg_handlers = {}
        # How many notes one Fill Deck run may fill, as the extension sends it, or None while the user may not.
        self.fill_deck_max_notes = None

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

    def _get_msg_id(self):
        self.msg_id += 1
        return self.msg_id

    def _set_connector(self, connector):
        self.connector_lock.lock()
        self.connector = connector
        logger.info("Browser extension WebSocket connected")
        self.connected.emit()
        self.connector_lock.unlock()

    def _unset_connector(self, connector):
        self.connector_lock.lock()
        if self.connector == connector:
            self.connector = None
            logger.info("Browser extension WebSocket disconnected")
            for msg_handler in self.msg_handlers.values():
                msg_handler.error("Browser Extension disconnected.")
            # Each request has had its answer, so its timeout must not answer it a second time.
            self.msg_handlers.clear()
            self.fill_deck_max_notes = None
            self.disconnected.emit()
            self.fill_deck_changed.emit(False)
        self.connector_lock.unlock()

    def _msg_request_timed_out(self, msg_id):
        self.connector_lock.lock()
        if msg_id in self.msg_handlers:
            msg_handler = self.msg_handlers[msg_id]
            del self.msg_handlers[msg_id]
            msg_handler.timeout("Request timed out.")
        self.connector_lock.unlock()

    def _recv_data(self, data):
        if data.get("msg") == "Migaku-Fill-Deck":
            self.fill_deck_max_notes = fill_deck_messages.max_notes(data.get("data"))
            self.fill_deck_changed.emit(self.fill_deck_max_notes is not None)
            return

        if "id" in data and "msg" in data:
            msg_id = data["id"]
            msg = data["msg"]

            if msg_id in self.msg_handlers:
                msg_handler = self.msg_handlers[msg_id]
                del self.msg_handlers[msg_id]

                if msg != msg_handler.reply:
                    # The handler is gone and its timeout with it, so a reply nobody reads would leave its caller
                    # waiting for good.
                    msg_handler.error(ExtensionRefusal("invalid_answer"))

                elif msg == "Migaku-Deliver-Syntax":
                    card_data = data.get("data", {}).get("cardArray")
                    msg_handler.done(card_data)

                elif msg == "Migaku-Deliver-Definitions":
                    card_data = data.get("data", {})
                    msg_handler.done(card_data)

                elif msg == "Migaku-Deliver-Fill-Notes":
                    results = fill_deck_messages.delivered_results(data)
                    if isinstance(results, ExtensionRefusal):
                        msg_handler.error(results)
                    else:
                        msg_handler.done(results)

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

    @with_connector_msg_callback("Migaku-Deliver-Syntax")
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

    @with_connector_msg_callback("Migaku-Deliver-Definitions")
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

    @with_connector_msg_callback("Migaku-Deliver-Fill-Notes")
    def request_fill_notes(self, notes, lang_code, msg_id=None):
        """
        Asks the extension to generate the given kinds of content for each note, answered with Migaku-Deliver-Fill-Notes.
        """
        self.connector.send_data(
            {
                "msg": "Migaku-Fill-Notes",
                "id": msg_id,
                "data": {"languageCode": lang_code.split("_")[0], "notes": notes},
            }
        )


aqt.mw.migaku_connection = MigakuConnection(aqt.mw)


class ConnectionStatusLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        aqt.mw.migaku_connection.connected.connect(self.set_connected)
        aqt.mw.migaku_connection.disconnected.connect(self.set_disconnected)
        self.set_status(aqt.mw.migaku_connection.is_connected())

    def set_status(self, status):
        if status:
            self.set_connected()
        else:
            self.set_disconnected()

    def set_connected(self):
        self.setText("● Browser Extension Connected")
        self.setStyleSheet("color: green")

    def set_disconnected(self):
        self.setText("● Browser Extension Not Connected")
        self.setStyleSheet("color: red")
