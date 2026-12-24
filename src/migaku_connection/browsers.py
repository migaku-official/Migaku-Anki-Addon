"""
The browsers whose Migaku extension is connected, and which of them the add-on's requests go to.

Cards reach Anki from every browser. Hotkeys, syntax, definitions and word audio go to one: the browser the user chose,
or the one that connected last while none was chosen or the chosen one is closed.
"""

from typing import List, Optional

CONFIG_KEY = "browser"
MESSAGE = "Migaku-Browser"

# Edge and Opera add their own part to Chrome's User-Agent. Brave and others send the same one as Chrome, so any other
# browser stays without a name until its extension sends one.
USER_AGENT_NAMES = (("Edg/", "Edge"), ("OPR/", "Opera"))

# Saved as the choice when the chosen browser has no name.
UNNAMED = ""


def name_from_user_agent(user_agent: str) -> Optional[str]:
    return next((name for part, name in USER_AGENT_NAMES if part in user_agent), None)


def name_from_message(data) -> Optional[str]:
    """
    The name in the `data` of the extension's message, or None when it has none.
    """
    name = data.get("name") if isinstance(data, dict) else None
    return (name.strip() or None) if isinstance(name, str) else None


class Browser:
    """
    A connected browser. `number` tells browsers with the same name apart, and stays the same until the browser closes
    or gets another name.
    """

    def __init__(self, connector, name: Optional[str], number: int):
        self.connector = connector
        self.name = name
        self.number = number


class Browsers:
    """
    `saved` is the name of the browser the user chose, or None before any choice, for the caller to keep for the next
    start of Anki. A browser is a new connection each time it opens, so the name is all there is to recognise it by.
    """

    def __init__(self, saved: Optional[str]):
        self.saved = saved
        self._open: List[Browser] = []
        self._chosen = None

    def connected(self) -> List[Browser]:
        """
        In the order they connected.
        """
        return list(self._open)

    def in_use(self) -> Optional[Browser]:
        """
        The browser requests go to, or None while none is connected. Of two that fit the user's choice equally well, it
        is the one that connected first, so a second one does not take over.
        """
        for fits in (lambda browser: browser is self._chosen, self._has_saved_name):
            browser = next(filter(fits, self._open), None)
            if browser:
                return browser
        return self._open[-1] if self._open else None

    def add(self, connector, name: Optional[str]) -> None:
        self._open.append(Browser(connector, name, self._free_number(name)))

    def remove(self, connector) -> None:
        self._open = [browser for browser in self._open if browser.connector is not connector]

    def rename(self, connector, name: str) -> None:
        browser = self._find(connector)
        if browser is None or browser.name == name:
            return
        browser.number = self._free_number(name)
        browser.name = name
        # Only the browser the user chose since it connected takes the choice along. One that merely fits a saved choice
        # without a name can be any browser whose name has not arrived yet.
        if browser is self._chosen:
            self.saved = name

    def choose(self, connector) -> None:
        browser = self._find(connector)
        if browser:
            self._chosen = browser
            self.saved = browser.name or UNNAMED

    def _has_saved_name(self, browser: Browser) -> bool:
        return self.saved is not None and (browser.name or UNNAMED) == self.saved

    def _find(self, connector) -> Optional[Browser]:
        return next((browser for browser in self._open if browser.connector is connector), None)

    def _free_number(self, name: Optional[str]) -> int:
        taken = {browser.number for browser in self._open if browser.name == name}
        return next(number for number in range(1, len(taken) + 2) if number not in taken)
