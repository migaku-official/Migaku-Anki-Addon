import logging

import aqt
from anki.errors import NotFoundError

from .. import existing_notes
from ..request_error import RequestError
from .collection_handler import announce_changes
from .limited_body import LimitedBodyHandler

logger = logging.getLogger("migaku.connection.existing_notes")


# A search request holds a search and a limit, so anything larger is not one.
MAX_SEARCH_BYTES = 64 * 1024


class FindNotesHandler(LimitedBodyHandler):
    """
    Answers the notes an Anki search finds, for Migaku to tell the user a word already has a note.
    """

    failure_code = "read_failed"

    def max_bytes(self):
        return MAX_SEARCH_BYTES

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            request = existing_notes.parse_find_request(body)
            await self.use_collection(lambda col: existing_notes.find_notes(col, **request))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
        except Exception:
            logger.exception("Failed to find notes")
            self.set_status(500)
            self.finish({"error": self.failure_code})


class FillNoteHandler(LimitedBodyHandler):
    """
    Writes fields Migaku rendered, with their media, into a note the user already has.
    """

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            request = existing_notes.parse_fill_request(body)
            await self.use_collection(lambda col: fill_and_announce(col, request))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
        except Exception:
            logger.exception("Failed to fill a note")
            self.set_status(500)
            self.finish({"error": self.failure_code})


class OpenNoteHandler(LimitedBodyHandler):
    """
    Shows a note the user already has in Anki's Browse window, where they can read and edit it.
    """

    failure_code = "open_failed"

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            note_id = existing_notes.parse_open_request(body)
            await self.use_collection(lambda col: open_in_browser(col, note_id))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
        except Exception:
            logger.exception("Failed to open a note")
            self.set_status(500)
            self.finish({"error": self.failure_code})


def open_in_browser(col, note_id):
    """
    Opens Anki's Browse window searched to the note `note_id` alone, or raises a 410 when Anki no longer has it.
    """
    try:
        col.get_note(note_id)
    except NotFoundError:
        raise RequestError(410, "note_missing")
    aqt.dialogs.open("Browser", aqt.mw, search=(f"nid:{note_id}",))
    return {"opened": True}


def fill_and_announce(col, request):
    result, changes = existing_notes.fill_note_by_id(col, **request)
    if changes is not None:
        announce_changes(changes)
    return result
