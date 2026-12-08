"""Main-menu routing: start message, section rendering and stale buttons."""

from __future__ import annotations

from core import handlers as menu
from core.booking.handlers import MENU_CALLBACKS
from core.views import back_menu, main_menu, section_text, services_text, welcome_text


class FakeState:
    def __init__(self) -> None:
        self.cleared = False

    async def clear(self) -> None:
        self.cleared = True


class FakeMessage:
    def __init__(self) -> None:
        self.answers: list[tuple[str, object]] = []

    async def answer(self, text: str, reply_markup: object = None) -> None:
        self.answers.append((text, reply_markup))


class FakeCallback:
    def __init__(self, data: str) -> None:
        self.data = data
        self.answers: list[tuple[str | None, bool]] = []

    async def answer(self, text: str | None = None, show_alert: bool = False) -> None:
        self.answers.append((text, show_alert))


def callback_data(markup) -> list[str | None]:
    return [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]


async def test_start_clears_state_and_shows_the_welcome_screen(config) -> None:
    message = FakeMessage()
    state = FakeState()

    await menu.handle_start(message, state, config)

    assert state.cleared
    text, markup = message.answers[0]
    assert text == welcome_text(config)
    assert callback_data(markup) == [f"menu:{item.action}" for item in config.menu]


async def test_menu_section_is_rendered_with_a_back_button(
    config,
    monkeypatch,
) -> None:
    calls: list[tuple[str, object]] = []

    async def fake_safe_edit(callback, text, markup=None) -> None:
        calls.append((text, markup))

    monkeypatch.setattr(menu, "safe_edit", fake_safe_edit)
    callback = FakeCallback("menu:services")
    state = FakeState()

    await menu.handle_menu(callback, state, config)

    assert state.cleared
    assert calls == [(services_text(config), back_menu(config))]
    assert callback.answers == [(None, False)]


async def test_main_menu_action_returns_to_the_welcome_screen(
    config,
    monkeypatch,
) -> None:
    calls: list[tuple[str, object]] = []

    async def fake_safe_edit(callback, text, markup=None) -> None:
        calls.append((text, markup))

    monkeypatch.setattr(menu, "safe_edit", fake_safe_edit)
    callback = FakeCallback("menu:main")

    await menu.handle_menu(callback, FakeState(), config)

    assert calls == [(welcome_text(config), main_menu(config))]


async def test_unknown_section_falls_back_to_the_main_menu(
    config,
    monkeypatch,
) -> None:
    calls: list[tuple[str, object]] = []

    async def fake_safe_edit(callback, text, markup=None) -> None:
        calls.append((text, markup))

    monkeypatch.setattr(menu, "safe_edit", fake_safe_edit)
    callback = FakeCallback("menu:catalog")

    await menu.handle_menu(callback, FakeState(), config)

    assert calls == [(welcome_text(config), main_menu(config))]


def test_booking_actions_are_not_handled_by_the_menu(config) -> None:
    assert sorted(MENU_CALLBACKS) == ["menu:booking", "menu:my_bookings"]
    for action in MENU_CALLBACKS:
        # section_text() must decline them so the generic handler falls through.
        assert section_text(action.removeprefix("menu:"), config) is None


def test_services_section_escapes_config_values(make_config) -> None:
    config = make_config(
        services=[
            {
                "id": "cut",
                "name": "Cut <b>",
                "price": "100 & up",
                "duration_minutes": 30,
            }
        ]
    )

    text = services_text(config)

    assert "Cut &lt;b&gt;" in text
    assert "100 &amp; up" in text
