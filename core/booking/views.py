"""Booking presentation: message formatting and inline keyboards."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from core.booking.models import Booking, BookingStatus
from core.config import ShopConfig
from core.utils import escape_html
from core.views import render


def booking_timezone(config: ShopConfig) -> ZoneInfo:
    return ZoneInfo(config.schedule.timezone)


def format_day(config: ShopConfig, day: date) -> str:
    return f"{config.texts.weekdays[day.weekday()]}, {day:%d.%m}"


def describe(
    config: ShopConfig,
    *,
    service_name: str,
    price: str,
    starts_at: datetime,
) -> dict[str, str]:
    """Template values shared by user, admin and confirmation messages."""
    local = starts_at.astimezone(booking_timezone(config))
    return {
        "service": escape_html(service_name),
        "price": escape_html(price),
        "date": local.strftime("%d.%m.%Y"),
        "time": local.strftime("%H:%M"),
    }


def status_label(config: ShopConfig, status: BookingStatus) -> str:
    if status == "confirmed":
        return config.texts.status_confirmed
    if status == "expired":
        return config.texts.status_expired
    return config.texts.status_pending


def _cancel_button(config: ShopConfig) -> InlineKeyboardButton:
    return InlineKeyboardButton(
        text=config.texts.cancel_button,
        callback_data="book:cancel",
    )


def service_keyboard(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for service in config.services:
        builder.button(
            text=f"{service.name} · {service.price}",
            callback_data=f"book:svc:{service.id}",
        )
    builder.adjust(1)
    builder.row(_cancel_button(config))
    return builder.as_markup()


def date_keyboard(config: ShopConfig, days: list[date]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for day in days:
        builder.button(
            text=format_day(config, day),
            callback_data=f"book:day:{day.isoformat()}",
        )
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(
            text=config.texts.back_button,
            callback_data="book:start",
        ),
        _cancel_button(config),
    )
    return builder.as_markup()


def time_keyboard(config: ShopConfig, slots: list[datetime]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for slot in slots:
        builder.button(
            text=slot.strftime("%H:%M"),
            callback_data=f"book:slot:{slot:%Y-%m-%dT%H:%M}",
        )
    builder.adjust(4)
    builder.row(
        InlineKeyboardButton(
            text=config.texts.back_button,
            callback_data="book:days",
        ),
        _cancel_button(config),
    )
    return builder.as_markup()


def cancel_keyboard(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(_cancel_button(config))
    return builder.as_markup()


def services_back_keyboard(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=config.texts.back_button,
            callback_data="book:start",
        ),
        _cancel_button(config),
    )
    return builder.as_markup()


def dates_back_keyboard(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=config.texts.back_button,
            callback_data="book:days",
        ),
        _cancel_button(config),
    )
    return builder.as_markup()


def confirm_keyboard(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=config.texts.confirm_button,
            callback_data="book:confirm",
        ),
        _cancel_button(config),
    )
    return builder.as_markup()


def my_bookings_keyboard(
    config: ShopConfig,
    bookings: list[Booking],
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    tz = booking_timezone(config)
    for booking in bookings:
        local = booking.starts_at.astimezone(tz)
        builder.button(
            text=f"{config.texts.drop_button}: {local:%d.%m %H:%M}",
            callback_data=f"book:drop:{booking.id}",
        )
    if bookings:
        builder.adjust(1)
    builder.row(
        InlineKeyboardButton(
            text=config.texts.back_button,
            callback_data="menu:main",
        )
    )
    return builder.as_markup()


def admin_decision_keyboard(
    config: ShopConfig,
    booking_id: int,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text=config.texts.confirm_button,
            callback_data=f"adm:confirm:{booking_id}",
        ),
        InlineKeyboardButton(
            text=config.texts.decline_button,
            callback_data=f"adm:decline:{booking_id}",
        ),
    )
    return builder.as_markup()


def booking_line(config: ShopConfig, booking: Booking) -> str:
    values = describe(
        config,
        service_name=booking.service_name,
        price=booking.price,
        starts_at=booking.starts_at,
    )
    values["status"] = status_label(config, booking.status)
    return render(config.texts.booking_line, config, **values)
