"""Admin notifications, booking lists and decisions."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import AbstractSet

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from core.admin_views import (
    booking_list_keyboard,
    is_valid_view,
    render_booking_list,
    view_date,
    view_page,
)
from core.booking.models import Booking, BookingStatus
from core.booking.service import (
    BookingAlreadyProcessed,
    BookingNotFound,
    BookingService,
)
from core.booking.views import describe
from core.config import ShopConfig
from core.utils import safe_edit
from core.views import render

logger = logging.getLogger(__name__)

router = Router(name="admin")
PAGE_SIZE = 10


def _is_admin(user_id: int | None, admin_ids: AbstractSet[int]) -> bool:
    return user_id is not None and user_id in admin_ids


async def notify_admins(
    bot: Bot,
    admin_ids: AbstractSet[int],
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Send a notification to every configured admin, skipping broken chats."""
    for admin_id in admin_ids:
        try:
            await bot.send_message(admin_id, text, reply_markup=markup)
        except TelegramAPIError as error:
            logger.warning("Cannot notify admin %s: %s", admin_id, error)


async def _load_list(
    booking_service: BookingService,
    view: str,
) -> tuple[list[Booking], bool]:
    page = view_page(view)
    if page is not None:
        bookings = await booking_service.upcoming_bookings(
            PAGE_SIZE + 1,
            page * PAGE_SIZE,
        )
        return bookings[:PAGE_SIZE], len(bookings) > PAGE_SIZE

    day = view_date(view)
    if day is not None:
        return await booking_service.bookings_for_day(day), False
    if view == "today":
        today = datetime.now(booking_service.timezone).date()
        return await booking_service.bookings_for_day(today), False
    return await booking_service.pending_bookings(), False


async def _edit_list(
    callback: CallbackQuery,
    view: str,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    bookings, has_next = await _load_list(booking_service, view)
    await safe_edit(
        callback,
        render_booking_list(config, view, bookings),
        booking_list_keyboard(config, bookings, view, has_next=has_next),
    )


async def _send_list(
    message: Message,
    view: str,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    bookings, has_next = await _load_list(booking_service, view)
    await message.answer(
        render_booking_list(config, view, bookings),
        reply_markup=booking_list_keyboard(
            config,
            bookings,
            view,
            has_next=has_next,
        ),
    )


DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d", "%d.%m", "%d/%m/%Y", "%d/%m")


def _parse_date(raw: str, today: date) -> date | None:
    """Parse common admin date formats; short forms roll over to next year."""
    value = raw.strip()
    for fmt in DATE_FORMATS:
        try:
            parsed = datetime.strptime(value, fmt).date()
        except ValueError:
            continue
        if fmt in ("%d.%m", "%d/%m"):
            parsed = parsed.replace(year=today.year)
            if parsed < today:
                parsed = parsed.replace(year=today.year + 1)
        return parsed
    return None


@router.message(Command("bookings"))
async def show_bookings(
    message: Message,
    command: CommandObject,
    config: ShopConfig,
    booking_service: BookingService,
    admin_ids: AbstractSet[int],
) -> None:
    user = message.from_user
    if not _is_admin(user.id if user else None, admin_ids):
        await message.answer(config.texts.admin_only)
        return

    raw = (command.args or "").strip()
    if not raw:
        await message.answer(config.texts.admin_bookings_usage)
        return

    keyword = raw.lower()
    if keyword == "today":
        view = "today"
    elif keyword == "all":
        view = "all-0"
    elif keyword == "pending":
        view = "pending"
    else:
        today = datetime.now(booking_service.timezone).date()
        day = _parse_date(raw, today)
        if day is None:
            await message.answer(config.texts.admin_date_invalid)
            return
        view = f"date-{day.isoformat()}"

    await _send_list(message, view, config, booking_service)


@router.callback_query(F.data.startswith("adm:list:"))
async def refresh_list(
    callback: CallbackQuery,
    config: ShopConfig,
    booking_service: BookingService,
    admin_ids: AbstractSet[int],
) -> None:
    if not _is_admin(callback.from_user.id, admin_ids):
        await callback.answer(config.texts.admin_only, show_alert=True)
        return

    parts = (callback.data or "").split(":")
    view = parts[2] if len(parts) == 3 else ""
    if not is_valid_view(view):
        await callback.answer()
        return

    await _edit_list(callback, view, config, booking_service)
    await callback.answer()


@router.callback_query(F.data.startswith("adm:"))
async def handle_decision(
    callback: CallbackQuery,
    config: ShopConfig,
    booking_service: BookingService,
    admin_ids: AbstractSet[int],
    bot: Bot,
) -> None:
    # Checking inside the handler (instead of a router filter) lets us answer
    # strangers with an alert instead of leaving the spinner hanging.
    if not _is_admin(callback.from_user.id, admin_ids):
        await callback.answer(config.texts.admin_only, show_alert=True)
        return

    parts = (callback.data or "").split(":")
    if len(parts) not in (3, 4) or parts[1] not in {
        "confirm",
        "decline",
        "cancel",
    }:
        await callback.answer()
        return
    try:
        booking_id = int(parts[2])
    except ValueError:
        await callback.answer()
        return

    action = parts[1]
    view = parts[3] if len(parts) == 4 and is_valid_view(parts[3]) else None

    try:
        if action == "cancel":
            booking = await booking_service.admin_cancel(booking_id)
            label = config.texts.booking_cancelled
            user_template = config.texts.user_cancelled_by_admin
        else:
            status: BookingStatus = (
                "confirmed" if action == "confirm" else "declined"
            )
            booking = await booking_service.decide(booking_id, status)
            label = (
                config.texts.admin_confirmed
                if status == "confirmed"
                else config.texts.admin_declined
            )
            user_template = (
                config.texts.user_confirmed
                if status == "confirmed"
                else config.texts.user_declined
            )
    except BookingNotFound:
        await callback.answer(config.texts.admin_not_found, show_alert=True)
        return
    except BookingAlreadyProcessed:
        if view is not None:
            # Drop the stale card so the admin does not click it again.
            await _edit_list(callback, view, config, booking_service)
        await callback.answer(config.texts.admin_done, show_alert=True)
        return

    if view is not None:
        await _edit_list(callback, view, config, booking_service)
    elif isinstance(callback.message, Message):
        original = callback.message.html_text or ""
        await safe_edit(callback, f"{original}\n\n{label}", None)

    await callback.answer(label)

    text = render(
        user_template,
        config,
        **describe(
            config,
            service_name=booking.service_name,
            price=booking.price,
            starts_at=booking.starts_at,
        ),
    )
    try:
        await bot.send_message(booking.user_id, text)
    except TelegramAPIError as error:
        logger.warning("Cannot notify user %s: %s", booking.user_id, error)
