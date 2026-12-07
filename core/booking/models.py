"""Domain models for bookings."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

BookingStatus = Literal["pending", "confirmed", "declined", "cancelled", "expired"]


@dataclass(frozen=True, slots=True)
class Booking:
    id: int
    user_id: int
    username: str | None
    full_name: str
    phone: str
    service_id: str
    service_name: str
    price: str
    # Always stored and returned as timezone-aware UTC.
    starts_at: datetime
    duration_minutes: int
    status: BookingStatus
    created_at: datetime
