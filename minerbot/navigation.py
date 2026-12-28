"""Home, Lightning, and fallback Telegram screens."""

import logging

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .keyboards import (
    channel_keyboard,
    contact_keyboard,
    lightning_menu_keyboard,
    main_keyboard,
    persistent_menu_keyboard,
    trade_menu_keyboard,
    trade_section_keyboard,
)
from .telegram_ui import cancel_input, require_membership, send_text, settings_for

logger = logging.getLogger(__name__)

HOME_TEXT = (
    "🏠 به اهوراماین خوش آمدید\n\nیکی از دو بخش زیر را انتخاب کنید:\n"
    "⚡ دستگاه‌های لایتنینگ: معرفی، قیمت و درآمد دستگاه‌ها\n"
    "📈 ترید با اهوراماین: بررسی شرایط حساب XT"
)
LIGHTNING_TEXT = "⚡ دستگاه‌های لایتنینگ\n\nمدل موردنظر را برای مشاهدهٔ مشخصات، قیمت و درآمد تقریبی انتخاب کنید."
UNKNOWN_TEXT = "🔎 گزینه پیدا نشد\n\nلطفاً یکی از دو بخش زیر را انتخاب کنید. گزینه‌های دستگاه‌ها و مشاوره در بخش لایتنینگ قرار دارند."


async def show_home(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    context.user_data["active_section"] = "home"
    await send_text(context, user_id, HOME_TEXT, persistent_menu_keyboard())


async def show_lightning(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    context.user_data["active_section"] = "lightning"
    await send_text(context, user_id, LIGHTNING_TEXT, lightning_menu_keyboard())


async def show_unknown(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    keyboard = trade_menu_keyboard() if context.user_data.get("active_section") == "trade" else main_keyboard()
    await send_text(context, user_id, UNKNOWN_TEXT, keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user is None:
        return
    user_id = update.effective_user.id
    # Only the registered /start command re-enables broadcast opt-in.
    context.bot_data["contacts"].subscribe_user(user_id, True)
    cancel_input(context)
    await show_home(context, user_id)
    await send_text(
        context,
        user_id,
        "📢 عضویت در کانال‌ها\n\nابتدا در همهٔ کانال‌های زیر عضو شوید؛ "
        "سپس دکمهٔ «عضو شدم؛ بررسی کن» را بزنید.",
        channel_keyboard(settings_for(context)),
    )


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cancel_input(context)
    if update.effective_user and await require_membership(context, update.effective_user.id):
        await show_home(context, update.effective_user.id)


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    # Request URLs and update bodies can contain secrets or personal information.
    logger.error("Update failed (%s)", type(context.error).__name__)
    if not isinstance(update, Update) or update.effective_user is None:
        return
    keyboard = trade_section_keyboard() if (context.user_data or {}).get("active_section") == "trade" else contact_keyboard()
    try:
        await send_text(
            context, update.effective_user.id,
            "⚠️ مشکلی در انجام درخواست پیش آمد\n\nلطفاً کمی بعد دوباره تلاش کنید یا با پشتیبانی تماس بگیرید.",
            keyboard,
        )
    except TelegramError:
        logger.warning("Could not deliver the error notification")
