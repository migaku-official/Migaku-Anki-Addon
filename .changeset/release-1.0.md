---
"migaku-anki-addon": major
---

### New Anki integration (Early Access)

- Known words: words you review in Anki become Learning or Known in Migaku
- Decks: export your Migaku decks to Anki, with images and audio
- Dictionary: shows if you already have the word in Anki, with a button to open the card
- Card Creator: choose your Anki deck, note type and fields there instead of in the add-on

### Enhancements

- Cards: new Source, Frequency and Frequency Rank fields. They are filled after the next browser extension update
- Syntax: one Undo takes back adding or removing syntax, even for many cards
- Reset Card Ease: now asks first, and no longer removes reviews from your other devices
- Note types: the add-on now asks before it adds back a field you deleted
- Connection: works when another program uses the add-on's port. This also needs the next browser extension update
- Anki 26.11 is now supported, so the message about an untested version no longer shows

### Bug fixes

- Cards: fixed furigana after line breaks and commas, and above numbers such as 2022年
- Cards: word popups are no longer cut off at the edge
- Cards: text no longer moves when a reading appears on hover
- Cards: English text on Japanese cards now keeps its spaces
- Cards: Vietnamese words with spaces or tone marks, such as xin chào, no longer show their syntax as text
- Cards: your own note in brackets after a Chinese character no longer stops readings and colors on the rest of the card
- Cards: fixed the part of speech breaking into single letters in the popup of short words
- Syntax: removing Japanese syntax now keeps spaces, images and your own notes in brackets
- Syntax: removing Italian and Vietnamese syntax no longer leaves parentheses around the words
- Syntax: removing syntax now keeps your own text in square brackets, such as [verb], unless it comes right after a word. This includes Import to Migaku
- Generate Definitions: if you click OK again after an error, it now goes on where it stopped instead of adding the same definitions twice
- Generate Definitions: definitions, audio and pictures no longer go into the wrong field when your note type has no field for them
- Hotkeys: no longer replace the text you selected
- Hotkeys: the settings now show the right key, such as Shift+2 instead of Shift+@
- Hotkeys: fixed the next key becoming the hotkey when you close Settings while setting one
- Editing: fixed fields not opening on a double-click on the first card of a review and on cards with pictures
- Editing: fixed Ctrl+V not working when you edit a card during a review
- Editing: an edit no longer ends up on the next card when the review moves on before you finish it
- Editing: fixed word popups breaking after you paste text into a word's brackets
- Editing: fixed the pin next to a field always turning off in Anki 23.12.1
- Settings: fixed some changes in Settings/Help not being saved
- Note types: CSS and HTML you added to a copy of a Migaku note type now stay when the add-on updates
- Note types: a Migaku note type still gets the new card design when you changed a field name from upper to lower case or back
- Note types: fixed an error at every start after you renamed a card template
- Migaku Options: your choices for the front of a card now take effect, including choices you made in an older version
- Migaku Options: your changes are now saved when you close the window with Esc
- Import to Migaku: fixed due dates that were a day off if your day in Anki doesn't start at 4am
- Import to Migaku: suspended cards no longer count towards the free trial limit
- Import to Migaku: fixed cards being left out when their picture or audio could no longer be downloaded
- Import to Migaku: fixed pictures and audio being left out when their file name has an &
- Import to Migaku: the preview now shows cards of the chosen deck when its name has a _ or *, and pictures from websites
- Import to Migaku: a missing picture or audio file no longer leaves its code on the card
- First start: fixed "Downloading ffprobe failed" showing on new computers
- Start without internet: the message that ffmpeg could not be downloaded now shows once instead of twice at every start. You can read it again in Settings/Help > Media Files
- Dark mode: empty checkboxes are visible now

### Removed

- Maintain Ease Factor, which had no effect in current Anki versions
- The custom port setting, which the browser extension never used
- Condensed Audio, which only worked with the Legacy Extension

### Before you update

- You need Anki 23.12.1 or newer
- Still using the Legacy Extension? Switch to Migaku: Really Learn Languages first
