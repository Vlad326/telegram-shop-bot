"""Business rules: availability, creation, cancellation, decisions, expiry."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from core.booking.service import (
    BookingAlreadyProcessed,
    BookingNotFound,
    BookingService,
    SlotUnavailable,
)

UTC = ZoneInfo("UTC")
DAY = date(2026, 12, 7)  # Monday


async def book(
    service: BookingService,
    *,
    hour: int = 10,
    minute: int = 0,
    service_id: str = "cut",
    user_id: int = 1,
    day: date = DAY,
):
    starts_at = datetime.combine(day, time(hour, minute), tzinfo=service.timezone)
    return await service.create(
        user_id=user_id,
        username="vlad",
        full_name="Vlad",
        phone="+7 900 123-45-67",
        service_id=service_id,
        starts_at=starts_at,
    )


# Availability ---------------------------------------------------------------


async def test_available_days_covers_the_configured_horizon(
    service: BookingService,
) -> None:
    days = await service.available_days("cut")

    assert len(days) == 7
    assert days[0] == DAY
    assert days == [DAY + timedelta(days=offset) for offset in range(7)]


async def test_available_days_skips_closed_weekdays(
    make_config,
    repository,
    clock,
) -> None:
    config = make_config(
        week={
            "mon": {"open": "09:00", "close": "18:00"},
            "wed": {"open": "09:00", "close": "18:00"},
        }
    )
    service = BookingService(repository, config, clock=clock)

    days = await service.available_days("cut")

    assert days == [date(2026, 12, 7), date(2026, 12, 9)]


async def test_available_days_skips_fully_booked_days(
    make_config,
    repository,
    clock,
) -> None:
    config = make_config(
        days_ahead=2,
        week={"mon": {"open": "09:00", "close": "10:00"},
              "tue": {"open": "09:00", "close": "10:00"}},
    )
    service = BookingService(repository, config, clock=clock)
    await book(service, hour=9)

    assert await service.available_days("cut") == [date(2026, 12, 8)]


async def test_slots_cover_the_whole_working_day(service: BookingService) -> None:
    slots = await service.slots_for("cut", DAY)

    assert len(slots) == 17  # 09:00 .. 17:00 every 30 minutes, 60-minute service
    assert slots[0] == datetime(2026, 12, 7, 9, 0, tzinfo=UTC)
    assert slots[-1] == datetime(2026, 12, 7, 17, 0, tzinfo=UTC)


async def test_slots_for_closed_day_are_empty(make_config, repository, clock) -> None:
    config = make_config(week={"mon": {"open": "09:00", "close": "18:00"}})
    service = BookingService(repository, config, clock=clock)

    assert await service.slots_for("cut", date(2026, 12, 8)) == []


async def test_slots_outside_the_horizon_are_empty(service: BookingService) -> None:
    assert await service.slots_for("cut", DAY - timedelta(days=1)) == []
    assert await service.slots_for("cut", DAY + timedelta(days=7)) == []


async def test_min_lead_time_hides_too_early_slots(
    make_config,
    repository,
    clock,
) -> None:
    config = make_config(min_lead_minutes=120)
    service = BookingService(repository, config, clock=clock)

    slots = await service.slots_for("cut", DAY)

    assert slots[0] == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    assert datetime(2026, 12, 7, 9, 0, tzinfo=UTC) not in slots


async def test_slots_are_timezone_aware(make_config, repository, clock) -> None:
    config = make_config(timezone="Europe/Moscow")
    clock.now = datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("Europe/Moscow"))
    service = BookingService(repository, config, clock=clock)

    slots = await service.slots_for("cut", DAY)

    assert slots[0].utcoffset() == timedelta(hours=3)


# Creation -------------------------------------------------------------------


async def test_create_stores_a_pending_request(service: BookingService) -> None:
    booking = await book(service, hour=10)

    assert booking.status == "pending"
    assert booking.user_id == 1
    assert booking.username == "vlad"
    assert booking.service_id == "cut"
    assert booking.service_name == "Haircut"
    assert booking.price == "1000 RUB"
    assert booking.duration_minutes == 60
    assert booking.starts_at == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


async def test_auto_confirm_creates_confirmed_bookings(
    make_config,
    repository,
    clock,
) -> None:
    config = make_config(auto_confirm=True)
    service = BookingService(repository, config, clock=clock)

    booking = await book(service)

    assert booking.status == "confirmed"


async def test_create_rejects_unknown_service(service: BookingService) -> None:
    with pytest.raises(BookingNotFound):
        await book(service, service_id="massage")


async def test_create_rejects_a_taken_slot(service: BookingService) -> None:
    first = await book(service, hour=10)

    with pytest.raises(SlotUnavailable):
        await book(service, hour=10, user_id=2)

    active = await service.bookings_for_day(DAY)
    assert [booking.id for booking in active] == [first.id]


async def test_create_rejects_an_overlapping_booking(service: BookingService) -> None:
    await book(service, hour=10)  # 10:00-11:00

    with pytest.raises(SlotUnavailable):
        await book(service, hour=10, minute=30, service_id="trim")


async def test_create_rejects_times_outside_working_hours(
    service: BookingService,
) -> None:
    with pytest.raises(SlotUnavailable):
        await book(service, hour=20)


async def test_create_rejects_a_time_in_the_past(
    service: BookingService,
    clock,
) -> None:
    clock.now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)

    with pytest.raises(SlotUnavailable):
        await book(service, hour=10)


async def test_naive_datetimes_are_treated_as_shop_local(
    service: BookingService,
) -> None:
    booking = await service.create(
        user_id=1,
        username=None,
        full_name="Vlad",
        phone="+7 900 123-45-67",
        service_id="cut",
        starts_at=datetime(2026, 12, 7, 10, 0),
    )

    assert booking.starts_at == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


async def test_utc_input_is_converted_to_shop_time(
    make_config,
    repository,
    clock,
) -> None:
    moscow = ZoneInfo("Europe/Moscow")
    config = make_config(timezone="Europe/Moscow")
    clock.now = datetime(2026, 12, 7, 8, 0, tzinfo=moscow)
    service = BookingService(repository, config, clock=clock)

    booking = await service.create(
        user_id=1,
        username=None,
        full_name="Vlad",
        phone="+7 900 123-45-67",
        service_id="cut",
        starts_at=datetime(2026, 12, 7, 7, 0, tzinfo=UTC),  # 10:00 in Moscow
    )

    assert booking.starts_at == datetime(2026, 12, 7, 7, 0, tzinfo=UTC)


# Customer cancellation ------------------------------------------------------


async def test_customer_can_cancel_and_the_slot_frees_up(
    service: BookingService,
) -> None:
    booking = await book(service, hour=10)

    cancelled = await service.cancel(booking.id, user_id=1)

    assert cancelled.status == "cancelled"
    assert datetime(2026, 12, 7, 10, 0, tzinfo=UTC) in await service.slots_for(
        "cut", DAY
    )
    rebooked = await book(service, hour=10, user_id=2)
    assert rebooked.id != booking.id


async def test_customer_cannot_cancel_someone_elses_booking(
    service: BookingService,
) -> None:
    booking = await book(service, hour=10)

    with pytest.raises(BookingNotFound):
        await service.cancel(booking.id, user_id=2)


async def test_customer_cannot_cancel_twice(service: BookingService) -> None:
    booking = await book(service, hour=10)
    await service.cancel(booking.id, user_id=1)

    with pytest.raises(BookingAlreadyProcessed):
        await service.cancel(booking.id, user_id=1)


async def test_customer_cannot_cancel_after_the_start(
    service: BookingService,
    clock,
) -> None:
    booking = await book(service, hour=10)
    clock.now = datetime(2026, 12, 7, 10, 30, tzinfo=UTC)

    with pytest.raises(BookingNotFound):
        await service.cancel(booking.id, user_id=1)


async def test_cancel_unknown_booking_raises(service: BookingService) -> None:
    with pytest.raises(BookingNotFound):
        await service.cancel(999, user_id=1)


# Admin tools ----------------------------------------------------------------


async def test_admin_can_cancel_a_booking(service: BookingService) -> None:
    booking = await book(service, hour=10)

    cancelled = await service.admin_cancel(booking.id)

    assert cancelled.status == "cancelled"
    with pytest.raises(BookingAlreadyProcessed):
        await service.admin_cancel(booking.id)
    with pytest.raises(BookingNotFound):
        await service.admin_cancel(999)


async def test_admin_can_confirm_a_pending_booking(service: BookingService) -> None:
    booking = await book(service, hour=10)

    confirmed = await service.decide(booking.id, "confirmed")

    assert confirmed.status == "confirmed"


async def test_admin_can_decline_a_pending_booking(service: BookingService) -> None:
    booking = await book(service, hour=10)

    declined = await service.decide(booking.id, "declined")

    assert declined.status == "declined"


async def test_processed_bookings_cannot_be_decided_again(
    service: BookingService,
) -> None:
    booking = await book(service, hour=10)
    await service.decide(booking.id, "confirmed")

    with pytest.raises(BookingAlreadyProcessed):
        await service.decide(booking.id, "declined")


async def test_decide_unknown_booking_raises(service: BookingService) -> None:
    with pytest.raises(BookingNotFound):
        await service.decide(999, "confirmed")


async def test_decide_rejects_unsupported_status(service: BookingService) -> None:
    booking = await book(service, hour=10)

    with pytest.raises(ValueError):
        await service.decide(booking.id, "pending")


# Expiry ---------------------------------------------------------------------


async def test_stale_pending_requests_expire(
    make_config,
    repository,
    clock,
) -> None:
    config = make_config(pending_ttl_minutes=30)
    service = BookingService(repository, config, clock=clock)
    booking = await book(service, hour=10)

    clock.advance(minutes=29)
    assert await service.expire_stale_pending() == []
    assert (await service.upcoming_for(1))[0].status == "pending"

    clock.advance(minutes=2)
    expired = await service.expire_stale_pending()
    assert [item.id for item in expired] == [booking.id]
    assert expired[0].status == "expired"

    # Expiry is not repeated for the same booking.
    assert await service.expire_stale_pending() == []


async def test_expiry_is_disabled_when_ttl_is_null(service: BookingService) -> None:
    await book(service, hour=10)

    assert await service.expire_stale_pending() == []


# Queries --------------------------------------------------------------------


async def test_upcoming_for_returns_only_the_users_future_bookings(
    service: BookingService,
    clock,
) -> None:
    mine_early = await book(service, hour=10)
    mine_late = await book(service, hour=11)
    await book(service, hour=12, user_id=2)
    cancelled = await book(service, hour=13)
    await service.cancel(cancelled.id, user_id=1)

    upcoming = await service.upcoming_for(1)
    assert [booking.id for booking in upcoming] == [mine_early.id, mine_late.id]

    clock.now = datetime(2026, 12, 7, 10, 30, tzinfo=UTC)
    assert [booking.id for booking in await service.upcoming_for(1)] == [
        mine_late.id
    ]


async def test_bookings_for_day_filters_by_day_and_status(
    service: BookingService,
) -> None:
    today = await book(service, hour=10)
    tomorrow = await book(service, hour=10, day=date(2026, 12, 8))
    await service.cancel(tomorrow.id, user_id=1)

    assert [booking.id for booking in await service.bookings_for_day(DAY)] == [
        today.id
    ]


async def test_pending_bookings_are_ordered_and_limited(
    service: BookingService,
) -> None:
    first = await book(service, hour=10)
    second = await book(service, hour=11)
    await book(service, hour=12)

    assert [booking.id for booking in await service.pending_bookings(limit=2)] == [
        first.id,
        second.id,
    ]


async def test_upcoming_bookings_are_paginated(service: BookingService) -> None:
    await book(service, hour=10)
    await book(service, hour=11)
    third = await book(service, hour=12)

    page = await service.upcoming_bookings(limit=2, offset=2)

    assert [booking.id for booking in page] == [third.id]


async def test_find_service(service: BookingService) -> None:
    assert service.find_service("cut") is not None
    assert service.find_service("massage") is None
