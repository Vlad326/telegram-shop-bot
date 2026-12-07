"""Configuration layer.

All shop-specific content (texts, services, buttons, schedule) lives in
the ``configs/`` directory. The core code below never mentions a particular
business, so adapting the bot to another shop means swapping the JSON config.
"""

from __future__ import annotations

import json
import sys
from datetime import time
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "configs" / "barbershop.json"

# Sections the core knows how to render. Add a new value here only when the
# core gets a matching renderer in ``core/views.py`` or a flow in
# ``core/booking/handlers.py``.
MenuAction = Literal["services", "about", "contacts", "booking", "my_bookings"]

# Keys used in ``schedule.week``; order matches ``date.weekday()``.
WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class StrictModel(BaseModel):
    """Base model that rejects unknown keys, so config typos fail loudly."""

    model_config = ConfigDict(extra="forbid")


class ShopInfo(StrictModel):
    name: str
    tagline: str
    phone: str
    address: str
    working_hours: str
    admin_username: str


class Texts(StrictModel):
    # Main menu.
    welcome: str
    services_header: str
    about: str
    contacts: str
    back_button: str
    cancel_button: str
    confirm_button: str
    decline_button: str

    # Booking flow.
    choose_service: str
    choose_date: str
    choose_time: str
    enter_name: str
    enter_phone: str
    invalid_name: str
    invalid_phone: str
    confirm_header: str
    booking_requested: str
    booking_created: str
    booking_expired: str
    slot_taken: str
    no_slots: str
    no_days: str
    flow_cancelled: str
    session_expired: str
    weekdays: list[str] = Field(min_length=7, max_length=7)

    # "My bookings" screen.
    my_bookings_header: str
    booking_line: str
    status_pending: str
    status_confirmed: str
    status_expired: str
    no_bookings: str
    drop_button: str
    booking_cancelled: str
    booking_not_found: str

    # Admin notifications and lists.
    admin_new_booking: str
    admin_booking_line: str
    admin_today_header: str
    admin_pending_header: str
    admin_date_header: str
    admin_all_header: str
    admin_bookings_usage: str
    admin_date_invalid: str
    admin_no_bookings: str
    prev_button: str
    next_button: str
    admin_cancelled: str
    admin_booking_expired: str
    admin_auto_confirmed: str
    admin_confirmed: str
    admin_declined: str
    admin_only: str
    admin_done: str
    admin_not_found: str
    refresh_button: str
    user_confirmed: str
    user_declined: str
    user_cancelled_by_admin: str


class Service(StrictModel):
    id: str = Field(pattern=r"^[a-z0-9_-]+$")
    name: str
    price: str
    duration_minutes: int = Field(gt=0, le=600)
    # Optional display label; falls back to "<minutes> min" when empty.
    duration: str = ""


class DaySchedule(StrictModel):
    open: time
    close: time

    @model_validator(mode="after")
    def _close_after_open(self) -> "DaySchedule":
        if self.close <= self.open:
            raise ValueError("close time must be later than open time")
        return self


class Schedule(StrictModel):
    timezone: str
    slot_step_minutes: int = Field(default=30, gt=0, le=240)
    days_ahead: int = Field(default=14, ge=1, le=60)
    min_lead_minutes: int = Field(default=0, ge=0)
    # Missing weekday means the shop is closed that day.
    week: dict[str, DaySchedule] = Field(default_factory=dict)

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError(f"unknown timezone: {value}") from error
        return value

    @field_validator("week")
    @classmethod
    def _known_weekdays(cls, value: dict[str, DaySchedule]) -> dict[str, DaySchedule]:
        unknown = set(value) - set(WEEKDAY_KEYS)
        if unknown:
            raise ValueError(f"unknown weekdays: {sorted(unknown)}")
        return value


class MenuItem(StrictModel):
    action: MenuAction
    label: str


class BookingSettings(StrictModel):
    # Skip admin approval and create bookings as confirmed right away.
    auto_confirm: bool = False
    # Unconfirmed requests older than that are cancelled automatically.
    # ``null`` (or omitting the value) disables expiration.
    pending_ttl_minutes: int | None = Field(default=None, ge=5, le=10080)


class ShopConfig(StrictModel):
    shop: ShopInfo
    texts: Texts
    schedule: Schedule
    booking: BookingSettings = Field(default_factory=BookingSettings)
    services: list[Service] = Field(min_length=1)
    menu: list[MenuItem] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_entries(self) -> "ShopConfig":
        service_ids = [service.id for service in self.services]
        if len(service_ids) != len(set(service_ids)):
            raise ValueError("service ids must be unique")

        actions = [item.action for item in self.menu]
        if len(actions) != len(set(actions)):
            raise ValueError("menu actions must be unique")
        return self


def load_config(path: Path = CONFIG_PATH) -> ShopConfig:
    """Read and validate the shop config, exiting with a readable error."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"Config file not found: {path}")
    except json.JSONDecodeError as error:
        sys.exit(f"Config file is not valid JSON ({path}): {error}")

    try:
        return ShopConfig.model_validate(raw)
    except ValidationError as error:
        sys.exit(f"Config file is invalid ({path}):\n{error}")
