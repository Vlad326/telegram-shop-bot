"""Tests for shared helpers and the view/render layer."""

from __future__ import annotations

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from core.utils import escape_html, normalize_phone, safe_edit
from core.views import back_menu, main_menu, render, services_text


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("hello <b>&</b>", "hello &lt;b&gt;&amp;&lt;/b&gt;"),
        ("'quotes' and \"double\"", "'quotes' and \"double\""),
        ("plain text", "plain text"),
        (42, "42"),
    ],
)
def test_escape_html(raw: object, expected: str) -> None:
    assert escape_html(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "+7 (900) 123-45-67",
        "8 900 123 45 67",
        "1234567",
        "+123456789012345",
        "  +7 900 123 45 67  ",
    ],
)
def test_normalize_phone_accepts_realistic_numbers(raw: str) -> None:
    assert normalize_phone(raw) == raw.strip()


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "abcdefg",
        "123",
        "1" * 16,
        "+7 (900) 123-45-67 доб. 12",
        "++1234567",
    ],
)
def test_normalize_phone_rejects_garbage(raw: str) -> None:
    assert normalize_phone(raw) is None


def test_normalize_phone_keeps_the_users_formatting() -> None:
    assert normalize_phone("+7 (900) 123-45-67") == "+7 (900) 123-45-67"


async def test_safe_edit_ignores_not_modified(monkeypatch: pytest.MonkeyPatch) -> None:
    callback = CallbackQuery.model_construct(message=Message.model_construct())

    async def not_modified(*args: object, **kwargs: object) -> None:
        raise TelegramBadRequest(method=None, message="message is not modified: x")

    monkeypatch.setattr(Message, "edit_text", not_modified)

    await safe_edit(callback, "text")  # must not raise


async def test_safe_edit_reraises_other_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    callback = CallbackQuery.model_construct(message=Message.model_construct())

    async def cannot_edit(*args: object, **kwargs: object) -> None:
        raise TelegramBadRequest(method=None, message="message can't be edited")

    monkeypatch.setattr(Message, "edit_text", cannot_edit)

    with pytest.raises(TelegramBadRequest):
        await safe_edit(callback, "text")


async def test_safe_edit_ignores_inaccessible_messages() -> None:
    callback = CallbackQuery.model_construct(message=None)

    await safe_edit(callback, "text")  # must not raise


def test_render_substitutes_config_and_extra_values(config) -> None:
    template = "{shop_name} / {phone} / {service} / {unknown}"

    assert (
        render(template, config, service="Haircut")
        == f"{config.shop.name} / {config.shop.phone} / Haircut / {{unknown}}"
    )


def test_render_is_single_pass(config) -> None:
    assert render("{value}", config, value="{shop_name}") == "{shop_name}"


def test_services_text_escapes_dynamic_values(make_config) -> None:
    config = make_config(
        services=[
            {
                "id": "cut",
                "name": "Cut <b>sharp</b>",
                "price": "100 & up",
                "duration_minutes": 30,
                "duration": "30 < min",
            }
        ]
    )

    text = services_text(config)

    assert "Cut &lt;b&gt;sharp&lt;/b&gt;" in text
    assert "100 &amp; up" in text
    assert "30 &lt; min" in text


def test_main_menu_mirrors_the_config(config) -> None:
    buttons = [
        button
        for row in main_menu(config).inline_keyboard
        for button in row
    ]

    assert [(button.text, button.callback_data) for button in buttons] == [
        (item.label, f"menu:{item.action}") for item in config.menu
    ]


def test_back_menu_points_to_the_main_menu(config) -> None:
    buttons = back_menu(config).inline_keyboard[0]

    assert [(button.text, button.callback_data) for button in buttons] == [
        (config.texts.back_button, "menu:main")
    ]
