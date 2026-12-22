import logging

from .. import card_notes, existing_notes
from ..request_error import RequestError
from .collection_handler import announce_changes
from .limited_body import LimitedBodyHandler

logger = logging.getLogger("migaku.connection.existing_notes")


# A search request holds a search and a limit, so anything larger is not one.
MAX_SEARCH_BYTES = 64 * 1024

# The GUIDs and tags of the most notes one request may ask for fit in this many times over.
MAX_CARD_NOTES_BYTES = 1024 * 1024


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


class CardNotesHandler(LimitedBodyHandler):
    """
    Answers which Migaku cards already have a note, and the decks those notes are in, without writing anything.
    """

    failure_code = "read_failed"

    def max_bytes(self):
        return MAX_CARD_NOTES_BYTES

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            notes = card_notes.parse_card_notes_request(body)
            await self.use_collection(lambda col: card_notes.find_card_notes(col, notes))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
        except Exception:
            logger.exception("Failed to find the notes of cards")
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


def fill_and_announce(col, request):
    result, changes = existing_notes.fill_note_by_id(col, **request)
    if changes is not None:
        announce_changes(changes)
    return result
