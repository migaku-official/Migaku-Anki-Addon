import aqt
import aqt.operations
import tornado.web

from .. import add_note
from .collection_handler import CollectionHandler


# Past this, the server drops a chunked body's connection. Bytes past the route's own limit are counted, not kept.
UNDECLARED_BODY_LIMIT = 1024 * 1024 * 1024


@tornado.web.stream_request_body
class AddNoteHandler(CollectionHandler):
    """
    Writes a note Migaku rendered, with its media, into the collection as given.

    The body is streamed so its size is checked from the headers, before it is read: one oversized card never
    reaches Anki's main thread, and the client gets a 413 rather than a dropped connection.
    """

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
        if declared > add_note.MAX_REQUEST_BYTES:
            self.refuse_too_large()
            return
        # A body sent in chunks has no declared size, so it is counted as it arrives and only refused at the end. The
        # server's own limit is lifted for it, which would otherwise drop the connection without an answer.
        self.request.connection.set_max_body_size(UNDECLARED_BODY_LIMIT)

    def data_received(self, chunk):
        self.received += len(chunk)
        if self.received <= add_note.MAX_REQUEST_BYTES:
            self.chunks.append(chunk)

    async def post(self):
        if self.received > add_note.MAX_REQUEST_BYTES:
            self.refuse_too_large()
            return
        try:
            request = add_note.parse_request(b"".join(self.chunks))
            await self.use_collection(lambda col: add_and_notify(col, request))
        except add_note.AddNoteError as error:
            self.set_status(error.status)
            self.finish(error.answer())

    def refuse_too_large(self):
        self.set_status(413)
        self.finish({"error": "too_large", "maxBytes": add_note.MAX_REQUEST_BYTES})

    def write_error(self, status_code, **kwargs):
        self.finish({"error": "write_failed"})


def add_and_notify(col, request):
    result, changes = add_note.add_note(col, **request)
    # What Anki runs after its own Add window and editor save, so Undo names the Migaku write and each screen updates
    # only what changed: filling fields redraws a card under review on the side it shows, where a full reset would go
    # back to the question.
    if changes is not None:
        aqt.operations.on_op_finished(aqt.mw, changes, None)
    return result
