"""Keyboard payloads and booking-line formatting.

Callback data is a wire format: a typo in ``book:slot:`` or ``adm:confirm:``
silently breaks a flow, so every keyboard is asserted explicitly.
"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from core.booking.views import (
    admin_decision_keyboard,
    booking_line,
    cancel_keyboard,
    confirm_keyboard,
    date_keyboard,
    dates_back_keyboard,
    my_bookings_keyboard,
    service_keyboard,
    services_back_keyboard,
    time_keyboard,
)
from tests.factories import UTC, buttons, make_booking, rows


def test_service_keyboard_lists_every_service_and_a_cancel_button(config) -> None:
    assert buttons(service_keyboard(config)) == [
        (f"{service.name} · {service.price}", f"book:svc:{service.id}")
        for service in config.services
    ] + [(config.texts.cancel_button, "book:cancel")]


def test_date_keyboard_is_two_columns_with_navigation(config) -> None:
    days = [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)]

    markup = date_keyboard(config, days)

    assert rows(markup) == [
        [
            (f"{config.texts.weekdays[0]}, 07.12", "book:day:2026-12-07"),
            (f"{config.texts.weekdays[1]}, 08.12", "book:day:2026-12-08"),
        ],
        [(f"{config.texts.weekdays[2]}, 09.12", "book:day:2026-12-09")],
        [
            (config.texts.back_button, "book:start"),
            (config.texts.cancel_button, "book:cancel"),
        ],
    ]


def test_time_keyboard_is_four_columns_and_encodes_the_slot(config) -> None:
    slots = [
        datetime(2026, 12, 7, hour, minute, tzinfo=UTC)
        for hour, minute in ((9, 0), (9, 30), (10, 0), (10, 30), (11, 0))
    ]

    markup = time_keyboard(config, slots)

    assert rows(markup)[0] == [
        ("09:00", "book:slot:2026-12-07T09:00"),
        ("09:30", "book:slot:2026-12-07T09:30"),
        ("10:00", "book:slot:2026-12-07T10:00"),
        ("10:30", "book:slot:2026-12-07T10:30"),
    ]
    assert rows(markup)[1] == [("11:00", "book:slot:2026-12-07T11:00")]
    assert rows(markup)[2] == [
        (config.texts.back_button, "book:days"),
        (config.texts.cancel_button, "book:cancel"),
    ]


@pytest.mark.parametrize(
    "builder,back_payload",
    [
        (cancel_keyboard, None),
        (services_back_keyboard, "book:start"),
        (dates_back_keyboard, "book:days"),
    ],
)
def test_single_row_keyboards(config, builder, back_payload) -> None:
    expected = []
    if back_payload is not None:
        expected.append((config.texts.back_button, back_payload))
    expected.append((config.texts.cancel_button, "book:cancel"))

    assert buttons(builder(config)) == expected


def test_confirm_keyboard(config) -> None:
    assert buttons(confirm_keyboard(config)) == [
        (config.texts.confirm_button, "book:confirm"),
        (config.texts.cancel_button, "book:cancel"),
    ]


def test_my_bookings_keyboard_has_a_drop_button_per_booking(config) -> None:
    markup = my_bookings_keyboard(
        config,
        [
            make_booking(id=1, starts_at=datetime(2026, 12, 7, 10, 0, tzinfo=UTC)),
            make_booking(id=2, starts_at=datetime(2026, 12, 8, 12, 30, tzinfo=UTC)),
        ],
    )

    assert rows(markup) == [
        [(f"{config.texts.drop_button}: 07.12 10:00", "book:drop:1")],
        [(f"{config.texts.drop_button}: 08.12 12:30", "book:drop:2")],
        [(config.texts.back_button, "menu:main")],
    ]


def test_my_bookings_keyboard_without_bookings_only_has_back(config) -> None:
    assert buttons(my_bookings_keyboard(config, [])) == [
        (config.texts.back_button, "menu:main")
    ]


def test_admin_decision_keyboard(config) -> None:
    assert buttons(admin_decision_keyboard(config, 42)) == [
        (config.texts.confirm_button, "adm:confirm:42"),
        (config.texts.decline_button, "adm:decline:42"),
    ]


def test_booking_line_escapes_and_localizes(config) -> None:
    booking = make_booking(
        service_name="Haircut <b>",
        price="1000 & up",
        status="confirmed",
    )

    line = booking_line(config, booking)

    assert "Haircut &lt;b&gt;" in line
    assert "1000 &amp; up" in line
    assert "07.12.2026" in line
    assert "10:00" in line
    assert config.texts.status_confirmed in line
