"""Injectable clock.

All business logic (due dates, overdue checks, escalation timers, "today" lists) asks this
module for the time. In demo mode the date is anchored to DEMO_TODAY while the time of day
follows the wall clock, so the demo behaves identically on any calendar day.

Datetimes are naive and represent India Standard Time throughout the app.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Protocol

IST = timezone(timedelta(hours=5, minutes=30))


class Clock(Protocol):
    def now(self) -> datetime: ...

    def today(self) -> date: ...


class DemoClock:
    """Date fixed to an anchor day; time of day taken from the real IST wall clock."""

    def __init__(self, anchor: date) -> None:
        self.anchor = anchor

    def now(self) -> datetime:
        wall = datetime.now(UTC).astimezone(IST)
        return datetime.combine(self.anchor, wall.time().replace(tzinfo=None))

    def today(self) -> date:
        return self.anchor


class FixedClock:
    """Fully frozen clock for tests; advance() moves it forward."""

    def __init__(self, at: datetime) -> None:
        self._now = at

    def now(self) -> datetime:
        return self._now

    def today(self) -> date:
        return self._now.date()

    def advance(self, **kwargs: float) -> None:
        self._now = self._now + timedelta(**kwargs)


_clock: Clock | None = None


def get_clock() -> Clock:
    global _clock
    if _clock is None:
        from poshan.core.config import get_settings

        _clock = DemoClock(get_settings().demo_today)
    return _clock


def set_clock(clock: Clock | None) -> None:
    global _clock
    _clock = clock


def at_morning(d: date, hour: int = 9) -> datetime:
    return datetime.combine(d, time(hour, 0))
