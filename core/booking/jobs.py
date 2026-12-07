"""Scheduled maintenance: expire unconfirmed booking requests."""

from __future__ import annotations

import logging
from typing import AbstractSet

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from core.admin import notify_admins
from core.booking.service import BookingService
from core.booking.views import describe
from core.config import ShopConfig
from core.utils import escape_html
from core.views import render

logger = logging.getLogger(__name__)


async def expire_pending_bookings(
    bot: Bot,
    booking_service: BookingService,
    config: ShopConfig,
    admin_ids: AbstractSet[int],
) -> None:
    """Cancel stale pending requests and tell both sides about it."""
    expired = await booking_service.expire_stale_pending()
    for booking in expired:
        values = describe(
            config,
            service_name=booking.service_name,
            price=booking.price,
            starts_at=booking.starts_at,
        )

        try:
            await bot.send_message(
                booking.user_id,
                render(config.texts.booking_expired, config, **values),
            )
        except TelegramAPIError as error:
            logger.warning("Cannot notify user %s: %s", booking.user_id, error)

        admin_values = dict(values)
        admin_values["name"] = escape_html(booking.full_name)
        admin_values["phone"] = escape_html(booking.phone)
        admin_values["username"] = (
            escape_html(f"@{booking.username}") if booking.username else "—"
        )
        await notify_admins(
            bot,
            admin_ids,
            render(config.texts.admin_booking_expired, config, **admin_values),
        )
