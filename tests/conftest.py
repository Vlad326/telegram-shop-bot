"""Shared pytest fixtures.

The fixtures here build a fully validated ``ShopConfig`` with a predictable
schedule, a real SQLite repository in ``tmp_path`` and a controllable clock, so
tests never depend on the machine's date, timezone or an existing database.
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from core.booking.repository import SQLiteBookingRepository
from core.booking.service import BookingService
from core.config import ShopConfig

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIGS_DIR = PROJECT_ROOT / "configs"

#: Monday through Sunday, open 09:00-18:00. Keeps slot math easy to reason about.
ALL_WEEK = {
    day: {"open": "09:00", "close": "18:00"}
    for day in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
}

#: Two services with round durations: 60 and 30 minutes.
DEFAULT_SERVICES = [
    {"id": "cut", "name": "Haircut", "price": "1000 RUB", "duration_minutes": 60},
    {"id": "trim", "name": "Trim", "price": "500 RUB", "duration_minutes": 30},
]


@pytest.fixture(scope="session")
def config_template() -> dict:
    """A real bundled config, used as the base for the factory below."""
    return json.loads((CONFIGS_DIR / "barbershop.json").read_text(encoding="utf-8"))


@pytest.fixture
def make_config(config_template):
    """Build a validated config, overriding only what a test cares about."""

    def _make(
        *,
        timezone: str = "UTC",
        week: dict | None = None,
        services: list[dict] | None = None,
        days_ahead: int = 7,
        slot_step_minutes: int = 30,
        min_lead_minutes: int = 0,
        auto_confirm: bool = False,
        pending_ttl_minutes: int | None = None,
    ) -> ShopConfig:
        data = copy.deepcopy(config_template)
        data["schedule"] = {
            "timezone": timezone,
            "slot_step_minutes": slot_step_minutes,
            "days_ahead": days_ahead,
            "min_lead_minutes": min_lead_minutes,
            "week": copy.deepcopy(ALL_WEEK if week is None else week),
        }
        data["booking"] = {
            "auto_confirm": auto_confirm,
            "pending_ttl_minutes": pending_ttl_minutes,
        }
        data["services"] = copy.deepcopy(
            DEFAULT_SERVICES if services is None else services
        )
        return ShopConfig.model_validate(data)

    return _make


@pytest.fixture
def config(make_config) -> ShopConfig:
    return make_config()


class Clock:
    """A clock that only moves when a test tells it to."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> datetime:
        self.now += timedelta(**kwargs)
        return self.now


@pytest.fixture
def clock() -> Clock:
    # Monday, 2026-12-07, 08:00 UTC: before opening, so the whole day is bookable.
    return Clock(datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("UTC")))


@pytest.fixture
async def repository(tmp_path) -> SQLiteBookingRepository:
    repo = SQLiteBookingRepository(tmp_path / "bookings.db")
    await repo.init()
    return repo


@pytest.fixture
def service(repository, config, clock) -> BookingService:
    """A booking service wired to the isolated database and the fake clock."""
    return BookingService(repository, config, clock)
