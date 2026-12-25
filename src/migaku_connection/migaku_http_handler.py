import tornado.web

from ..supported_versions import TESTED_FROM, TESTED_UNTIL, display, is_tested, parse
from ..version import VERSION_STRING
from .request_guard import refusal

# Clients read these versions from headers. Response bodies keep the keys older clients expect,
# because those clients decode them strictly and fail on a key they do not know.
ADDON_VERSION_HEADER = "X-Migaku-Addon-Version"
ANKI_VERSION_HEADER = "X-Migaku-Anki-Version"
ANKI_TESTED_HEADER = "X-Migaku-Anki-Tested"
# The first and last Anki versions the add-on is tested with, as Anki names its releases, kept apart so a client can
# put each into a sentence in the user's language.
ANKI_TESTED_FROM_HEADER = "X-Migaku-Anki-Tested-From"
ANKI_TESTED_UNTIL_HEADER = "X-Migaku-Anki-Tested-Until"
EXPOSED_HEADERS = [
    ADDON_VERSION_HEADER,
    ANKI_VERSION_HEADER,
    ANKI_TESTED_HEADER,
    ANKI_TESTED_FROM_HEADER,
    ANKI_TESTED_UNTIL_HEADER,
]


class MigakuHTTPHandler(tornado.web.RequestHandler):
    def set_default_headers(self):
        origin = self.request.headers.get("Origin")
        if origin is not None and refusal_for(self) is None:
            self.set_header("Access-Control-Allow-Origin", origin)
        self.set_header("Vary", "Origin")
        self.set_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.set_header(
            "Access-Control-Allow-Headers", "access-control-allow-origin,content-type"
        )
        anki_version = self.application.settings.get("anki_version", "")
        self.set_header(ADDON_VERSION_HEADER, VERSION_STRING)
        self.set_header(ANKI_VERSION_HEADER, anki_version)
        self.set_header(ANKI_TESTED_HEADER, "true" if is_tested(parse(anki_version)) else "false")
        self.set_header(ANKI_TESTED_FROM_HEADER, display(TESTED_FROM))
        self.set_header(ANKI_TESTED_UNTIL_HEADER, display(TESTED_UNTIL))
        self.set_header("Access-Control-Expose-Headers", ", ".join(EXPOSED_HEADERS))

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
    Finishes the request with 403 and the reason when it does not come from this computer or a Migaku client.
    Call it from prepare(), so the handler method never runs for a refused request.
    """
    reason = refusal_for(handler)
    if reason is not None:
        handler.set_status(403)
        handler.finish(reason)


def refusal_for(handler: tornado.web.RequestHandler):
    request = handler.request
    return refusal(
        request.host,
        request.headers.get("Origin"),
        handler.application.settings.get("extra_browser_extension_ids", frozenset()),
        handler.application.settings.get("anki_port"),
    )
