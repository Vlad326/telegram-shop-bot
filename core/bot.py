"""Application entry point.

Run from the project root with ``python -m core.bot``.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.admin import router as admin_router
from core.booking.handlers import router as booking_router
from core.booking.jobs import expire_pending_bookings
from core.booking.repository import SQLiteBookingRepository
from core.booking.service import BookingService
from core.config import load_config
from core.handlers import router as menu_router

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "bookings.db"

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Runtime secrets, read from the ``.env`` file or the environment."""

    bot_token: str
    # Comma-separated Telegram ids of shop owners/managers.
    admin_ids: str = ""
    # Path to the shop config, relative to the project root.
    config_path: str = "configs/barbershop.json"

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def admin_id_set(self) -> set[int]:
        return {
            int(part)
            for part in re.split(r"[,\s]+", self.admin_ids.strip())
            if part
        }


async def main() -> None:
    # Windows consoles default to cp1251 and cannot print emoji from updates.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
    )

    settings = Settings()
    if "replace-with-your-token" in settings.bot_token:
        sys.exit(
            "BOT_TOKEN still contains the placeholder. "
            "Open .env and paste the token from @BotFather."
        )

    try:
        admin_ids = settings.admin_id_set
    except ValueError:
        sys.exit("ADMIN_IDS must contain comma-separated numeric Telegram ids")

    config = load_config(BASE_DIR / settings.config_path)

    repository = SQLiteBookingRepository(DB_PATH)
    await repository.init()
    booking_service = BookingService(repository, config)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher()
    dispatcher["config"] = config
    dispatcher["booking_service"] = booking_service
    dispatcher["admin_ids"] = admin_ids

    # Order matters only for readability here: callback payloads are disjoint.
    dispatcher.include_router(admin_router)
    dispatcher.include_router(booking_router)
    dispatcher.include_router(menu_router)

    if not admin_ids:
        logger.warning("ADMIN_IDS is empty: new bookings will not be sent anywhere")

    scheduler = AsyncIOScheduler(timezone=config.schedule.timezone)
    expiry_enabled = config.booking.pending_ttl_minutes is not None
    if expiry_enabled:
        scheduler.add_job(
            expire_pending_bookings,
            "interval",
            minutes=5,
            args=[bot, booking_service, config, admin_ids],
            id="expire_pending_bookings",
            max_instances=1,
            coalesce=True,
        )
        logger.info(
            "Pending requests expire after %s minutes",
            config.booking.pending_ttl_minutes,
        )
    else:
        logger.info("Pending expiry is disabled (pending_ttl_minutes = null)")

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        if expiry_enabled:
            # Expire requests that went stale while the bot was offline.
            try:
                await expire_pending_bookings(bot, booking_service, config, admin_ids)
            except Exception:
                logger.exception("Cannot expire stale bookings at startup")
            scheduler.start()
        await dispatcher.start_polling(bot)
    except TelegramUnauthorizedError:
        logger.error(
            "Telegram rejected BOT_TOKEN. "
            "Copy a fresh token from @BotFather into .env and restart."
        )
        sys.exit(1)
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        # start_polling() does not close the HTTP session by itself.
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
