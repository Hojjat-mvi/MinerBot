"""Shared Telegram messaging, membership checks, and navigation state."""

from telegram import Bot, InlineKeyboardMarkup, ReplyKeyboardMarkup
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.ext import ContextTypes

from .config import Settings
from .keyboards import channel_keyboard
from .presentation import telegram_text_parts

INPUT_TIMEOUT_SECONDS = 600
MEMBER_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.OWNER,
    ChatMemberStatus.ADMINISTRATOR,
}


def cancel_input(context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("phone_requested_until", None)
    context.user_data.pop("trade_awaiting_uid", None)


def settings_for(context: ContextTypes.DEFAULT_TYPE) -> Settings:
    return context.bot_data["settings"]


async def send_text(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    text: str,
    keyboard: InlineKeyboardMarkup | ReplyKeyboardMarkup | None,
    *,
    bold_lines: tuple[str, ...] = (),
) -> None:
    parts = telegram_text_parts(text, bold_lines=bold_lines)
    for index, part in enumerate(parts):
        await context.bot.send_message(
            chat_id=user_id, text=part, parse_mode=ParseMode.HTML,
            reply_markup=keyboard if index == len(parts) - 1 else None,
        )


async def is_channel_member(bot: Bot, user_id: int, settings: Settings) -> bool:
    for channel, _ in settings.required_channels:
        member = await bot.get_chat_member(channel, user_id)
        if member.status not in MEMBER_STATUSES:
            return False
    return True


async def require_membership(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    settings = settings_for(context)
    if await is_channel_member(context.bot, user_id, settings):
        return True
    await send_text(
        context,
        user_id,
        "📢 عضویت شما در همهٔ کانال‌ها تأیید نشده است\n\n"
        "لطفاً در همهٔ کانال‌های زیر عضو شوید و دوباره دکمهٔ بررسی را بزنید.",
        channel_keyboard(settings),
    )
    return False
