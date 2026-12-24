import importlib.util
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location(
    "card_creator_mode", root / "src" / "migaku_connection" / "card_creator_mode.py"
)
card_creator_mode = importlib.util.module_from_spec(spec)
spec.loader.exec_module(card_creator_mode)

CardCreatorMode = card_creator_mode.CardCreatorMode
OLD, MIGAKU, WAIT = card_creator_mode.OLD, card_creator_mode.MIGAKU, card_creator_mode.REPORT_WAIT_MS


class Fake:
    """
    A stored mode and the timers started, which a test fires by hand.
    """

    def __init__(self, stored=None):
        self.stored = stored
        self.timers = {}
        self.mode = CardCreatorMode(lambda: self.stored, self.write, self.start_timer)

    def write(self, mode):
        self.stored = mode

    def start_timer(self, ms, callback):
        assert ms == WAIT == 10_000
        self.timers[self.connecting] = callback

    def connect(self, browser, in_use=True):
        self.connecting = browser
        self.mode.on_connected(browser)
        if in_use:
            self.mode.on_browser_in_use(browser)

    def report(self, browser, uses):
        self.mode.on_report(browser, {"usesMigakuSettings": uses})


# Absent until an extension connects
fake = Fake()
assert fake.mode.stored() is None
assert fake.mode.uses_migaku_settings() is False

# A report is stored either way
for uses, expected in ((True, MIGAKU), (False, OLD)):
    fake = Fake()
    fake.connect("a")
    fake.report("a", uses)
    assert fake.stored == expected, (uses, fake.stored)
    assert fake.mode.uses_migaku_settings() is uses
    # The wait ending after a report changes nothing
    fake.timers["a"]()
    assert fake.stored == expected

# No report within the wait means an older extension
fake = Fake(stored=MIGAKU)
fake.connect("a")
assert fake.stored == MIGAKU
fake.timers["a"]()
assert fake.stored == OLD

# A newer extension's report does not carry over to an older one that connects after it and never reports
fake = Fake()
fake.connect("a")
fake.report("a", True)
fake.connect("b")
fake.timers["b"]()
assert fake.stored == OLD

# A report without a true or false is left out
fake = Fake(stored=OLD)
fake.connect("a")
fake.report("a", "yes")
fake.mode.on_report("a", {})
fake.mode.on_report("a", None)
assert fake.stored == OLD

# The wait of an earlier connection says nothing about a later one that has not reported yet
fake = Fake(stored=MIGAKU)
fake.connect("a")
fake.connect("b")
fake.timers["a"]()
assert fake.stored == MIGAKU
fake.timers["b"]()
assert fake.stored == OLD

# With several browsers the one in use counts, and its mode is known at once when the user switches to it
fake = Fake()
fake.connect("a")
fake.report("a", True)
fake.connect("b", in_use=False)
fake.report("b", False)
assert fake.stored == MIGAKU
fake.mode.on_browser_in_use("b")
assert fake.stored == OLD
fake.report("a", True)
assert fake.stored == OLD

# The mode stays when the last browser closes, also when its wait was still running
fake = Fake(stored=MIGAKU)
fake.connect("a")
fake.mode.on_disconnected("a")
fake.timers["a"]()
fake.mode.on_browser_in_use(None)
assert fake.stored == MIGAKU

# A stored value this add-on does not know reads as none
fake = Fake(stored="something-new")
assert fake.mode.stored() is None

print("card_creator_mode_test passed")
