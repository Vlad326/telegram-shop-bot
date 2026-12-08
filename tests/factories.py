"""Small builders shared by the view and keyboard tests."""

from __future__ import annotations

from datetime import UTC, datetime

from core.booking.models import Booking


def make_booking(**overrides: object) -> Booking:
    data: dict[str, object] = {
        "id": 1,
        "user_id": 1,
        "username": "vlad",
        "full_name": "Vlad",
        "phone": "+7 900 123-45-67",
        "service_id": "cut",
        "service_name": "Haircut",
        "price": "1000 RUB",
        "starts_at": datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
        "duration_minutes": 60,
        "status": "pending",
        "created_at": datetime(2026, 12, 6, 10, 0, tzinfo=UTC),
    }
    data.update(overrides)
    return Booking(**data)  # type: ignore[arg-type]


def buttons(markup) -> list[tuple[str, str | None]]:
    return [
        (button.text, button.callback_data)
        for row in markup.inline_keyboard
        for button in row
    ]


def rows(markup) -> list[list[tuple[str, str | None]]]:
    return [
        [(button.text, button.callback_data) for button in row]
        for row in markup.inline_keyboard
    ]
