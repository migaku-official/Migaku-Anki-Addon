import aqt

from .. import review_data
from . import sync_status
from .main_thread import run_on_main
from .migaku_http_handler import MigakuHTTPHandler

SYNCING = "Anki is syncing."
CLOSED = "The Anki collection is not open."
RETRY_AFTER_SECONDS = 10


class CollectionReadHandler(MigakuHTTPHandler):
    async def read_collection(self, read):
        """
        Runs read(col) on Anki's main thread and answers with its result.
        While Anki syncs, or no collection is open, it answers 503 at once with the reason and a Retry-After header.
        The sync is checked again on the main thread, where a sync starts, so a read never waits on one.
        """
        if sync_status.syncing:
            self.refuse(SYNCING)
            return
        result = await run_on_main(lambda: read_unless_busy(read))
        if result in (SYNCING, CLOSED):
            self.refuse(result)
        else:
            self.finish(result)

    def refuse(self, reason):
        self.set_status(503)
        self.set_header("Retry-After", str(RETRY_AFTER_SECONDS))
        self.finish({"error": reason})


def read_unless_busy(read):
    if sync_status.syncing:
        return SYNCING
    col = aqt.mw.col
    # A full sync leaves the collection object in place with its database closed.
    if col is None or col.db is None:
        return CLOSED
    return read(col)


class DecksHandler(CollectionReadHandler):
    """
    Lists the decks, their note types and the note types' fields, for the user to pick where their words are.
    """

    async def get(self):
        await self.read_collection(review_data.list_decks)


class ReviewedCardsHandler(CollectionReadHandler):
    """
    Returns a page of the cards reviewed in the user's picks within a time range.
    """

    async def post(self):
        try:
            request = review_data.parse_reviewed_cards_request(self.request.body)
        except ValueError as error:
            self.set_status(400)
            self.finish({"error": str(error)})
            return
        await self.read_collection(lambda col: review_data.reviewed_cards(col, **request))
