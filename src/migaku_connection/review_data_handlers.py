from anki.collection import OpChanges

from .. import anki_decks, anki_note_types, config, review_data, review_days
from ..default_choice import default_choice
from ..request_error import RequestError
from ..review_picks import are_pick_tags
from .collection_handler import CollectionHandler, announce_changes


class DecksHandler(CollectionHandler):
    """
    GET lists the decks, their note types and the note types' fields, for the user to pick where their words are, and
    with `all=true` every deck and note type a new card can go to. With `tag`, it also counts each deck's cards from
    Migaku's own notes with that tag. It also names the deck and note type the add-on would put the next Migaku card in,
    by default_choice.
    POST finds the deck a Migaku deck is sent to, and creates it unless the request says not to.
    """

    async def get(self):
        include_empty = self.get_query_argument("all", "false")
        if include_empty not in ("true", "false"):
            self.set_status(400)
            self.finish({"error": "invalid_request", "part": "all"})
            return
        # Left as sent, since a tag with a space around it is not one Anki stores
        tag = self.get_query_argument("tag", None, strip=False)
        if tag is not None and not are_pick_tags([tag]):
            self.set_status(400)
            self.finish({"error": "invalid_request", "part": "tag"})
            return
        await self.use_collection(
            lambda col: {
                **review_data.list_decks(col, include_empty=include_empty == "true", tag=tag),
                **default_choice(col, config.get("migakuDeckId"), config.get("migakuNotetypeId")),
            }
        )

    async def post(self):
        try:
            request = anki_decks.parse_deck_request(self.request.body)
            await self.use_collection(lambda col: find_or_create(col, request))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())


def find_or_create(col, request):
    result, changes = anki_decks.deck_for_name(col, **request)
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
            await self.use_collection(lambda col: note_type_and_announce(col, lang))
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())


def note_type_and_announce(col, lang):
    """
    The note type for `lang`, telling Anki's open screens, such as the Add window's note type list, when it was installed.
    Installing it under its fixed id also clears Anki's undo history, as the setup's install does.
    """
    result = anki_note_types.note_type_for_language(col, lang)
    if result["created"]:
        announce_changes(OpChanges(notetype=True))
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


class ReviewDaysHandler(CollectionHandler):
    """
    Returns the days the user studied cards in their picks within a time range.
    """

    async def post(self):
        try:
            request = review_days.parse_review_days_request(self.request.body)
        except RequestError as error:
            self.set_status(error.status)
            self.finish(error.answer())
            return
        await self.use_collection(lambda col: review_days.review_days(col, **request))
