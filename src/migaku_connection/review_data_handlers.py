from .. import anki_decks, review_data
from ..request_error import RequestError
from .collection_handler import CollectionHandler, announce_changes


class DecksHandler(CollectionHandler):
    """
    GET lists the decks, their note types and the note types' fields, for the user to pick where their words are.
    POST finds or creates the deck a Migaku deck is sent to.
    """

    async def get(self):
        await self.use_collection(review_data.list_decks)

    async def post(self):
        try:
            name = anki_decks.parse_deck_request(self.request.body)
            await self.use_collection(lambda col: find_or_create(col, name))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())


def find_or_create(col, name):
    result, changes = anki_decks.deck_for_name(col, name)
    if changes is not None:
        announce_changes(changes)
    return result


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
