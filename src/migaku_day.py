"""
Moves due days between Migaku and Anki, which count days from different hours.

Migaku's day starts at 4am and Anki's at the user's "next day starts at" hour, so between the two hours they are on
different dates. A card sent to Anki and one read back from it keep the date Migaku meant.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

from anki.collection import Collection

MIGAKU_DAY_START_HOUR = 4


def due_in_anki(col: Collection, migaku_due: int, counted_from: Optional[date] = None) -> int:
    """
    Anki's day number for the day `migaku_due` days after Migaku's day `counted_from`, which is Migaku's today when left
    out.
    """
    today, days_ahead = _today_and_days_ahead(col, counted_from)
    return today + migaku_due + days_ahead


def time_on_migaku_day(migaku_days: int, counted_from: Optional[date] = None) -> int:
    """
    A time in epoch seconds for the day `migaku_days` days after Migaku's day `counted_from`, which is Migaku's today
    when left out. It is whole days of 24 hours before now, as Anki counts the days since a review, and never later than
    now. Close to 4am, a clock change in between can put it on the day beside the one asked for.
    """
    now = _now()
    if counted_from is not None:
        migaku_days += (counted_from - migaku_day(now)).days
    return int(now.timestamp()) + min(migaku_days, 0) * 86400


def migaku_days_until(col: Collection, anki_due: int) -> int:
    """
    How many days after Migaku's today Anki's day number `anki_due` falls: the reverse of `due_in_anki`.
    """
    today, days_ahead = _today_and_days_ahead(col)
    return anki_due - today - days_ahead


def migaku_day(now: datetime) -> date:
    """
    Migaku's date at `now`: the local date 4 hours of real time earlier, the way core counts it, so on a day the
    clocks change its day still starts 4 hours after midnight's instant.
    """
    return (now.astimezone(timezone.utc) - timedelta(hours=MIGAKU_DAY_START_HOUR)).astimezone().date()


def anki_day(day_cutoff: int, now: datetime) -> date:
    """
    Anki's date, from the time its current day ends, read in the UTC offset in effect at `now`, as Anki reads it.
    """
    return datetime.fromtimestamp(day_cutoff - 86400, timezone(now.astimezone().utcoffset())).date()


def _today_and_days_ahead(col: Collection, day: Optional[date] = None) -> Tuple[int, int]:
    """
    Anki's day number, and how many days `day`, or else Migaku's today, is ahead of Anki's date, from one reading of the
    clock and of Anki's day, so the two never come from different days.
    """
    timing = col.sched._timing_today()
    now = _now()
    return timing.days_elapsed, ((day or migaku_day(now)) - anki_day(timing.next_day_at, now)).days


def _now() -> datetime:
    return datetime.now(timezone.utc)
