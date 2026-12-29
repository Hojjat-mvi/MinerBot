"""Weekly free-VIP account reviews and the private admin queue."""

import asyncio
import logging
import time
from contextlib import suppress
from datetime import datetime, timezone

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import Application, ContextTypes

from .broadcasts import is_admin
from .telegram_ui import MEMBER_STATUSES, send_text
from .xt import XTUnavailable

logger = logging.getLogger(__name__)

POLL_SECONDS = 300
RETRY_MS = 60 * 60 * 1000
REVIEW_REASONS = {
    "not_referred": "کد دعوت تأیید نشد",
    "below_threshold": "موجودی کل کمتر از ۱۰۰ USDT",
    "no_futures_trade": "بدون معاملهٔ جدید فیوچرز",
    "balance_and_activity": "موجودی کل کمتر از ۱۰۰ USDT و بدون معاملهٔ جدید فیوچرز",
}


async def review_due_members(application: Application) -> None:
    store = application.bot_data["contacts"]
    channel_id = application.bot_data["settings"].xt_reward_channel_id
    verifier = application.bot_data["xt_verifier"]
    now_ms = time.time_ns() // 1_000_000
    for user_id, uid, previous_ms in store.due_vip_reviews(now_ms):
        checked_ms = time.time_ns() // 1_000_000
        try:
            member = await application.bot.get_chat_member(channel_id, user_id)
            if member.status not in MEMBER_STATUSES:
                store.pause_vip_review(user_id, previous_ms)
                continue
            result = await verifier.verify(uid, start_ms=previous_ms + 1, end_ms=checked_ms)
        except (XTUnavailable, TelegramError):
            # Preserve the last confirmed flag and the activity window for the retry.
            store.defer_vip_review(user_id, previous_ms, checked_ms + RETRY_MS)
            logger.warning("Weekly VIP review unavailable; will retry")
            continue
        reason = None if result.eligible else result.status
        if result.referred and not result.sufficient_balance and not result.traded_futures:
            reason = "balance_and_activity"
        store.finish_vip_review(user_id, previous_ms, checked_ms, reason)


async def run_weekly_reviews(application: Application) -> None:
    while True:
        try:
            await review_due_members(application)
        except Exception as error:
            logger.error("VIP review cycle failed (%s)", type(error).__name__)
        await asyncio.sleep(POLL_SECONDS)


def start_weekly_reviews(application: Application) -> None:
    settings = application.bot_data["settings"]
    if settings.xt_ready and settings.xt_reward_channel_id is not None:
        application.bot_data["vip_review_task"] = asyncio.create_task(run_weekly_reviews(application))


async def stop_weekly_reviews(application: Application) -> None:
    task = application.bot_data.pop("vip_review_task", None)
    if task is not None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def vip_review_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        return
    flags = context.bot_data["contacts"].flagged_vip_reviews()
    lines = ["📋 بررسی هفتگی عضویت رایگان VIP"]
    for user_id, reason, checked_ms in flags:
        date = datetime.fromtimestamp(checked_ms / 1000, timezone.utc).date().isoformat()
        lines.append(f"{user_id} | {REVIEW_REASONS[reason]} | {date} UTC")
    if not flags:
        lines.append("در آخرین بررسی‌های انجام‌شده موردی برای پیگیری ثبت نشده است.")
    await send_text(context, update.effective_user.id, "\n\n".join(lines), None)
