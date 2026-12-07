"""Booking use-cases: availability, creation, cancellation and decisions.

This layer knows the shop schedule and business rules but nothing about
Telegram or SQL specifics, which makes it easy to reason about and to test.
"""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date, datetime, time, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

from core.booking.models import Booking, BookingStatus
from core.booking.repository import BookingRepository
from core.booking.slots import generate_slots
from core.config import WEEKDAY_KEYS, Service, ShopConfig


class BookingError(Exception):
    """Base class for expected booking failures."""


class SlotUnavailable(BookingError):
    """The requested time is outside the schedule or already taken."""


class BookingNotFound(BookingError):
    """No booking with such id, or it does not belong to the user."""


class BookingAlreadyProcessed(BookingError):
    """The booking is not pending anymore."""


class BookingService:
    def __init__(
        self,
        repository: BookingRepository,
        config: ShopConfig,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._config = config
        self._tz = ZoneInfo(config.schedule.timezone)
        self._clock = clock or (lambda: datetime.now(self._tz))
        # Serializes the availability check and the insert, so two users
        # cannot take overlapping slots in the same bot process.
        self._create_lock = asyncio.Lock()

    @property
    def timezone(self) -> ZoneInfo:
        return self._tz

    def find_service(self, service_id: str) -> Service | None:
        return next(
            (service for service in self._config.services if service.id == service_id),
            None,
        )

    async def available_days(self, service_id: str) -> list[date]:
        """Days within the booking horizon that have at least one free slot."""
        service = self._required_service(service_id)
        now = self._now()
        not_before = now + timedelta(minutes=self._config.schedule.min_lead_minutes)
        today = now.date()
        horizon = today + timedelta(days=self._config.schedule.days_ahead)

        bookings = await self._repository.list_active_between(
            datetime.combine(today, time.min, tzinfo=self._tz),
            datetime.combine(horizon, time.min, tzinfo=self._tz),
        )
        busy = self._busy_intervals(bookings)

        days: list[date] = []
        for offset in range(self._config.schedule.days_ahead):
            day = today + timedelta(days=offset)
            slots = self._slots_for_day(service, day, not_before, busy)
            if slots:
                days.append(day)
        return days

    async def slots_for(self, service_id: str, day: date) -> list[datetime]:
        """Free start times for a service on a given local day."""
        service = self._required_service(service_id)
        now = self._now()
        today = now.date()
        if day < today or day >= today + timedelta(days=self._config.schedule.days_ahead):
            return []

        day_start = datetime.combine(day, time.min, tzinfo=self._tz)
        day_end = day_start + timedelta(days=1)
        bookings = await self._repository.list_active_between(day_start, day_end)
        not_before = now + timedelta(minutes=self._config.schedule.min_lead_minutes)
        return self._slots_for_day(service, day, not_before, self._busy_intervals(bookings))

    async def create(
        self,
        *,
        user_id: int,
        username: str | None,
        full_name: str,
        phone: str,
        service_id: str,
        starts_at: datetime,
    ) -> Booking:
        service = self._required_service(service_id)
        local_start = self._as_local(starts_at)

        # The check and the insert must be atomic: otherwise two confirmations
        # arriving at the same moment could both pass the check.
        async with self._create_lock:
            # Re-check availability right before writing: the user may have
            # spent a few minutes on the confirmation screen.
            slots = await self.slots_for(service_id, local_start.date())
            if local_start not in slots:
                raise SlotUnavailable

            try:
                return await self._repository.create(
                    user_id=user_id,
                    username=username,
                    full_name=full_name,
                    phone=phone,
                    service_id=service.id,
                    service_name=service.name,
                    price=service.price,
                    starts_at=local_start,
                    duration_minutes=service.duration_minutes,
                    created_at=self._now(),
                    status="confirmed" if self._config.booking.auto_confirm else "pending",
                )
            except sqlite3.IntegrityError as error:
                # The partial unique index lost the race for this exact start.
                raise SlotUnavailable from error

    async def upcoming_for(self, user_id: int) -> list[Booking]:
        return await self._repository.list_user_upcoming(user_id, self._now())

    async def bookings_for_day(self, day: date) -> list[Booking]:
        """Active (pending or confirmed) bookings for one local day."""
        start = datetime.combine(day, time.min, tzinfo=self._tz)
        return await self._repository.list_active_between(start, start + timedelta(days=1))

    async def pending_bookings(self, limit: int = 20) -> list[Booking]:
        return await self._repository.list_pending(limit)

    async def upcoming_bookings(
        self,
        limit: int,
        offset: int = 0,
    ) -> list[Booking]:
        """Active bookings from now on, ordered by start time."""
        return await self._repository.list_active_upcoming(
            self._now(),
            limit,
            offset,
        )

    async def cancel(self, booking_id: int, user_id: int) -> Booking:
        booking = await self._repository.get(booking_id)
        if booking is None or booking.user_id != user_id:
            raise BookingNotFound
        if booking.status not in ("pending", "confirmed"):
            raise BookingAlreadyProcessed
        if booking.starts_at <= self._now():
            raise BookingNotFound

        updated = await self._repository.transition(
            booking_id,
            "cancelled",
            ("pending", "confirmed"),
        )
        if updated is None:
            raise BookingAlreadyProcessed
        return updated

    async def admin_cancel(self, booking_id: int) -> Booking:
        """Cancel a booking on behalf of the shop."""
        booking = await self._repository.get(booking_id)
        if booking is None:
            raise BookingNotFound
        if booking.status not in ("pending", "confirmed"):
            raise BookingAlreadyProcessed

        updated = await self._repository.transition(
            booking_id,
            "cancelled",
            ("pending", "confirmed"),
        )
        if updated is None:
            raise BookingAlreadyProcessed
        return updated

    async def decide(self, booking_id: int, status: BookingStatus) -> Booking:
        """Apply an admin decision; only pending bookings can be decided."""
        if status not in ("confirmed", "declined"):
            raise ValueError(f"unsupported decision: {status}")

        booking = await self._repository.get(booking_id)
        if booking is None:
            raise BookingNotFound
        if booking.status != "pending":
            raise BookingAlreadyProcessed

        updated = await self._repository.transition(booking_id, status, ("pending",))
        if updated is None:
            raise BookingAlreadyProcessed
        return updated

    async def expire_stale_pending(self) -> list[Booking]:
        """Cancel unconfirmed requests older than the configured TTL."""
        ttl = self._config.booking.pending_ttl_minutes
        if ttl is None:
            return []

        cutoff = self._now() - timedelta(minutes=ttl)
        stale = await self._repository.list_pending_older_than(cutoff)

        expired: list[Booking] = []
        for booking in stale:
            updated = await self._repository.transition(
                booking.id,
                "expired",
                ("pending",),
            )
            if updated is not None:
                expired.append(updated)
        return expired

    def _now(self) -> datetime:
        now = self._clock()
        return self._as_local(now)

    def _as_local(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=self._tz)
        return value.astimezone(self._tz)

    def _required_service(self, service_id: str) -> Service:
        service = self.find_service(service_id)
        if service is None:
            raise BookingNotFound(f"unknown service: {service_id}")
        return service

    def _slots_for_day(
        self,
        service: Service,
        day: date,
        not_before: datetime,
        busy: list[tuple[datetime, datetime]],
    ) -> list[datetime]:
        return generate_slots(
            day=day,
            day_schedule=self._config.schedule.week.get(WEEKDAY_KEYS[day.weekday()]),
            duration_minutes=service.duration_minutes,
            step_minutes=self._config.schedule.slot_step_minutes,
            tz=self._tz,
            not_before=not_before,
            busy=busy,
        )

    @staticmethod
    def _busy_intervals(bookings: list[Booking]) -> list[tuple[datetime, datetime]]:
        return [
            (booking.starts_at, booking.starts_at + timedelta(minutes=booking.duration_minutes))
            for booking in bookings
        ]


__all__ = [
    "BookingAlreadyProcessed",
    "BookingError",
    "BookingNotFound",
    "BookingService",
    "SlotUnavailable",
]
