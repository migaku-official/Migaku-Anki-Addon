"""
Every text this add-on's newer dialogs, menus and messages show the user, in one place,
so the whole set can be reviewed, translated and reworded together.
"""

from .supported_versions import TESTED_FROM, TESTED_UNTIL, display

# The dialog that adds fields to Migaku note types: the three newest ones, and any that went missing.
FIELDS_TITLE = "Add Migaku fields"
FIELDS_MENU_LABEL = "Add Missing Fields"
FIELDS_MENU_ITEM = f"{FIELDS_MENU_LABEL}…"
FIELDS_TEXT = (
    "Migaku can add three fields to these note types: {note_types}.\n\n"
    "• <b>Source</b>: a link back to where you made the card.\n"
    "• <b>Frequency</b>: stars showing how common the word is.\n"
    "• <b>Frequency Rank</b>: the same frequency, as a number. "
    "To sort cards by it in the Browse window, make it the note type's sort field."
)
# {note_types} has one line for each note type, such as "• Migaku Japanese: <b>Notes</b>, <b>Images</b>".
FIELDS_OWN_TEXT = (
    "Some of your Migaku note types no longer have all their fields.\n\n"
    "Until you add these fields back, the design of those cards won't be updated:\n\n{note_types}"
)
FIELDS_SYNC_TEXT = (
    "Adding fields replaces the copy of your collection on AnkiWeb with the one on this computer.\n\n"
    "1. Sync Anki on your other computers, phones and tablets. <b>Reviews they haven't synced will be lost.</b>\n"
    "2. Click Add Fields. This computer syncs, adds the fields and uploads your collection to AnkiWeb.\n"
    "3. Sync the other devices again and choose to download from AnkiWeb. <b>Don't study anywhere else until then.</b>"
)
FIELDS_LATER_TEXT = f"You can skip this now and add the fields later from Migaku > {FIELDS_MENU_LABEL}."
FIELDS_ADD_BUTTON = "Add Fields"
FIELDS_SKIP_BUTTON = "Skip"
FIELDS_UPLOADED_TEXT = (
    "The fields were added, and your collection was uploaded to AnkiWeb.\n\n"
    "Before you study on another device, sync Anki there and choose to download from AnkiWeb."
)
FIELDS_TRY_AGAIN_TEXT = f"open Migaku > {FIELDS_MENU_LABEL}."
# {error} in these texts is Anki's own message with a blank line after it, or empty.
FIELDS_NOT_SYNCED_TEXT = (
    "No fields were added, because Anki didn't finish syncing.\n\n{error}"
    f"Sync Anki first. Then {FIELDS_TRY_AGAIN_TEXT}"
)
FIELDS_FULL_SYNC_PENDING_TEXT = (
    "No fields were added, because Anki first has to upload or download your whole collection.\n\n"
    f"Click Sync and choose which copy to keep. Then {FIELDS_TRY_AGAIN_TEXT}"
)
FIELDS_COLLECTION_CHANGED_TEXT = (
    "No fields were added, because your collection changed at the same time.\n\n"
    f"To try again, {FIELDS_TRY_AGAIN_TEXT}"
)
FIELDS_UPLOAD_UNCONFIRMED_TEXT = (
    "The upload to AnkiWeb stopped before Anki could confirm it.\n\n{error}"
    "Click Sync before you study on this computer. If Anki asks which copy to keep, choose Download from AnkiWeb. "
    "<b>Don't choose Upload to AnkiWeb, or reviews from your other devices can be lost.</b>\n\n"
    f"If the fields are still missing after that, {FIELDS_TRY_AGAIN_TEXT}"
)
EASE_RESET_TITLE = "Reset Card Ease"
EASE_RESET_TEXT = "This sets the ease of all cards you have studied to {percent}%.\n\nYou can't undo this."
EASE_RESET_BUTTON = "Reset Card Ease"
EASE_RESET_CANCEL_BUTTON = "Cancel"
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
# The extension connects to Anki only once Anki is chosen there
EXTENSION_TEXT = (
    "Connect the Migaku browser extension to Anki:"
    "<ol>"
    '<li>Install the <a href="{url}">Migaku browser extension</a> and sign in.</li>'
    "<li>Open the card creator.</li>"
    "<li>Under <b>Card settings &gt; Send card to</b>, choose <b>Anki</b>.</li>"
    "</ol>"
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
FIRST_CARD_NOT_CONNECTED_TEXT = (
    "The Migaku browser extension isn't connected to Anki yet. Follow the steps on the <b>Browser Extension</b> page "
    "first."
)
FIRST_CARD_DECK_IN_CARD_CREATOR_TEXT = (
    "In the Migaku browser extension, open the card creator. Choose a deck and create your card."
)
FIRST_CARD_DECK_IN_ANKI_TEXT = (
    "<ol>"
    "<li>In Anki, open <b>Migaku &gt; Map Fields…</b> and choose a note type and a deck.</li>"
    "<li>In the Migaku browser extension, open the card creator and create your card.</li>"
    "</ol>"
)

# The Global Hotkeys settings page, when the hotkeys could not start, such as on a Linux desktop without an X server.
HOTKEYS_UNAVAILABLE_TEXT = "Global hotkeys could not start on this computer. The rest of Migaku works without them."

# A card sent to Anki with nothing in any field. The error goes back to the app that sent the card.
CARD_EMPTY_ERROR = "The card is empty."
CARD_EMPTY_TOOLTIP = "Couldn't add the card. It's empty."

# The status line on setup pages and dialogs that need the browser extension.
EXTENSION_CONNECTED = "● Connected to the Migaku extension"
# The page that lists the steps to connect names the browser, when its name is known, and shows the short text below.
BROWSER_CONNECTED = "● Connected to the Migaku extension in {name}"
BROWSERS_CONNECTED = "● Connected to the Migaku extension in {count} browsers"
EXTENSION_NOT_CONNECTED_SHORT = "● Not connected"
EXTENSION_NOT_CONNECTED = (
    "● Not connected. Open your browser, sign in to the Migaku extension, and choose Anki under Card settings > Send "
    "card to."
)

# The same page, with two or more browsers connected.
BROWSERS_TEXT = (
    "Choose the browser Anki uses for hotkeys, syntax and definitions. You can create cards from all of them.<br>"
    "Not sure which one is which? Click <b>Show</b> to open the Migaku dictionary in that browser."
)
BROWSER_SHOW_BUTTON = "Show"
BROWSER_UNNAMED = "Browser {number}"
BROWSER_SAME_NAME = "{name} ({number})"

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
