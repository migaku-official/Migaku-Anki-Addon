import aqt

from .. import review_data
from .main_thread import run_on_main
from .migaku_http_handler import MigakuHTTPHandler


class CollectionReadHandler(MigakuHTTPHandler):
    async def read_collection(self, read):
        """
        Runs read(col) on Anki's main thread and answers with its result, or 503 when no collection is open.
        """
        result = await run_on_main(lambda: None if aqt.mw.col is None else read(aqt.mw.col))
        if result is None:
            self.set_status(503)
            self.finish({"error": "The Anki collection is not open."})
        else:
            self.finish(result)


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
