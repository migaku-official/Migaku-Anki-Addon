import logging

from .. import add_note
from ..card_notes import home_decks
from ..request_error import RequestError
from .collection_handler import CLOSED, SYNCING, announce_changes
from .limited_body import LimitedBodyHandler
from . import sync_status

logger = logging.getLogger("migaku.connection.add_note")

class AddNoteHandler(LimitedBodyHandler):
    """
    Writes notes Migaku rendered, with their media, into the collection as given, and answers for each note.
    """

    async def post(self):
        body = self.body_within_limit()
        if body is None:
            return
        try:
            notes = add_note.parse_request(body)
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


def add_and_announce(col, note):
    result, changes = add_note.add_note(col, **note)
    if changes is not None:
        announce_changes(changes)
    # Read last, so Anki's screens show the saved note even when this fails.
    note_id = result["noteId"]
    return {**result, "decks": home_decks(col, [note_id])[note_id]}
