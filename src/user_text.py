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
FIELDS_LATER_TEXT = f"You can skip this now and add the fields later from Migaku > {FIELDS_MENU_LABEL}."
FIELDS_ADD_BUTTON = "Add Fields"
FIELDS_SKIP_BUTTON = "Skip"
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
    "Couldn't tell which Anki version this is. "
    f"Migaku is tested with Anki {TESTED_RANGE}.\n\n"
    "Hide this message?"
)

# The setup guide, shown at the first start. Its pages except the first are also in Settings/Help.
SETUP_TITLE = "Migaku Setup"
SETUP_WELCOME_TEXT = (
    "This setup adds a Migaku note type for each language you're learning and connects Anki to the Migaku browser "
    "extension.<br><br>"
    "You can find these settings again in <b>Migaku &gt; Settings/Help</b>."
)
LANGUAGES_TEXT = "Choose the languages you're learning. Migaku adds a note type for each one."
EXTENSION_TEXT = (
    'Install the <a href="{url}">Migaku browser extension</a> and sign in.<br><br>'
    "The status below turns green when the extension is connected."
)
HOTKEYS_TEXT = (
    "Select text in any app, then use a hotkey to look it up, send it to the card creator, or find it in your Anki "
    "cards."
)
HOTKEYS_CHANGE_TEXT = (
    "To set or change a hotkey, click its button and press the new keys. To turn a hotkey off, click its button twice."
)
HOTKEYS_PERMISSION_TEXT = (
    "Anki needs two permissions before you can use Migaku's hotkeys. They let Migaku notice when you press a hotkey "
    "and copy the text you selected."
    "<ol>"
    "<li>Open <b>System Settings &gt; Privacy &amp; Security</b>.</li>"
    "<li>Open <b>Accessibility</b> and turn on <b>Anki</b>.</li>"
    "<li>Go back, open <b>Input Monitoring</b> and turn on <b>Anki</b>.</li>"
    "<li>Restart Anki when you've finished here.</li>"
    "</ol>"
    "If Anki isn't in the list, click <b>+</b> and choose Anki from your Applications folder.<br><br>"
    "You can skip this if you don't want to use hotkeys."
)
PASS_FAIL_TEXT = (
    "When you review a card, Anki asks how well you remembered it: Again, Hard, Good or Easy. Choosing between four "
    "buttons can slow you down, and Hard and Easy can make cards come back too often or too rarely.<br><br>"
    "With Pass/Fail, there are only two buttons: Again if you forgot the card, and Good if you remembered it."
)
FIRST_CARD_TITLE = "Your First Card"
FIRST_CARD_TEXT = (
    "In the Migaku browser extension:"
    "<ol>"
    "<li>Open the card creator.</li>"
    "<li>Under <b>Card settings &gt; Send card to</b>, choose <b>Anki</b>.</li>"
    "<li>{deck_step}</li>"
    "</ol>"
)
FIRST_CARD_DECK_IN_CARD_CREATOR = "Choose a deck and create your card."
FIRST_CARD_DECK_IN_ANKI = "In Anki, open <b>Migaku &gt; Map Fields…</b> and choose a note type and a deck."

# The Global Hotkeys settings page, when the hotkeys could not start, such as on a Linux desktop without an X server.
HOTKEYS_UNAVAILABLE_TEXT = "Global hotkeys could not start on this computer. The rest of Migaku works without them."

# A card sent to Anki with nothing in any field. The error goes back to the app that sent the card.
CARD_EMPTY_ERROR = "The card is empty."
CARD_EMPTY_TOOLTIP = "Couldn't add the card. It's empty."

# The status line on setup pages and dialogs that need the browser extension.
EXTENSION_CONNECTED = "● Connected to the Migaku extension"
EXTENSION_NOT_CONNECTED = "● Not connected. Open your browser with the Migaku extension signed in."

# Add Migaku Note Type, when no language is chosen.
NOTE_TYPE_TITLE = "Add Migaku Note Type"
NOTE_TYPE_NO_LANGUAGE = "Choose a language first."

# The message at start-up when the add-on can use none of its ports, so nothing can connect to Anki.
PORTS_TAKEN_TITLE = "Browser Extension Not Connected"
PORTS_TAKEN_TEXT = (
    "Couldn't connect the Migaku extension to Anki. Other programs are using the ports this connection needs, "
    "or something on this computer is blocking them.\n\n"
    "If Anki is open more than once, close every Anki window and open Anki again. "
    "If you still see this message, restart your computer."
)
