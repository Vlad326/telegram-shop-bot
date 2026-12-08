"""Admin list rendering and the view-token parser."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from core.admin_views import (
    booking_list_keyboard,
    is_valid_view,
    render_booking_list,
    view_date,
    view_page,
)
from core.booking.views import booking_timezone, describe, format_day, status_label
from tests.factories import UTC, buttons, make_booking

# View tokens ----------------------------------------------------------------


@pytest.mark.parametrize(
    "view,expected",
    [
        ("date-2026-12-07", date(2026, 12, 7)),
        ("date-2026-02-30", None),
        ("date-", None),
        ("today", None),
        ("date-07.12.2026", None),
    ],
)
def test_view_date(view: str, expected: date | None) -> None:
    assert view_date(view) == expected


@pytest.mark.parametrize(
    "view,expected",
    [("all-0", 0), ("all-42", 42), ("all-", None), ("all-x", None), ("today", None)],
)
def test_view_page(view: str, expected: int | None) -> None:
    assert view_page(view) == expected


@pytest.mark.parametrize(
    "view,expected",
    [
        ("today", True),
        ("pending", True),
        ("date-2026-12-07", True),
        ("all-3", True),
        ("all-x", False),
        ("date-", False),
        ("catalog", False),
    ],
)
def test_is_valid_view(view: str, expected: bool) -> None:
    assert is_valid_view(view) is expected


# List rendering -------------------------------------------------------------


def test_empty_list_shows_placeholder(config) -> None:
    assert render_booking_list(config, "today", []) == (
        f"{config.texts.admin_today_header}\n\n{config.texts.admin_no_bookings}"
    )


@pytest.mark.parametrize(
    "view,header_attr",
    [
        ("today", "admin_today_header"),
        ("pending", "admin_pending_header"),
        ("all-0", "admin_all_header"),
    ],
)
def test_list_header_matches_the_view(config, view: str, header_attr: str) -> None:
    text = render_booking_list(config, view, [])

    assert text.startswith(getattr(config.texts, header_attr))


def test_date_view_renders_a_human_readable_header(config) -> None:
    text = render_booking_list(config, "date-2026-12-07", [])

    assert text.startswith("🗓")
    assert "07.12.2026" in text


def test_booking_line_contains_escaped_customer_data(config) -> None:
    booking = make_booking(full_name="Vlad <b>", phone="100 & up", status="confirmed")

    text = render_booking_list(config, "today", [booking])

    assert "Vlad &lt;b&gt;" in text
    assert "100 &amp; up" in text
    assert "@vlad" in text
    assert config.texts.status_confirmed in text
    assert "07.12.2026" in text
    assert "10:00" in text


def test_booking_without_username_uses_a_dash(config) -> None:
    text = render_booking_list(config, "today", [make_booking(username=None)])

    assert "—" in text


# Keyboards ------------------------------------------------------------------


def test_pending_booking_has_confirm_and_decline(config) -> None:
    markup = booking_list_keyboard(config, [make_booking()], "pending")

    assert buttons(markup) == [
        (config.texts.confirm_button, "adm:confirm:1:pending"),
        (config.texts.decline_button, "adm:decline:1:pending"),
        (config.texts.refresh_button, "adm:list:pending"),
    ]


def test_confirmed_booking_has_a_cancel_button(config) -> None:
    markup = booking_list_keyboard(
        config,
        [make_booking(status="confirmed")],
        "today",
    )

    assert buttons(markup) == [
        (config.texts.drop_button, "adm:cancel:1:today"),
        (config.texts.refresh_button, "adm:list:today"),
    ]


def test_cancelled_booking_has_no_decision_buttons(config) -> None:
    markup = booking_list_keyboard(
        config,
        [make_booking(status="cancelled")],
        "today",
    )

    assert buttons(markup) == [
        (config.texts.refresh_button, "adm:list:today"),
    ]


def test_first_page_has_no_previous_button(config) -> None:
    markup = booking_list_keyboard(config, [], "all-0", has_next=True)

    assert buttons(markup) == [
        (config.texts.next_button, "adm:list:all-1"),
        (config.texts.refresh_button, "adm:list:all-0"),
    ]


def test_middle_page_has_both_navigation_buttons(config) -> None:
    markup = booking_list_keyboard(config, [], "all-2", has_next=True)

    assert buttons(markup) == [
        (config.texts.prev_button, "adm:list:all-1"),
        (config.texts.next_button, "adm:list:all-3"),
        (config.texts.refresh_button, "adm:list:all-2"),
    ]


def test_last_page_has_no_next_button(config) -> None:
    markup = booking_list_keyboard(config, [], "all-2", has_next=False)

    assert buttons(markup) == [
        (config.texts.prev_button, "adm:list:all-1"),
        (config.texts.refresh_button, "adm:list:all-2"),
    ]


# Shared booking presentation ------------------------------------------------


def test_describe_renders_times_in_the_shop_timezone(make_config) -> None:
    moscow = make_config(timezone="Europe/Moscow")

    values = describe(
        moscow,
        service_name="Haircut <b>",
        price="1000 & up",
        starts_at=datetime(2026, 12, 7, 7, 0, tzinfo=UTC),
    )

    assert values == {
        "service": "Haircut &lt;b&gt;",
        "price": "1000 &amp; up",
        "date": "07.12.2026",
        "time": "10:00",
    }
    assert booking_timezone(moscow).key == "Europe/Moscow"


def test_format_day_uses_localized_weekday_names(config) -> None:
    assert format_day(config, date(2026, 12, 7)) == f"{config.texts.weekdays[0]}, 07.12"


@pytest.mark.parametrize(
    "status,text_attr",
    [
        ("pending", "status_pending"),
        ("confirmed", "status_confirmed"),
        ("expired", "status_expired"),
        ("cancelled", "status_pending"),
        ("declined", "status_pending"),
    ],
)
def test_status_label(config, status: str, text_attr: str) -> None:
    assert status_label(config, status) == getattr(config.texts, text_attr)
