import tornado.web

from .collection_handler import CollectionHandler

# A request carries its media as base64, so this bounds a request to a few large images and recordings per note.
MAX_REQUEST_BYTES = 50 * 1024 * 1024


@tornado.web.stream_request_body
class LimitedBodyHandler(CollectionHandler):
    """
    Answers a body whose declared size is over MAX_REQUEST_BYTES with 413 `too_large`.

    The body is streamed so its size is checked from the headers, before it is read: one oversized request never
    reaches Anki's main thread, and the client gets a 413 rather than a dropped connection.
    """

    # The code a request answers with when the route fails in a way it did not foresee.
    failure_code = "write_failed"

    def prepare(self):
        super().prepare()
        if self._finished:
            return
        self.chunks = []
        if int(self.request.headers.get("Content-Length", "0")) > MAX_REQUEST_BYTES:
            self.set_status(413)
            self.finish({"error": "too_large", "maxBytes": MAX_REQUEST_BYTES})

    def data_received(self, chunk):
        self.chunks.append(chunk)

    def whole_body(self):
        return b"".join(self.chunks)

    def write_error(self, status_code, **kwargs):
        self.finish({"error": self.failure_code})
