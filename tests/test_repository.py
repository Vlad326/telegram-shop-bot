"""Repository contract tests against a real SQLite database."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from core.booking.repository import SQLiteBookingRepository

UTC = UTC
START = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def booking_kwargs(**overrides: Any) -> dict[str, Any]:
    """Valid ``create()`` arguments, with a one-day-old ``created_at``."""
    data: dict[str, Any] = {
        "user_id": 1,
        "username": "vlad",
        "full_name": "Vlad",
        "phone": "+7 900 123-45-67",
        "service_id": "cut",
        "service_name": "Haircut",
        "price": "1000 RUB",
        "starts_at": START,
        "duration_minutes": 60,
        "created_at": START - timedelta(days=1),
    }
    data.update(overrides)
    return data


async def test_init_is_idempotent(tmp_path) -> None:
    repo = SQLiteBookingRepository(tmp_path / "bookings.db")

    await repo.init()
    await repo.init()

    assert (tmp_path / "bookings.db").exists()


async def test_create_and_get_roundtrip(repository: SQLiteBookingRepository) -> None:
    created = await repository.create(**booking_kwargs())

    fetched = await repository.get(created.id)

    assert fetched == created
    assert created.id > 0
    assert created.status == "pending"
    assert created.starts_at == START
    assert created.starts_at.utcoffset() == timedelta(0)


async def test_created_at_is_used_for_expiry_queries(
    repository: SQLiteBookingRepository,
) -> None:
    created_at = START - timedelta(minutes=90)
    booking = await repository.create(**booking_kwargs(created_at=created_at))

    stale = await repository.list_pending_older_than(START - timedelta(hours=1))

    assert [item.id for item in stale] == [booking.id]


async def test_duplicate_active_start_is_rejected_by_the_index(
    repository: SQLiteBookingRepository,
) -> None:
    await repository.create(**booking_kwargs())

    with pytest.raises(sqlite3.IntegrityError):
        await repository.create(**booking_kwargs(user_id=2))


async def test_cancelling_frees_the_start_time(
    repository: SQLiteBookingRepository,
) -> None:
    first = await repository.create(**booking_kwargs())
    await repository.transition(first.id, "cancelled", ("pending",))

    second = await repository.create(**booking_kwargs(user_id=2))

    assert second.status == "pending"
    assert second.id != first.id


async def test_transition_only_from_allowed_statuses(
    repository: SQLiteBookingRepository,
) -> None:
    booking = await repository.create(**booking_kwargs())

    declined = await repository.transition(booking.id, "declined", ("pending",))
    assert declined is not None
    assert declined.status == "declined"

    # A declined booking cannot be confirmed or cancelled afterwards.
    assert await repository.transition(booking.id, "confirmed", ("pending",)) is None
    stored = await repository.get(booking.id)
    assert stored is not None
    assert stored.status == "declined"


async def test_transition_unknown_booking_returns_none(
    repository: SQLiteBookingRepository,
) -> None:
    assert await repository.transition(999, "cancelled", ("pending",)) is None


async def test_get_unknown_booking_returns_none(
    repository: SQLiteBookingRepository,
) -> None:
    assert await repository.get(999) is None


async def test_list_active_between_uses_half_open_interval(
    repository: SQLiteBookingRepository,
) -> None:
    on_start = await repository.create(**booking_kwargs())
    inside = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(hours=1))
    )
    declined = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(minutes=30))
    )
    await repository.transition(declined.id, "declined", ("pending",))

    active = await repository.list_active_between(
        START,
        START + timedelta(hours=2),
    )

    assert [booking.id for booking in active] == [on_start.id, inside.id]

    # The end of the interval is exclusive.
    assert await repository.list_active_between(START, START) == []


async def test_list_pending_is_ordered_and_limited(
    repository: SQLiteBookingRepository,
) -> None:
    late = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(hours=2))
    )
    early = await repository.create(**booking_kwargs())
    middle = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(hours=1))
    )

    pending = await repository.list_pending(limit=2)

    assert [booking.id for booking in pending] == [early.id, middle.id]
    assert await repository.list_pending(limit=10) == [
        early,
        middle,
        late,
    ]


async def test_list_active_upcoming_supports_pagination(
    repository: SQLiteBookingRepository,
) -> None:
    first = await repository.create(**booking_kwargs())
    second = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(hours=1))
    )
    third = await repository.create(
        **booking_kwargs(starts_at=START + timedelta(hours=2))
    )
    past = await repository.create(
        **booking_kwargs(starts_at=START - timedelta(hours=5))
    )

    page = await repository.list_active_upcoming(START, limit=2, offset=2)

    assert [booking.id for booking in page] == [third.id]
    assert [b.id for b in await repository.list_active_upcoming(START, 10)] == [
        first.id,
        second.id,
        third.id,
    ]
    assert past.id not in [
        booking.id for booking in await repository.list_active_upcoming(START, 10)
    ]


async def test_list_user_upcoming_filters_by_user_and_time(
    repository: SQLiteBookingRepository,
) -> None:
    mine = await repository.create(**booking_kwargs(user_id=1))
    await repository.create(
        **booking_kwargs(user_id=2, starts_at=START + timedelta(hours=2))
    )
    await repository.create(
        **booking_kwargs(user_id=1, starts_at=START - timedelta(hours=1))
    )
    cancelled = await repository.create(
        **booking_kwargs(user_id=1, starts_at=START + timedelta(hours=3))
    )
    await repository.transition(cancelled.id, "cancelled", ("pending",))

    upcoming = await repository.list_user_upcoming(user_id=1, now=START)

    assert [booking.id for booking in upcoming] == [mine.id]
