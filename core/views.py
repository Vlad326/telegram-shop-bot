"""View layer: turns config values into messages and keyboards."""

from __future__ import annotations

import re

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from core.config import ShopConfig
from core.utils import escape_html

_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def render(template: str, config: ShopConfig, **extra: object) -> str:
    """Replace ``{placeholders}`` with config values and extra values.

    Substitution is single-pass, so values are never re-rendered. Config texts
    may contain HTML because messages are sent with HTML parse mode. Dynamic
    values (user input, service names) must be escaped by the caller before
    being passed as ``extra``.
    """
    values: dict[str, str] = {
        "shop_name": config.shop.name,
        "tagline": config.shop.tagline,
        "phone": config.shop.phone,
        "address": config.shop.address,
        "working_hours": config.shop.working_hours,
        "admin_username": config.shop.admin_username,
    }
    values.update({key: str(value) for key, value in extra.items()})
    return _PLACEHOLDER.sub(
        lambda match: values.get(match.group(1), match.group(0)),
        template,
    )


def welcome_text(config: ShopConfig) -> str:
    return render(config.texts.welcome, config)


def services_text(config: ShopConfig) -> str:
    lines = [render(config.texts.services_header, config)]
    for service in config.services:
        line = f"• {escape_html(service.name)} — {escape_html(service.price)}"
        if service.duration:
            line += f" ({escape_html(service.duration)})"
        lines.append(line)
    return "\n".join(lines)


def about_text(config: ShopConfig) -> str:
    return render(config.texts.about, config)


def contacts_text(config: ShopConfig) -> str:
    return render(config.texts.contacts, config)


_SECTIONS = {
    "services": services_text,
    "about": about_text,
    "contacts": contacts_text,
}


def section_text(action: str, config: ShopConfig) -> str | None:
    """Return the text for a static menu action, or ``None`` if not rendered here."""
    builder = _SECTIONS.get(action)
    return builder(config) if builder else None


def main_menu(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for item in config.menu:
        builder.button(text=item.label, callback_data=f"menu:{item.action}")
    builder.adjust(1)
    return builder.as_markup()


def back_menu(config: ShopConfig) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text=config.texts.back_button, callback_data="menu:main")
    return builder.as_markup()
