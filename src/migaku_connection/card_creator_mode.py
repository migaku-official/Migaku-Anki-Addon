"""
Whether the browser extension's card creator uses Migaku's own Anki settings (deck, note type, fields and text rules)
or the older way, where this add-on's settings decide.

The extension reports it with a `Migaku-Card-Creator-Mode` message on connect and whenever it changes. With several
browsers connected, the report of the one Anki uses counts. It is kept, so the add-on knows it while no extension is
connected. An extension that connects and sends no report within REPORT_WAIT_MS is an older one, which never sends it.
"""

from typing import Callable, Optional

MESSAGE = "Migaku-Card-Creator-Mode"
CONFIG_KEY = "last_card_creator_mode"
OLD = "old"
MIGAKU = "migaku"
REPORT_WAIT_MS = 10_000


class CardCreatorMode:
    """
    Keeps the last mode of the browser in use.

    `read` and `write` get and set the stored mode, `start_timer(ms, callback)` calls back once after `ms`. All of them
    and every method are called on Anki's main thread. A `connector` is one connection of a browser.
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
        # The mode of each connected browser, None until it is known.
        self._modes = {}
        self._in_use = None

    def stored(self) -> Optional[str]:
        """
        The last mode of the browser in use, `OLD` or `MIGAKU`, or None before any extension connected.
        """
        mode = self._read()
        return mode if mode in (OLD, MIGAKU) else None

    def uses_migaku_settings(self) -> bool:
        return self.stored() == MIGAKU

    def on_connected(self, connector) -> None:
        """
        An extension connected. Unless it reports within REPORT_WAIT_MS, it is an older one.
        """
        self._modes[connector] = None
        self._start_timer(REPORT_WAIT_MS, lambda: self._on_wait_over(connector))

    def on_disconnected(self, connector) -> None:
        self._modes.pop(connector, None)

    def on_browser_in_use(self, connector) -> None:
        """
        Requests now go to this browser, or to none. Until its mode is known, the stored one stays.
        """
        self._in_use = connector
        self._store()

    def on_report(self, connector, data: dict) -> None:
        """
        The extension's report, the message's `data`. A report without a true or false is left out.
        """
        uses = data.get("usesMigakuSettings") if isinstance(data, dict) else None
        if isinstance(uses, bool):
            self._set(connector, MIGAKU if uses else OLD)

    def _on_wait_over(self, connector) -> None:
        # A browser that closed meanwhile is not waited for any more.
        if connector in self._modes and self._modes[connector] is None:
            self._set(connector, OLD)

    def _set(self, connector, mode: str) -> None:
        self._modes[connector] = mode
        self._store()

    def _store(self) -> None:
        mode = self._modes.get(self._in_use)
        if mode is not None and mode != self._read():
            self._write(mode)
