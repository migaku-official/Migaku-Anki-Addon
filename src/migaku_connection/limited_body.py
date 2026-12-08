import tornado.web

from .collection_handler import CollectionHandler

# A request carries its media as base64, so this bounds a request to a few large images and recordings per note.
MAX_REQUEST_BYTES = 50 * 1024 * 1024

# Past this, the server drops a chunked body's connection. Bytes past the route's own limit are counted, not kept.
UNDECLARED_BODY_LIMIT = 1024 * 1024 * 1024


@tornado.web.stream_request_body
class LimitedBodyHandler(CollectionHandler):
    """
    Takes a body of at most `max_bytes()`, and answers a larger one with 413 `too_large`.

    The body is streamed so its size is checked from the headers, before it is read: one oversized request never
    reaches Anki's main thread, and the client gets a 413 rather than a dropped connection.
    """

    # The code a request answers with when the route fails in a way it did not foresee.
    failure_code = "write_failed"

    def max_bytes(self):
        return MAX_REQUEST_BYTES

    def prepare(self):
        super().prepare()
        if self._finished:
            return
        self.chunks = []
        self.received = 0
        try:
            declared = int(self.request.headers.get("Content-Length", "0"))
        except ValueError:
            declared = 0
        if declared > self.max_bytes():
            self.refuse_too_large()
            return
        # A body sent in chunks has no declared size, so it is counted as it arrives and only refused at the end. The
        # server's own limit is lifted for it, which would otherwise drop the connection without an answer.
        self.request.connection.set_max_body_size(UNDECLARED_BODY_LIMIT)

    def data_received(self, chunk):
        self.received += len(chunk)
        if self.received <= self.max_bytes():
            self.chunks.append(chunk)

    def body_within_limit(self):
        """
        The whole body, or None after answering 413 when it is too large.
        """
        if self.received > self.max_bytes():
            self.refuse_too_large()
            return None
        return b"".join(self.chunks)

    def refuse_too_large(self):
        self.set_status(413)
        self.finish({"error": "too_large", "maxBytes": self.max_bytes()})

    def write_error(self, status_code, **kwargs):
        self.finish({"error": self.failure_code})
