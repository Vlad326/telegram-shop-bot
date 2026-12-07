"""Presentation for the admin booking lists."""

from __future__ import annotations

from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from core.booking.models import Booking
from core.booking.views import describe, status_label
from core.config import ShopConfig
from core.utils import escape_html
from core.views import render

LIST_VIEWS = ("today", "pending")


def view_date(view: str) -> date | None:
    """Extract a date from a ``date-YYYY-MM-DD`` view token."""
    if not view.startswith("date-"):
        return None
    try:
        return date.fromisoformat(view.removeprefix("date-"))
    except ValueError:
        return None


def view_page(view: str) -> int | None:
    """Extract a page number from an ``all-N`` view token."""
    if not view.startswith("all-"):
        return None
    raw = view.removeprefix("all-")
    return int(raw) if raw.isdigit() else None


def is_valid_view(view: str) -> bool:
    return (
        view in LIST_VIEWS
        or view_date(view) is not None
        or view_page(view) is not None
    )


def _header(config: ShopConfig, view: str) -> str:
    if view == "today":
        return config.texts.admin_today_header
    if view == "pending":
        return config.texts.admin_pending_header
    if view_page(view) is not None:
        return config.texts.admin_all_header

    day = view_date(view)
    label = day.strftime("%d.%m.%Y") if day else ""
    return render(config.texts.admin_date_header, config, date=label)


def _username(booking: Booking) -> str:
    return escape_html(f"@{booking.username}") if booking.username else "—"


def render_booking_list(
    config: ShopConfig,
    view: str,
    bookings: list[Booking],
) -> str:
    header = _header(config, view)
    if not bookings:
        return f"{header}\n\n{config.texts.admin_no_bookings}"

    lines = [header]
    for booking in bookings:
        values = describe(
            config,
            service_name=booking.service_name,
            price=booking.price,
            starts_at=booking.starts_at,
        )
        values["name"] = escape_html(booking.full_name)
        values["phone"] = escape_html(booking.phone)
        values["username"] = _username(booking)
        values["status"] = status_label(config, booking.status)
        lines.append(render(config.texts.admin_booking_line, config, **values))
    return "\n\n".join(lines)


def booking_list_keyboard(
    config: ShopConfig,
    bookings: list[Booking],
    view: str,
    has_next: bool = False,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for booking in bookings:
        if booking.status == "pending":
            builder.row(
                InlineKeyboardButton(
                    text=config.texts.confirm_button,
                    callback_data=f"adm:confirm:{booking.id}:{view}",
                ),
                InlineKeyboardButton(
                    text=config.texts.decline_button,
                    callback_data=f"adm:decline:{booking.id}:{view}",
                ),
            )
        elif booking.status == "confirmed":
            builder.row(
                InlineKeyboardButton(
                    text=config.texts.drop_button,
                    callback_data=f"adm:cancel:{booking.id}:{view}",
                )
            )

    page = view_page(view)
    if page is not None:
        nav: list[InlineKeyboardButton] = []
        if page > 0:
            nav.append(
                InlineKeyboardButton(
                    text=config.texts.prev_button,
                    callback_data=f"adm:list:all-{page - 1}",
                )
            )
        if has_next:
            nav.append(
                InlineKeyboardButton(
                    text=config.texts.next_button,
                    callback_data=f"adm:list:all-{page + 1}",
                )
            )
        if nav:
            builder.row(*nav)

    builder.row(
        InlineKeyboardButton(
            text=config.texts.refresh_button,
            callback_data=f"adm:list:{view}",
        )
    )
    return builder.as_markup()
