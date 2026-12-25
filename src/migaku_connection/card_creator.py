import json

from .handle_files import handle_files
from .migaku_http_handler import MigakuHTTPHandler


class CardCreator(MigakuHTTPHandler):
    """
    Takes the definitions the browser extension sends back for the words the add-on asked about, with their files.
    """

    def post(self):
        if not self.check_version():
            self.finish("Card could not be created: Version mismatch")
            return

        msg_id = self.get_body_argument("id", default=None)
        if not msg_id is None:
            try:
                msg_id = int(msg_id)
            except ValueError:
                msg_id = None

        definitions = self.get_body_argument("Migaku-Deliver-Definitions", default=None)
        if definitions and not msg_id is None:
            self.handle_definitions(msg_id, definitions)
            return

        self.finish("Invalid request.")

    def handle_definitions(self, msg_id, definition_data):
        definitions = json.loads(definition_data)
        handle_files(self.request.files)
        self.connection._recv_data(
            {"id": msg_id, "msg": "Migaku-Deliver-Definitions", "data": definitions}
        )
        self.finish("Received definitions from card creator.")
