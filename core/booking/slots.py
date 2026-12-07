"""Pure slot calculation, independent from Telegram and the database."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Sequence
from zoneinfo import ZoneInfo

from core.config import DaySchedule


def generate_slots(
    *,
    day: date,
    day_schedule: DaySchedule | None,
    duration_minutes: int,
    step_minutes: int,
    tz: ZoneInfo,
    not_before: datetime,
    busy: Sequence[tuple[datetime, datetime]],
) -> list[datetime]:
    """Return available start times for one day, in the shop timezone.

    A slot is offered when the whole service fits into working hours, starts no
    earlier than ``not_before`` and does not intersect any active booking.
    """
    if day_schedule is None:
        return []

    open_at = datetime.combine(day, day_schedule.open, tzinfo=tz)
    close_at = datetime.combine(day, day_schedule.close, tzinfo=tz)
    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=step_minutes)

    slots: list[datetime] = []
    cursor = open_at
    while cursor + duration <= close_at:
        slot_end = cursor + duration
        is_free = all(
            not (cursor < busy_end and slot_end > busy_start)
            for busy_start, busy_end in busy
        )
        if cursor >= not_before and is_free:
            slots.append(cursor)
        cursor += step
    return slots
