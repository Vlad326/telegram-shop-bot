"""Routing for the main menu; booking lives in ``core.booking.handlers``."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from core.booking.handlers import MENU_CALLBACKS
from core.config import ShopConfig
from core.utils import safe_edit
from core.views import back_menu, main_menu, section_text, welcome_text

router = Router(name="shop")


@router.message(CommandStart())
async def handle_start(
    message: Message,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await state.clear()
    await message.answer(welcome_text(config), reply_markup=main_menu(config))


@router.callback_query(F.data.startswith("menu:") & ~F.data.in_(MENU_CALLBACKS))
async def handle_menu(
    callback: CallbackQuery,
    state: FSMContext,
    config: ShopConfig,
) -> None:
    await state.clear()
    action = (callback.data or "").removeprefix("menu:")

    text = section_text(action, config)
    if action == "main" or text is None:
        # Unknown or stale section: fall back to the main menu.
        await safe_edit(callback, welcome_text(config), main_menu(config))
    else:
        await safe_edit(callback, text, back_menu(config))

    await callback.answer()
