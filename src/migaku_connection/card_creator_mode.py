"""
Whether the browser extension's card creator uses Migaku's own Anki settings (deck, note type, fields and text rules)
or the older way, where this add-on's settings decide.

The extension reports it with a `Migaku-Card-Creator-Mode` message on connect and whenever it changes. The last report
is kept, so the add-on knows it while no extension is connected. An extension that connects and sends no report within
REPORT_WAIT_MS is an older one, which never sends it.
"""

from typing import Callable, Optional

MESSAGE = "Migaku-Card-Creator-Mode"
CONFIG_KEY = "last_card_creator_mode"
OLD = "old"
MIGAKU = "migaku"
REPORT_WAIT_MS = 10_000


class CardCreatorMode:
    """
    Keeps the last mode the browser extension reported.

    `read` and `write` get and set the stored mode, `start_timer(ms, callback)` calls back once after `ms`. All of them
    are called on Anki's main thread.
    """

    def __init__(
        self,
        read: Callable[[], Optional[str]],
        write: Callable[[str], None],
        start_timer: Callable[[int, Callable[[], None]], None],
    ):
        self._read = read
        self._write = write
        self._start_timer = start_timer
        self._connection = 0
        self._reported = False

    def stored(self) -> Optional[str]:
        """
        The last mode an extension reported, `OLD` or `MIGAKU`, or None before any extension connected.
        """
        mode = self._read()
        return mode if mode in (OLD, MIGAKU) else None

    def uses_migaku_settings(self) -> bool:
        return self.stored() == MIGAKU

    def on_connected(self) -> None:
        """
        An extension connected. Unless it reports within REPORT_WAIT_MS, it is an older one.
        """
        self._connection += 1
        self._reported = False
        connection = self._connection
        self._start_timer(REPORT_WAIT_MS, lambda: self._on_wait_over(connection))

    def on_report(self, data: dict) -> None:
        """
        The extension's report, the message's `data`. A report without a true or false is left out.
        """
        uses = data.get("usesMigakuSettings") if isinstance(data, dict) else None
        if not isinstance(uses, bool):
            return
        self._reported = True
        self._write(MIGAKU if uses else OLD)

    def _on_wait_over(self, connection: int) -> None:
        # A later connection has its own wait, so this one's ending says nothing about it
        if connection == self._connection and not self._reported:
            self._write(OLD)
