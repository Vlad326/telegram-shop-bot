"""Small shared helpers used across the core and flows."""

from __future__ import annotations

import re
from html import escape as _html_escape

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

_PHONE_PATTERN = re.compile(r"^\+?[\d\s()\-]{7,25}$")


def escape_html(value: object) -> str:
    """Escape text for Telegram HTML.

    Quotes are left as-is: they are safe in plain text, while numeric entities
    like ``&#x27;`` are not guaranteed to be parsed by Telegram clients.
    """
    return _html_escape(str(value), quote=False)


def normalize_phone(raw: str) -> str | None:
    """Return a cleaned-up phone string, or ``None`` when it looks invalid."""
    value = raw.strip()
    if not _PHONE_PATTERN.fullmatch(value):
        return None

    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return None
    return value


async def safe_edit(
    callback: CallbackQuery,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    """Edit the message behind a callback, ignoring "message is not modified"."""
    message = callback.message
    if not isinstance(message, Message):
        return
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error):
            raise
