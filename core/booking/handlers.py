"""Booking conversation: service -> date -> time -> name -> phone -> confirm."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import AbstractSet

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from core.admin import notify_admins
from core.booking.models import Booking
from core.booking.service import (
    BookingAlreadyProcessed,
    BookingNotFound,
    BookingService,
    SlotUnavailable,
)
from core.booking.views import (
    admin_decision_keyboard,
    booking_line,
    booking_timezone,
    cancel_keyboard,
    confirm_keyboard,
    date_keyboard,
    dates_back_keyboard,
    describe,
    format_day,
    my_bookings_keyboard,
    service_keyboard,
    services_back_keyboard,
    time_keyboard,
)
from core.config import ShopConfig
from core.utils import escape_html, normalize_phone, safe_edit
from core.views import main_menu, render

logger = logging.getLogger(__name__)

# Menu entries handled by this router, excluded from the generic menu handler.
MENU_CALLBACKS = frozenset({"menu:booking", "menu:my_bookings"})

router = Router(name="booking")


class BookingFlow(StatesGroup):
    choosing_service = State()
    choosing_date = State()
    choosing_time = State()
    entering_name = State()
    entering_phone = State()
    confirming = State()


def _parse_slot(config: ShopConfig, raw: str) -> datetime:
    """Parse a local ``YYYY-MM-DDTHH:MM`` slot back into an aware datetime."""
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M").replace(
        tzinfo=booking_timezone(config)
    )


def _admin_new_booking_text(config: ShopConfig, booking: Booking) -> str:
    values = describe(
        config,
        service_name=booking.service_name,
        price=booking.price,
        starts_at=booking.starts_at,
    )
    values["name"] = escape_html(booking.full_name)
    values["phone"] = escape_html(booking.phone)
    values["username"] = escape_html(f"@{booking.username}") if booking.username else "—"
    return render(config.texts.admin_new_booking, config, **values)


async def _show_services(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await state.clear()
    await state.set_state(BookingFlow.choosing_service)
    await safe_edit(callback, config.texts.choose_service, service_keyboard(config))


async def _show_days(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    data = await state.get_data()
    service_id = data.get("service_id")
    if service_id is None:
        await state.clear()
        await safe_edit(callback, config.texts.session_expired, main_menu(config))
        return

    days = await booking_service.available_days(service_id)
    if not days:
        await safe_edit(callback, config.texts.no_days, services_back_keyboard(config))
        return

    text = render(
        config.texts.choose_date,
        config,
        service=escape_html(data["service_name"]),
    )
    await safe_edit(callback, text, date_keyboard(config, days))


async def _show_times(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    data = await state.get_data()
    service_id = data.get("service_id")
    raw_day = data.get("day")
    if service_id is None or raw_day is None:
        await state.clear()
        await safe_edit(callback, config.texts.session_expired, main_menu(config))
        return

    day = date.fromisoformat(raw_day)
    slots = await booking_service.slots_for(service_id, day)
    if not slots:
        await safe_edit(callback, config.texts.no_slots, dates_back_keyboard(config))
        return

    text = render(
        config.texts.choose_time,
        config,
        service=escape_html(data["service_name"]),
        date=format_day(config, day),
    )
    await safe_edit(callback, text, time_keyboard(config, slots))


async def _render_my_bookings(
    callback: CallbackQuery,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    bookings = await booking_service.upcoming_for(callback.from_user.id)
    lines = [config.texts.my_bookings_header]
    if bookings:
        lines.extend(booking_line(config, booking) for booking in bookings)
    else:
        lines.append(config.texts.no_bookings)
    await safe_edit(
        callback,
        "\n\n".join(lines),
        my_bookings_keyboard(config, bookings),
    )


@router.callback_query(F.data == "menu:booking")
async def start_booking(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await _show_services(callback, state, config)
    await callback.answer()


@router.callback_query(F.data == "menu:my_bookings")
async def show_my_bookings(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    await state.clear()
    await _render_my_bookings(callback, config, booking_service)
    await callback.answer()


@router.callback_query(F.data == "book:cancel")
async def cancel_flow(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await state.clear()
    await safe_edit(callback, config.texts.flow_cancelled, main_menu(config))
    await callback.answer()


@router.callback_query(F.data == "book:start")
async def back_to_services(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await _show_services(callback, state, config)
    await callback.answer()


@router.callback_query(F.data == "book:days")
async def back_to_dates(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    await state.set_state(BookingFlow.choosing_date)
    await _show_days(callback, state, config, booking_service)
    await callback.answer()


@router.callback_query(BookingFlow.choosing_service, F.data.startswith("book:svc:"))
async def choose_service(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    service_id = (callback.data or "").removeprefix("book:svc:")
    service = booking_service.find_service(service_id)
    if service is None:
        await callback.answer(config.texts.session_expired, show_alert=True)
        return

    await state.update_data(
        service_id=service.id,
        service_name=service.name,
        price=service.price,
    )
    await state.set_state(BookingFlow.choosing_date)
    await _show_days(callback, state, config, booking_service)
    await callback.answer()


@router.callback_query(BookingFlow.choosing_date, F.data.startswith("book:day:"))
async def choose_day(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    raw_day = (callback.data or "").removeprefix("book:day:")
    try:
        date.fromisoformat(raw_day)
    except ValueError:
        await callback.answer(config.texts.session_expired, show_alert=True)
        return

    await state.update_data(day=raw_day)
    await state.set_state(BookingFlow.choosing_time)
    await _show_times(callback, state, config, booking_service)
    await callback.answer()


@router.callback_query(BookingFlow.choosing_time, F.data.startswith("book:slot:"))
async def choose_time(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
) -> None:
    raw_slot = (callback.data or "").removeprefix("book:slot:")
    try:
        slot = _parse_slot(config, raw_slot)
    except ValueError:
        await callback.answer(config.texts.session_expired, show_alert=True)
        return

    data = await state.get_data()
    service_id = data.get("service_id")
    if service_id is None:
        await state.clear()
        await callback.answer(config.texts.session_expired, show_alert=True)
        return

    # Re-check right before asking for contacts: someone may have taken it.
    slots = await booking_service.slots_for(service_id, slot.date())
    if slot not in slots:
        await callback.answer(config.texts.slot_taken, show_alert=True)
        await _show_times(callback, state, config, booking_service)
        return

    await state.update_data(starts_at=raw_slot)
    await state.set_state(BookingFlow.entering_name)
    await safe_edit(callback, config.texts.enter_name, cancel_keyboard(config))
    await callback.answer()


@router.message(BookingFlow.entering_name, F.text, ~F.text.startswith("/"))
async def enter_name(
    message: Message,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 60:
        await message.answer(config.texts.invalid_name)
        return

    await state.update_data(name=name)
    await state.set_state(BookingFlow.entering_phone)
    await message.answer(config.texts.enter_phone, reply_markup=cancel_keyboard(config))


@router.message(BookingFlow.entering_phone, F.text, ~F.text.startswith("/"))
async def enter_phone(
    message: Message,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    phone = normalize_phone(message.text or "")
    if phone is None:
        await message.answer(config.texts.invalid_phone)
        return

    await state.update_data(phone=phone)
    await state.set_state(BookingFlow.confirming)

    data = await state.get_data()
    starts_at = _parse_slot(config, data["starts_at"])
    values = describe(
        config,
        service_name=data["service_name"],
        price=data["price"],
        starts_at=starts_at,
    )
    values["name"] = escape_html(data["name"])
    values["phone"] = escape_html(phone)
    text = render(config.texts.confirm_header, config, **values)

    await message.answer(text, reply_markup=confirm_keyboard(config))


@router.callback_query(BookingFlow.confirming, F.data == "book:confirm")
async def confirm_booking(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
    booking_service: BookingService,
    admin_ids: AbstractSet[int],
    bot: Bot,
) -> None:
    data = await state.get_data()
    required = ("service_id", "service_name", "price", "starts_at", "name", "phone")
    if any(key not in data for key in required):
        await state.clear()
        await callback.answer(config.texts.session_expired, show_alert=True)
        return

    starts_at = _parse_slot(config, data["starts_at"])
    try:
        booking = await booking_service.create(
            user_id=callback.from_user.id,
            username=callback.from_user.username,
            full_name=data["name"],
            phone=data["phone"],
            service_id=data["service_id"],
            starts_at=starts_at,
        )
    except SlotUnavailable:
        await state.set_state(BookingFlow.choosing_time)
        await callback.answer(config.texts.slot_taken, show_alert=True)
        await _show_times(callback, state, config, booking_service)
        return

    await state.clear()
    user_template = (
        config.texts.booking_created
        if booking.status == "confirmed"
        else config.texts.booking_requested
    )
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
    await safe_edit(callback, text, main_menu(config))
    await callback.answer()

    admin_text = _admin_new_booking_text(config, booking)
    if booking.status == "pending":
        await notify_admins(
            bot,
            admin_ids,
            admin_text,
            admin_decision_keyboard(config, booking.id),
        )
    else:
        await notify_admins(
            bot,
            admin_ids,
            f"{admin_text}\n\n{config.texts.admin_auto_confirmed}",
        )


@router.callback_query(F.data.startswith("book:drop:"))
async def cancel_own_booking(
    callback: CallbackQuery,
    config: ShopConfig,
    booking_service: BookingService,
    admin_ids: AbstractSet[int],
    bot: Bot,
) -> None:
    try:
        booking_id = int((callback.data or "").removeprefix("book:drop:"))
    except ValueError:
        await callback.answer()
        return

    try:
        booking = await booking_service.cancel(booking_id, callback.from_user.id)
    except (BookingNotFound, BookingAlreadyProcessed):
        await callback.answer(config.texts.booking_not_found, show_alert=True)
        return

    await callback.answer(config.texts.booking_cancelled)
    await _render_my_bookings(callback, config, booking_service)

    values = describe(
        config,
        service_name=booking.service_name,
        price=booking.price,
        starts_at=booking.starts_at,
    )
    values["name"] = escape_html(booking.full_name)
    values["username"] = escape_html(f"@{booking.username}") if booking.username else "—"
    await notify_admins(
        bot,
        admin_ids,
        render(config.texts.admin_cancelled, config, **values),
    )


@router.callback_query(F.data.startswith("book:"))
async def expired_flow(
    callback: CallbackQuery,
    config: ShopConfig,
) -> None:
    """Any booking button pressed outside of its FSM state is stale."""
    await callback.answer(config.texts.session_expired, show_alert=True)
