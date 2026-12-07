from .. import review_data
from .collection_handler import CollectionHandler


class DecksHandler(CollectionHandler):
    """
    Lists the decks, their note types and the note types' fields, for the user to pick where their words are.
    """

    async def get(self):
        await self.use_collection(review_data.list_decks)


class ReviewedCardsHandler(CollectionHandler):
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
        await self.use_collection(lambda col: review_data.reviewed_cards(col, **request))
