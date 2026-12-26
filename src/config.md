**extra_browser_extension_ids**: browser extensions the Migaku add-on answers besides the released ones, for developers.

The add-on only answers the Migaku browser extension from the Chrome Web Store, its Early Access build and Migaku's web app. A development build of the extension, loaded unpacked, gets its own id, which you can see on `chrome://extensions`. To allow it:

1. Close Anki, which overwrites changes made to the file while it runs.
2. Open `meta.json` in the add-on's folder.
3. Add the id under `config`, for example `"extra_browser_extension_ids": ["abcdefghijklmnopabcdefghijklmnop"]`.
4. Start Anki again.
