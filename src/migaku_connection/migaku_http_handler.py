import tornado.web

from .. import config
from .request_guard import is_allowed_request


class MigakuHTTPHandler(tornado.web.RequestHandler):
    def set_default_headers(self):
        origin = self.request.headers.get("Origin")
        if origin is not None and is_allowed(self.request):
            self.set_header("Access-Control-Allow-Origin", origin)
        self.set_header("Vary", "Origin")
        self.set_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.set_header(
            "Access-Control-Allow-Headers", "access-control-allow-origin,content-type"
        )

    def initialize(self):
        self.connection = self.application.settings["connection"]

    def prepare(self):
        refuse_unless_allowed(self)

    def check_version(self):
        version_string = self.get_body_argument("version", default=False)
        version = int(version_string)
        version_match = self.connection.PROTOCOL_VERSION == version
        return version_match

    def options(self, *args):
        self.set_status(204)
        self.finish()


def refuse_unless_allowed(handler: tornado.web.RequestHandler):
    """
    Finishes the request with 403 when it does not come from this computer or a Migaku client.
    Call it from prepare(), so the handler method never runs for a refused request.
    """
    if not is_allowed(handler.request):
        handler.clear()
        handler.set_status(403)
        handler.finish("Forbidden")


def is_allowed(request):
    return is_allowed_request(
        request.host, request.headers.get("Origin"), config.get("extra_browser_extension_ids", [])
    )
