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
        self.timers = []
        self.mode = CardCreatorMode(lambda: self.stored, self.write, lambda ms, fn: self.timers.append((ms, fn)))

    def write(self, mode):
        self.stored = mode

    def fire(self, index=-1):
        self.timers[index][1]()


# Absent until an extension connects
fake = Fake()
assert fake.mode.stored() is None
assert fake.mode.uses_migaku_settings() is False

# A report is stored either way
for uses, expected in ((True, MIGAKU), (False, OLD)):
    fake = Fake()
    fake.mode.on_connected()
    fake.mode.on_report({"usesMigakuSettings": uses})
    assert fake.stored == expected, (uses, fake.stored)
    assert fake.mode.uses_migaku_settings() is uses
    # The wait ending after a report changes nothing
    fake.fire()
    assert fake.stored == expected

# No report within the wait means an older extension
fake = Fake(stored=MIGAKU)
fake.mode.on_connected()
assert fake.timers[0][0] == WAIT == 10_000
fake.fire()
assert fake.stored == OLD

# A newer extension's report does not carry over to an older one that connects after it and never reports
fake = Fake()
fake.mode.on_connected()
fake.mode.on_report({"usesMigakuSettings": True})
fake.mode.on_connected()
fake.fire()
assert fake.stored == OLD

# A report without a true or false is left out
fake = Fake(stored=OLD)
fake.mode.on_report({"usesMigakuSettings": "yes"})
fake.mode.on_report({})
fake.mode.on_report(None)
assert fake.stored == OLD

# The wait of an earlier connection says nothing about a later one that has not reported yet
fake = Fake(stored=MIGAKU)
fake.mode.on_connected()
fake.mode.on_connected()
fake.fire(0)
assert fake.stored == MIGAKU
fake.fire(1)
assert fake.stored == OLD

# A stored value this add-on does not know reads as none
fake = Fake(stored="something-new")
assert fake.mode.stored() is None

print("card_creator_mode_test passed")
