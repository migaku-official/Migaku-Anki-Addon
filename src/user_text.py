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
    "Source links back to where you made the card, Frequency shows how common the word is, "
    "and Frequency Rank is a number you can sort the Browse window by."
)
FIELDS_SYNC_TEXT = (
    "Adding fields makes your next AnkiWeb sync replace the whole collection on one side.\n\n"
    "1. Sync Anki on every other device you use.\n"
    "2. Click Add Fields.\n"
    "3. When Anki next syncs, choose Upload.\n\n"
    "Download would replace this collection with the copy on AnkiWeb."
)
FIELDS_ADD_BUTTON = "Add Fields"
FIELDS_SKIP_BUTTON = "Skip"
FIELDS_SKIPPED_TOOLTIP = f"You can add them later from Migaku > {FIELDS_MENU_LABEL}."
FIELDS_NOTHING_TO_ADD_TOOLTIP = "Your Migaku note types already have these fields."
FIELDS_NO_NOTE_TYPES_TOOLTIP = "You have no Migaku note types."
FIELDS_NOT_IN_SYNC_TOOLTIP = "Anki could not finish syncing with AnkiWeb. Sync, then try again."
FIELDS_STILL_SYNCING_TOOLTIP = "Anki is still syncing. Try again shortly."

# The start-up message for an Anki version outside the tested range. {version} is the user's Anki version.
TESTED_RANGE = f"{display(TESTED_FROM)} to {display(TESTED_UNTIL)}"
ANKI_VERSION_OLDER_TEXT = (
    f"This Migaku add-on is tested with Anki {TESTED_RANGE}. "
    "You are using Anki {version}, which is older, so some Migaku features may not work. "
    f"Update Anki to {display(TESTED_FROM)} or newer.\n\n"
    "Hide this message for Anki {version}?"
)
ANKI_VERSION_NEWER_TEXT = (
    f"This Migaku add-on is tested with Anki {TESTED_RANGE}. "
    "You are using Anki {version}, which came out after this version of the add-on was tested. "
    "If something in Migaku does not work, check for an add-on update in Tools > Add-ons.\n\n"
    "Hide this message for Anki {version}?"
)
ANKI_VERSION_UNREADABLE_TEXT = (
    "The Migaku add-on could not read which Anki version you are using. "
    f"It is tested with Anki {TESTED_RANGE}.\n\n"
    "Hide this message?"
)
