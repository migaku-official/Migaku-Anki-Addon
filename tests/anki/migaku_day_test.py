"""
Checks how Migaku's day, which starts at 4am, and Anki's, which starts at the user's rollover hour, line up.
Needs Anki's Python package: run it with a Python that has `anki` installed, for example
`pip install anki==26.9.4`, then `python tests/anki/migaku_day_test.py`.
"""

import importlib
import os
import sys
import tempfile
import time
import types
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from anki.collection import Collection

root = Path(__file__).parents[2]
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
sys.modules["addon"] = addon
migaku_day = importlib.import_module("addon.migaku_day")


def use_time_zone(name):
    os.environ["TZ"] = name
    time.tzset()


def anki_reading(rollover, now):
    """
    Anki's next day cutoff for a rollover hour, and the date it calls today, both read in the UTC offset in effect at
    `now`, the way Anki reads them.
    """
    offset = timezone(now.astimezone().utcoffset())
    local = now.astimezone(offset)
    cutoff = local.replace(hour=rollover, minute=0, second=0, microsecond=0)
    if cutoff <= local:
        cutoff += timedelta(days=1)
    return int(cutoff.timestamp()), (local - timedelta(hours=rollover)).date()


def migaku_ahead(rollover, now):
    cutoff, _ = anki_reading(rollover, now)
    return (migaku_day.migaku_day(now) - migaku_day.anki_day(cutoff, now)).days


# Where the two days part, at Migaku's own 4am and at each rollover hour, read as local times.
use_time_zone("UTC")
day = datetime(2026, 3, 1)
for rollover, hour, ahead in [
    (4, 3, 0),
    (4, 4, 0),
    (4, 5, 0),
    (0, 0, -1),
    (0, 2, -1),
    (0, 4, 0),
    (0, 5, 0),
    (6, 4, 1),
    (6, 5, 1),
    (6, 6, 0),
    (6, 7, 0),
    (3, 3, -1),
    (23, 22, 1),
    (23, 23, 0),
]:
    now = (day + timedelta(hours=hour)).astimezone()
    assert migaku_ahead(rollover, now) == ahead, (rollover, hour, migaku_ahead(rollover, now))

# Anki reads its cutoff in the UTC offset in effect now, so around a clock change its date is the one that reading
# gives, not the one the cutoff has in the offset of its own time.
for zone, rollover, now in [
    ("America/New_York", 0, datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)),
    ("America/New_York", 23, datetime(2026, 3, 8, 4, 0, tzinfo=timezone.utc)),
    ("America/Santiago", 0, datetime(2026, 4, 4, 3, 0, tzinfo=timezone.utc)),
    # After the clocks went forward, the day's start and its end fall in different offsets
    ("America/New_York", 0, datetime(2026, 3, 8, 8, 0, tzinfo=timezone.utc)),
]:
    use_time_zone(zone)
    cutoff, anki_today = anki_reading(rollover, now)
    assert migaku_day.anki_day(cutoff, now) == anki_today, (zone, rollover, now)

# On a day the clocks change, Migaku's day still starts 4 hours of real time after midnight's instant, as core counts
# it: at 4:30 in New York the morning the clocks go forward, only three and a half hours have passed since midnight.
use_time_zone("America/New_York")
assert migaku_day.migaku_day(datetime(2026, 3, 8, 8, 30, tzinfo=timezone.utc)) == date(2026, 3, 7)
assert migaku_day.migaku_day(datetime(2026, 3, 8, 9, 30, tzinfo=timezone.utc)) == date(2026, 3, 8)
use_time_zone("UTC")

# A last review counts whole days back from now, from the day the caller names or else Migaku's today, which is still
# the day before at 2am, and is never later than now.
real_now = migaku_day._now
try:
    for hour, days, counted_from, days_back in [
        (2, -3, None, 3),
        (2, -3, date(2026, 3, 1), 3),
        (2, 0, date(2026, 3, 1), 0),
        (5, -3, None, 3),
        (5, -3, date(2026, 3, 1), 4),
        (5, 0, date(2026, 3, 1), 1),
        (2, 0, date(2026, 3, 2), 0),
        (5, -1, date(2026, 3, 4), 0),
    ]:
        now = datetime(2026, 3, 2, hour, tzinfo=timezone.utc)
        migaku_day._now = lambda: now
        reviewed = migaku_day.time_on_migaku_day(days, counted_from)
        assert reviewed == int(now.timestamp()) - days_back * 86400, (hour, days, counted_from, reviewed)
finally:
    migaku_day._now = real_now

# A due day sent to Anki and read back is the one Migaku sent, whichever day each side is on.
col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
real_now = migaku_day._now
anki_today = migaku_day.anki_day(col.sched.day_cutoff, datetime.now(timezone.utc))
try:
    for shift in (-1, 0, 1):
        # Migaku's day `shift` days after Anki's, at noon so the hour decides nothing
        noon = datetime.combine(anki_today + timedelta(days=shift), datetime.min.time()).replace(hour=12).astimezone()
        migaku_day._now = lambda: noon
        for due in (0, 1, 40):
            in_anki = migaku_day.due_in_anki(col, due)
            assert in_anki == col.sched.today + due + shift, (shift, due, in_anki)
            assert migaku_day.migaku_days_until(col, in_anki) == due, (shift, due)
            # Counted from a day the caller names, today's date on either side makes no difference.
            for named in (-2, 0, 1):
                in_anki = migaku_day.due_in_anki(col, due, anki_today + timedelta(days=named))
                assert in_anki == col.sched.today + due + named, (shift, due, named, in_anki)
finally:
    migaku_day._now = real_now
col.close()

print("migaku_day_test passed")
