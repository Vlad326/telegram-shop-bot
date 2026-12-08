"""Unit tests for the pure slot generator."""

from __future__ import annotations

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from core.booking.slots import generate_slots
from core.config import DaySchedule

TZ = ZoneInfo("UTC")
DAY = date(2026, 12, 10)
DAY_SCHEDULE = DaySchedule(open="10:00", close="13:00")


def at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), tzinfo=TZ)


def slots(**overrides: object) -> list[datetime]:
    """Call ``generate_slots`` with sensible defaults for ``DAY``."""
    params: dict[str, object] = {
        "day": DAY,
        "day_schedule": DAY_SCHEDULE,
        "duration_minutes": 60,
        "step_minutes": 60,
        "tz": TZ,
        "not_before": at(0),
        "busy": (),
    }
    params.update(overrides)
    return generate_slots(**params)  # type: ignore[arg-type]


def test_closed_day_has_no_slots() -> None:
    assert slots(day_schedule=None) == []


def test_slots_start_on_the_hour_and_fit_working_hours() -> None:
    assert slots() == [at(10), at(11), at(12)]


def test_service_must_end_before_closing() -> None:
    # 90-minute service in a 10:00-13:00 window: the last start is 11:30.
    assert slots(duration_minutes=90, step_minutes=30) == [
        at(10),
        at(10, 30),
        at(11),
        at(11, 30),
    ]


def test_step_smaller_than_duration_yields_overlapping_candidates() -> None:
    assert slots(step_minutes=30) == [
        at(10),
        at(10, 30),
        at(11),
        at(11, 30),
        at(12),
    ]


def test_step_that_does_not_divide_the_window() -> None:
    # 45-minute step, 60-minute service, closing at 13:00.
    assert slots(step_minutes=45) == [at(10), at(10, 45), at(11, 30)]


def test_not_before_is_inclusive() -> None:
    assert slots(not_before=at(10, 30)) == [at(11), at(12)]


def test_booking_ending_exactly_at_slot_start_does_not_block_it() -> None:
    assert slots(busy=[(at(9), at(10))]) == [at(10), at(11), at(12)]


def test_booking_starting_exactly_at_slot_end_does_not_block_it() -> None:
    assert slots(busy=[(at(11), at(12))]) == [at(10), at(12)]


def test_overlapping_booking_removes_every_intersecting_slot() -> None:
    # 10:30-11:30 overlaps the 10:00-11:00 and 11:00-12:00 slots but not 12:00.
    assert slots(busy=[(at(10, 30), at(11, 30))]) == [at(12)]


def test_multiple_bookings_are_all_respected() -> None:
    assert slots(busy=[(at(10), at(10, 30)), (at(12), at(13))]) == [at(11)]


def test_duration_longer_than_the_working_day_yields_nothing() -> None:
    assert slots(duration_minutes=240) == []


def test_day_schedule_rejects_inverted_or_empty_window() -> None:
    with pytest.raises(ValueError):
        DaySchedule(open="18:00", close="09:00")
    with pytest.raises(ValueError):
        DaySchedule(open="10:00", close="10:00")
