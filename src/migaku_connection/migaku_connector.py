import json
import logging
import tornado.ioloop
import tornado.websocket

from . import browsers
from .migaku_http_handler import refuse_unless_allowed

logger = logging.getLogger("migaku.connection.websocket")


class MigakuConnector(tornado.websocket.WebSocketHandler):
    # Prints every message in full to Anki's console, base64 audio included, so it is for development only.
    DEBUG = False

    def open(self):
        self.io_loop = tornado.ioloop.IOLoop.current()
        self.connection = self.application.settings["connection"]
        logger.info(f"WebSocket connection opened from {self.request.remote_ip}")
        name = browsers.name_from_user_agent(self.request.headers.get("User-Agent", ""))
        self.connection._set_connector(self, name)

    def on_close(self):
        logger.info("WebSocket connection closed")
        self.connection._unset_connector(self)

    def prepare(self):
        refuse_unless_allowed(self)

    def check_origin(self, origin):
        # prepare() has already refused other origins, and Tornado's own check would refuse the extension's.
        return True

    def on_message(self, message):
        try:
            data = json.loads(message)
            if self.DEBUG:
                print("<<<", data)
            logger.debug(f"Received message: {data.get('msg', 'unknown')}")
            self.connection._recv_data(data, self)
        except json.JSONDecodeError as e:
            logger.error(f"Failed to decode WebSocket message: {e}")
        except Exception as e:
            logger.error(f"Error processing WebSocket message: {e}", exc_info=True)

    def send_data(self, data):
        """
        Queues a message for the extension and returns without waiting for it to be written.
        Safe to call from any thread: Tornado is not thread-safe, so the write runs on the server's loop.
        A message sent after the socket closed is dropped with a warning; pending requests fail through on_close.
        """
        if self.DEBUG:
            print(">>>", data)
        message = json.dumps(data, ensure_ascii=False)
        self.io_loop.add_callback(self._write, message)

    async def _write(self, message):
        try:
            await self.write_message(message)
        except tornado.websocket.WebSocketClosedError:
            logger.warning("Dropped a message to the extension: WebSocket is closed")
