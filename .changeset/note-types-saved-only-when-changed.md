---
"migaku-anki-addon": patch
---

Opening Anki no longer marks every Migaku note type as changed. The add-on now saves a note type only when an update actually changes it, so a plain start leaves nothing new to sync and no longer makes this computer's copy of a note type replace changes made to it on another device. An add-on update that changes the card templates still saves each note type once.
