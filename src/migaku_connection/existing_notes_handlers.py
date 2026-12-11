import logging

import aqt

from .. import card_notes, existing_notes
from ..request_error import RequestError
from ..util import raise_window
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


class OpenNotesHandler(LimitedBodyHandler):
    """
    Shows notes the user already has in Anki's Browse window, where they can read and edit them.
    """

    failure_code = "open_failed"

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            note_ids = existing_notes.parse_open_request(body)
            await self.use_collection(lambda col: open_in_browser(col, note_ids))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
        except Exception:
            logger.exception("Failed to open notes")
            self.set_status(500)
            self.finish({"error": self.failure_code})


def open_in_browser(col, note_ids):
    """
    Opens Anki's Browse window searched to those of `note_ids` Anki still has, and answers the others as missing.
    Raises a 410 when Anki has none of them.
    """
    found = set(col.find_notes(notes_search(note_ids)))
    present = [note_id for note_id in note_ids if note_id in found]
    if not present:
        raise RequestError(410, "note_missing")
    # The request comes from the browser, so Anki is in the background and a new Browse window opens behind the browser
    # unless it is brought to the front
    raise_window(aqt.dialogs.open("Browser", aqt.mw, search=(notes_search(present),)))
    return {"missing": [note_id for note_id in note_ids if note_id not in found]}


def notes_search(note_ids):
    return "nid:" + ",".join(map(str, note_ids))


def fill_and_announce(col, request):
    result, changes = existing_notes.fill_note_by_id(col, **request)
    if changes is not None:
        announce_changes(changes)
    return result
