"""
Gives every card that has been studied the same ease.

Each card keeps its modification time and is only marked for the next sync. When another device has reviewed a card and
not synced yet, or this computer lacks that review, the reviewed card is the newer one and wins with its interval.
Such a card keeps its ease. The change is an ordinary one that Anki merges, never a reason to replace the collection.
"""

import aqt
from anki.utils import int_time
from aqt.qt import QAction

from .. import config
from ..message_box import ask_user
from ..user_text import EASE_RESET_BUTTON, EASE_RESET_CANCEL_BUTTON, EASE_RESET_TEXT, EASE_RESET_TITLE


def reset_ease() -> None:
    factor = int(config.get("maintain_ease_factor", 2.5) * 1000)
    text = EASE_RESET_TEXT.format(percent=f"{factor / 10:g}")
    if not ask_user(EASE_RESET_TITLE, text, accept=EASE_RESET_BUTTON, reject=EASE_RESET_CANCEL_BUTTON):
        return
    set_ease(aqt.mw.col, factor)
    # Loads the card under review again, which Anki would otherwise refuse to answer
    aqt.mw.reset()
    if aqt.mw.pm.sync_auth():
        aqt.mw.on_sync_button_clicked()


def set_ease(col, factor: int) -> None:
    # A new card has no ease yet and gets its deck's starting ease once it is learned.
    col.db.execute("update cards set factor = ?, usn = -1 where type != 0 and factor != ?", factor, factor)
    # Without a newer collection time Anki finds nothing to sync.
    col.db.execute("update col set mod = ?", int_time(1000))


action = QAction("Reset Card Ease", aqt.mw)
action.triggered.connect(lambda: reset_ease())
