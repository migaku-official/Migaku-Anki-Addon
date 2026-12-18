from .. import anki_decks, anki_note_types, config, review_data
from ..default_choice import default_choice
from ..request_error import RequestError
from .collection_handler import CollectionHandler, announce_changes


class DecksHandler(CollectionHandler):
    """
    GET lists the decks, their note types and the note types' fields, for the user to pick where their words are, and
    with `all=true` every deck and note type a new card can go to. It also names the deck and note type the add-on
    would put the next Migaku card in, by default_choice.
    POST finds or creates the deck a Migaku deck is sent to.
    """

    async def get(self):
        include_empty = self.get_query_argument("all", "false")
        if include_empty not in ("true", "false"):
            self.set_status(400)
            self.finish({"error": "invalid_request", "part": "all"})
            return
        await self.use_collection(
            lambda col: {
                **review_data.list_decks(col, include_empty=include_empty == "true"),
                **default_choice(col, config.get("migakuDeckId"), config.get("migakuNotetypeId")),
            }
        )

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


class NoteTypesHandler(CollectionHandler):
    """
    POST finds or installs the Migaku note type of a language, for the first card a new user sends.
    """

    async def post(self):
        try:
            lang = anki_note_types.parse_note_type_request(self.request.body)
            await self.use_collection(lambda col: anki_note_types.note_type_for_language(col, lang))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())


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
