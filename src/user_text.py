"""
Every text this add-on's newer dialogs, menus and messages show the user, in one place,
so the whole set can be reviewed, translated and reworded together.
"""

from .supported_versions import TESTED_FROM, TESTED_UNTIL, display

# The dialog that adds Source, Frequency and Frequency Rank to Migaku note types.
FIELDS_TITLE = "Add new Migaku fields"
FIELDS_MENU_LABEL = "Add Source and Frequency Fields"
FIELDS_MENU_ITEM = f"{FIELDS_MENU_LABEL}…"
FIELDS_TEXT = (
    "Migaku can add three fields to these note types: {note_types}.\n\n"
    "• Source: a link back to where you made the card.\n"
    "• Frequency: stars showing how common the word is.\n"
    "• Frequency Rank: the same frequency, as a number. "
    "To sort cards by it in the Browse window, make it the note type's sort field."
)
FIELDS_SYNC_TEXT = (
    "Adding fields changes your note types, so on the next sync Anki asks whether to upload or download "
    "your whole collection.\n\n"
    "1. Sync Anki on every other device you use, so their reviews reach AnkiWeb.\n"
    "2. Click Add Fields.\n"
    "3. On the next sync, choose Upload to AnkiWeb.\n\n"
    "Download from AnkiWeb would replace this collection with the copy on AnkiWeb, without the new fields."
)
FIELDS_ADD_BUTTON = "Add Fields"
FIELDS_SKIP_BUTTON = "Skip"
FIELDS_SKIPPED_TOOLTIP = f"You can add the fields later from Migaku > {FIELDS_MENU_LABEL}."
FIELDS_NOTHING_TO_ADD_TOOLTIP = "Your Migaku note types already have these fields."
FIELDS_NO_NOTE_TYPES_TOOLTIP = "You have no Migaku note types."
FIELDS_NOT_IN_SYNC_TOOLTIP = "Anki could not finish syncing with AnkiWeb. Sync, then try again."
FIELDS_STILL_SYNCING_TOOLTIP = "Anki is still syncing. Try again when the sync finishes."

# The start-up message for an Anki version outside the tested range. {version} is the user's Anki version.
TESTED_RANGE = f"{display(TESTED_FROM)} to {display(TESTED_UNTIL)}"
ANKI_VERSION_OLDER_TEXT = (
    "You are using Anki {version}. "
    f"This Migaku add-on is tested with Anki {TESTED_RANGE}, so some features may not work. "
    f"Update Anki to {display(TESTED_FROM)} or newer.\n\n"
    "Hide this message for Anki {version}?"
)
ANKI_VERSION_NEWER_TEXT = (
    "You are using Anki {version}, "
    f"which is newer than the versions this Migaku add-on is tested with ({TESTED_RANGE}). "
    "If something in Migaku does not work, check for an add-on update in Tools > Add-ons.\n\n"
    "Hide this message for Anki {version}?"
)
ANKI_VERSION_UNREADABLE_TEXT = (
    "The Migaku add-on could not tell which Anki version you are using. "
    f"It is tested with Anki {TESTED_RANGE}.\n\n"
    "Hide this message?"
)

# The Global Hotkeys settings page, when the hotkeys could not start, such as on a Linux desktop without an X server.
HOTKEYS_UNAVAILABLE_TEXT = "Global hotkeys could not start on this computer. The rest of Migaku works without them."

# A card sent to Anki with nothing in any field. The error goes back to the app that sent the card.
CARD_EMPTY_ERROR = "The card is empty."
CARD_EMPTY_TOOLTIP = f"Could not create Migaku Card: {CARD_EMPTY_ERROR}"

# Fill Deck, in the Migaku menu and the Browse window's Notes menu, shown only when the extension allows it.
# {max_notes} is how many notes one run fills. A pair is the text for one and for any other count, picked by counted().
FILL_DECK_TITLE = "Fill Deck with Migaku"
FILL_DECK_MENU_ITEM = f"{FILL_DECK_TITLE}…"
FILL_DECK_TEXT = (
    "Migaku adds audio, definitions and AI notes to fields that are empty. "
    "Fields that already have something stay as they are."
)
FILL_DECK_DECK = "Deck"
FILL_DECK_NOTE_TYPE = "Note type"
FILL_DECK_LANGUAGE = "Language"
FILL_DECK_PICK_LANGUAGE = "Pick a language"
FILL_DECK_SOURCE = "Word or sentence"
FILL_DECK_AUDIO = "Audio"
FILL_DECK_DEFINITIONS = "Definitions"
FILL_DECK_AI_NOTES = "AI notes"
FILL_DECK_DONT_FILL = "Don't fill"
FILL_DECK_COUNT = (
    "{count} note has empty fields. Migaku fills up to {max_notes} per run.",
    "{count} notes have empty fields. Migaku fills up to {max_notes} per run.",
)
FILL_DECK_NOTHING_TO_FILL = "No notes have empty fields to fill."
FILL_DECK_SAME_FIELD = "Audio, Definitions and AI notes each need their own field."
FILL_DECK_RUNNING = "Fill Deck is still filling notes. Try again when it finishes."
FILL_DECK_FILL_BUTTON = "Fill"
FILL_DECK_CANCEL = "Cancel"
FILL_DECK_STOPPING = "Stopping after the current batch…"
FILL_DECK_PROGRESS = "Filling notes: {done} of {total}"
FILL_DECK_UNDO = "Fill Deck with Migaku"
FILL_DECK_DONE = ("Filled {count} note.", "Filled {count} notes.")
FILL_DECK_NOTHING_FOUND = ("Nothing found for {count} note.", "Nothing found for {count} notes.")
# {next} is how many of them the next run fills; FILL_DECK_MORE_LEFT_REST is for when that is all of them.
FILL_DECK_MORE_LEFT = (
    "{count} note still has empty fields. Run Fill Deck again for the next {next}.",
    "{count} notes still have empty fields. Run Fill Deck again for the next {next}.",
)
FILL_DECK_MORE_LEFT_REST = (
    "{count} note still has empty fields. Run Fill Deck again for the rest.",
    "{count} notes still have empty fields. Run Fill Deck again for the rest.",
)
# {reason} is the connection's own message, such as "Browser Extension disconnected.", or one of the two below.
# FILL_DECK_FAILED is for a run that filled nothing, FILL_DECK_STOPPED for one that filled some notes first.
FILL_DECK_FAILED = "Migaku could not fill these notes. {reason}"
FILL_DECK_STOPPED = ("Filled {count} note, then stopped. {reason}", "Filled {count} notes, then stopped. {reason}")
FILL_DECK_NOT_ALLOWED = "Fill Deck is not available for this Migaku account."
FILL_DECK_TRY_AGAIN = "Try again."


def counted(forms, count, **values):
    """
    The text of a (one, other) pair for `count`, with {count} and the other placeholders filled.
    """
    one, other = forms
    return (one if count == 1 else other).format(count=count, **values)


# Shown by Generate Definitions and the other dialogs that ask the browser extension for something, when it answers
# with an error code or a reply Anki cannot use.
EXTENSION_REFUSED = "The browser extension could not answer this request."
