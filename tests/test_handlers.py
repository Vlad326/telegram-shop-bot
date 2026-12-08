"""Handler-level tests with lightweight Telegram stand-ins.

The handlers take aiogram objects but never inspect their internals, so small
fakes are enough: no token, network access or real Telegram update is needed.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from core.booking.handlers import (
    BookingFlow,
    _parse_slot,
    cancel_own_booking,
    confirm_booking,
    enter_name,
    enter_phone,
)
from core.booking.service import BookingService

UTC = ZoneInfo("UTC")


class FakeState:
    def __init__(self, data: dict | None = None) -> None:
        self.data = dict(data or {})
        self.state = None
        self.cleared = False

    async def get_data(self) -> dict:
        return dict(self.data)

    async def update_data(self, **kwargs: object) -> None:
        self.data.update(kwargs)

    async def set_state(self, state: object) -> None:
        self.state = state

    async def clear(self) -> None:
        self.data.clear()
        self.state = None
        self.cleared = True


class FakeMessage:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.answers: list[str] = []

    async def answer(self, text: str, **kwargs: object) -> None:
        self.answers.append(text)


class FakeUser:
    id = 1
    username = "vlad"


class FakeCallback:
    """Looks like a CallbackQuery, but the message is not an aiogram Message."""

    def __init__(self, data: str = "", message: object | None = None) -> None:
        self.data = data
        self.from_user = FakeUser()
        self.message = message or object()
        self.answers: list[tuple[str | None, bool]] = []

    async def answer(self, text: str | None = None, show_alert: bool = False) -> None:
        self.answers.append((text, show_alert))


def state_with_booking(**overrides: str) -> FakeState:
    data = {
        "service_id": "cut",
        "service_name": "Haircut",
        "price": "1000 RUB",
        "starts_at": "2026-12-07T10:00",
        "day": "2026-12-07",
        "name": "Vlad",
        "phone": "+7 900 123-45-67",
    }
    data.update(overrides)
    return FakeState(data)


def test_parse_slot_uses_the_shop_timezone(config) -> None:
    parsed = _parse_slot(config, "2026-12-07T10:00")

    assert parsed == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


async def test_enter_name_rejects_a_too_short_name(config) -> None:
    message = FakeMessage("A")
    state = FakeState()

    await enter_name(message, state, config)

    assert message.answers == [config.texts.invalid_name]
    assert state.data == {}
    assert state.state is None


async def test_enter_name_advances_to_the_phone_step(config) -> None:
    message = FakeMessage("  Vlad  ")
    state = FakeState()

    await enter_name(message, state, config)

    assert state.data == {"name": "Vlad"}
    assert state.state == BookingFlow.entering_phone
    assert message.answers == [config.texts.enter_phone]


async def test_enter_phone_rejects_garbage(config) -> None:
    message = FakeMessage("call me maybe")
    state = FakeState()

    await enter_phone(message, state, config)

    assert message.answers == [config.texts.invalid_phone]
    assert "phone" not in state.data


async def test_enter_phone_escapes_the_name_in_the_confirmation(config) -> None:
    message = FakeMessage("+7 900 123-45-67")
    state = FakeState(
        {
            "name": "Vlad <b>",
            "service_name": "Haircut",
            "price": "1000 RUB",
            "starts_at": "2026-12-07T10:00",
        }
    )
    state.state = BookingFlow.entering_phone

    await enter_phone(message, state, config)

    assert state.state == BookingFlow.confirming
    assert state.data["phone"] == "+7 900 123-45-67"
    assert "Vlad &lt;b&gt;" in message.answers[0]
    assert "<b>Vlad" not in message.answers[0]


async def test_confirm_without_state_asks_to_start_over(
    config,
    service: BookingService,
) -> None:
    callback = FakeCallback("book:confirm")
    state = FakeState()

    await confirm_booking(callback, state, config, service, set(), object())

    assert state.cleared
    assert callback.answers == [(config.texts.session_expired, True)]


async def test_confirm_creates_the_booking(config, service: BookingService) -> None:
    callback = FakeCallback("book:confirm")
    state = state_with_booking()

    await confirm_booking(callback, state, config, service, set(), object())

    assert state.cleared
    upcoming = await service.upcoming_for(1)
    assert len(upcoming) == 1
    assert upcoming[0].status == "pending"
    assert upcoming[0].starts_at == datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    assert callback.answers[-1] == (None, False)


async def test_confirm_reports_a_slot_taken_meanwhile(
    config,
    service: BookingService,
) -> None:
    # Somebody else books 10:00 between the confirmation screen and the tap.
    await service.create(
        user_id=2,
        username="other",
        full_name="Other",
        phone="+7 900 000-00-00",
        service_id="cut",
        starts_at=datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
    )
    callback = FakeCallback("book:confirm")
    state = state_with_booking()

    await confirm_booking(callback, state, config, service, set(), object())

    assert callback.answers[0] == (config.texts.slot_taken, True)
    assert len(await service.upcoming_for(1)) == 0


async def test_customer_cancellation_from_my_bookings(
    config,
    service: BookingService,
    repository,
) -> None:
    booking = await service.create(
        user_id=1,
        username="vlad",
        full_name="Vlad",
        phone="+7 900 123-45-67",
        service_id="cut",
        starts_at=datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
    )
    callback = FakeCallback(f"book:drop:{booking.id}")

    await cancel_own_booking(callback, config, service, set(), object())

    stored = await repository.get(booking.id)
    assert stored is not None
    assert stored.status == "cancelled"
    assert callback.answers[0] == (config.texts.booking_cancelled, False)


async def test_cancel_with_a_broken_callback_payload_is_ignored(
    config,
    service: BookingService,
) -> None:
    callback = FakeCallback("book:drop:not-a-number")

    await cancel_own_booking(callback, config, service, set(), object())

    assert callback.answers == [(None, False)]


@pytest.mark.parametrize("payload", ["", "book:drop:"])
async def test_cancel_with_an_incomplete_payload_is_ignored(
    config,
    service: BookingService,
    payload: str,
) -> None:
    callback = FakeCallback(payload)

    await cancel_own_booking(callback, config, service, set(), object())

    assert callback.answers == [(None, False)]
