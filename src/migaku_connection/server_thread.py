import asyncio
import logging

import aqt
import tornado.ioloop
from aqt.qt import QThread

from ..user_text import PORTS_TAKEN_TEXT, PORTS_TAKEN_TITLE
from ..util import PORTS
from .request_guard import LISTEN_ADDRESS

logger = logging.getLogger("migaku.connection")


class MigakuServerThread(QThread):
    def __init__(self, server, parent=None):
        super().__init__(parent)

        self.server = server
        self.loop = None
        self.actual_port = None  # Store the port that was successfully bound
        self.http_server = None

    def run(self):
        logger.info("Web server thread starting...")
        try:
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
        except Exception as e:
            logger.error(f"Failed to initialize event loop: {type(e).__name__}: {e}", exc_info=True)
            return

        if not self.listen_on_first_free_port():
            aqt.mw.taskman.run_on_main(
                lambda: aqt.utils.showWarning(PORTS_TAKEN_TEXT, title=PORTS_TAKEN_TITLE, parent=aqt.mw)
            )
            return

        logger.info("Starting Tornado IOLoop...")
        tornado.ioloop.IOLoop.instance().start()

    def listen_on_first_free_port(self):
        """
        Listens on the first of the ports that this computer lets us use, and returns whether there was one.
        """
        for port in PORTS:
            try:
                self.http_server = self.server.listen(port, address=LISTEN_ADDRESS)
            except OSError as e:
                logger.warning(f"Port {port} is not available: {e}")
                continue
            self.actual_port = port
            logger.info(f"Migaku server started successfully on port {port}")
            return True
        logger.error(f"Failed to start Migaku server: none of the ports {PORTS} is available")
        return False
