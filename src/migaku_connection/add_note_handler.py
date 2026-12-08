import logging

import tornado.web

from .. import add_note
from ..request_error import RequestError
from .collection_handler import CLOSED, SYNCING, CollectionHandler, announce_changes
from . import sync_status

logger = logging.getLogger("migaku.connection.add_note")

# Past this, the server drops a chunked body's connection. Bytes past the route's own limit are counted, not kept.
UNDECLARED_BODY_LIMIT = 1024 * 1024 * 1024


@tornado.web.stream_request_body
class AddNoteHandler(CollectionHandler):
    """
    Writes notes Migaku rendered, with their media, into the collection as given, and answers for each note.

    The body is streamed so its size is checked from the headers, before it is read: one oversized request never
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
            notes = add_note.parse_request(b"".join(self.chunks))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
            return
        if sync_status.syncing:
            self.refuse(SYNCING)
            return

        results = []
        # Each note is a task of its own on the main thread, so Anki stays responsive while a large deck arrives.
        for index, note in enumerate(notes):
            result = await self.add_one(note)
            if result in (SYNCING, CLOSED):
                if not results:
                    self.refuse(result)
                    return
                # Nothing past this point was written, so the client sends those notes again later.
                results += [{"error": result}] * (len(notes) - index)
                break
            results.append(result)
        self.finish({"results": results})

    async def add_one(self, note):
        try:
            return await self.run_in_collection(lambda col: add_and_announce(col, note))
        except RequestError as error:
            return error.answer()
        except Exception:
            logger.exception("Failed to write a note")
            return {"error": "write_failed"}

    def refuse_too_large(self):
        self.set_status(413)
        self.finish({"error": "too_large", "maxBytes": add_note.MAX_REQUEST_BYTES})

    def write_error(self, status_code, **kwargs):
        self.finish({"error": "write_failed"})


def add_and_announce(col, note):
    result, changes = add_note.add_note(col, **note)
    if changes is not None:
        announce_changes(changes)
    return result
