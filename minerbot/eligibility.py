"""Telegram conversation for XT eligibility and VIP invitations."""

import time

from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .keyboards import rejoin_keyboard, trade_keyboard, trade_section_keyboard
from .rewards import RewardConflict, issue_reward
from .telegram_ui import INPUT_TIMEOUT_SECONDS, send_text, settings_for
from .trade import require_trade_phone
from .xt import XTUnavailable, normalize_uid

VPN_REMINDER = "لطفا vpn خود را خاموش کنید"
UID_PROMPT = (
    "🔎 بررسی شرایط حساب XT\n\n"
    "شناسهٔ عددی حساب XT خود (UID) را ارسال کنید.\n"
    "UID ارسالی برای پیگیری اشتراک در کنار شماره و شناسهٔ تلگرام شما ذخیره می‌شود.\n"
    "فقط UID لازم است؛ رمز عبور یا کلید API خود را ارسال نکنید.\n\n"
    "شرایط اولیه: کد دعوت اهوراماین، موجودی کل حداقل ۱۰۰ USDT و حداقل یک معاملهٔ انجام‌شدهٔ فیوچرز.\n"
    "پس از دریافت اشتراک رایگان، موجودی و معاملات جدید فیوچرز هر هفته بررسی می‌شوند. "
    "مواردی که شرایط را ندارند برای بررسی به مدیر گزارش می‌شوند."
)
RESULT_MESSAGES = {
    "not_referred": (
        "❌ کد دعوت تأیید نشد\n\nحساب واردشده با کد دعوت اهوراماین مطابقت ندارد. "
        "برای بررسی بیشتر با پشتیبانی تماس بگیرید."
    ),
    "below_threshold": (
        "🔎 نتیجهٔ بررسی حساب\n\n✅ کد دعوت اهوراماین تأیید شد.\n"
        "❌ موجودی کل حساب به حداقل ۱۰۰ USDT نرسیده است."
    ),
    "no_futures_trade": (
        "🔎 نتیجهٔ بررسی حساب\n\n"
        "❌ معاملهٔ انجام‌شدهٔ فیوچرز برای این حساب پیدا نشد."
    ),
}


async def show_trade(context: ContextTypes.DEFAULT_TYPE, user_id: int, *, begin_check: bool = False) -> None:
    if not await require_trade_phone(context, user_id):
        return
    settings = settings_for(context)
    keyboard = trade_keyboard()
    store = context.bot_data["contacts"]
    channel_id = settings.xt_reward_channel_id
    returning_uid = store.joined_vip_uid(user_id, channel_id) if channel_id is not None else None
    if returning_uid:
        if not begin_check:
            await send_text(
                context, user_id,
                "🔑 عضویت دوباره در کانال VIP\n\n"
                "عضویت قبلی شما تأیید شده است. برای دریافت لینک شخصی، دکمهٔ زیر را بزنید.",
                rejoin_keyboard(),
            )
        elif store.take_xt_slot(user_id, time.time()):
            await send_reward_result(context, user_id, returning_uid)
        else:
            await send_text(context, user_id, "⏱ لطفاً چند ثانیه صبر کنید و دوباره تلاش کنید.", rejoin_keyboard())
        return
    if not settings.xt_ready:
        await send_text(
            context, user_id,
            "📈 ترید با اهوراماین\n\nبررسی خودکار حساب XT هنوز فعال نشده است. "
            "برای راهنمایی با پشتیبانی تماس بگیرید.",
            keyboard,
        )
        return
    if begin_check:
        context.user_data["trade_awaiting_uid"] = time.monotonic() + INPUT_TIMEOUT_SECONDS
        await send_text(context, user_id, UID_PROMPT, keyboard)
        return
    await send_text(
        context, user_id,
        f"🎁 عضویت رایگان کانال VIP\n\n{VPN_REMINDER}\n\n"
        "🔗 با لینک زیر داخل صرافی xt ثبت نام کنید و بعد از ثبت نام حساب خود را ۱۰۰ دلار شارژ کنید\n"
        f"{settings.xt_referral_url}\nکد دعوت اهوراماین: {settings.xt_referral_code}\n\n"
        "🔎 برای دریافت اشتراک رایگان گزینه بررسی شرایط حساب را بزنید و بعد UID حساب صرافی خودتان را ارسال کنید\n\n"
        "✅ شرایط تأیید: کد دعوت اهوراماین، موجودی کل حداقل ۱۰۰ USDT و حداقل یک معاملهٔ انجام‌شدهٔ فیوچرز.\n"
        "پس از عضویت، موجودی و انجام معاملهٔ جدید فیوچرز هر هفته بررسی می‌شوند.",
        keyboard,
        bold_lines=(VPN_REMINDER,),
    )


async def check_trade_uid(context: ContextTypes.DEFAULT_TYPE, user_id: int, text: str) -> None:
    if not await require_trade_phone(context, user_id):
        return
    keyboard = trade_keyboard()
    now = time.monotonic()
    if now >= context.user_data.get("trade_awaiting_uid", 0):
        context.user_data.pop("trade_awaiting_uid", None)
        await send_text(
            context, user_id, "⏱ زمان ارسال شناسه تمام شد\n\nدوباره دکمهٔ بررسی را بزنید.", keyboard,
        )
        return
    uid = normalize_uid(text)
    if uid is None:
        await send_text(
            context, user_id, "🔎 شناسهٔ نامعتبر\n\nلطفاً فقط UID عددی حساب XT خود را ارسال کنید.", keyboard,
        )
        return
    if now < context.user_data.get("trade_next_check_at", 0):
        await send_text(
            context, user_id, "⏱ لطفاً چند ثانیه صبر کنید\n\nسپس دوباره UID را ارسال کنید.", keyboard,
        )
        return

    store = context.bot_data["contacts"]
    if not store.take_xt_slot(user_id, time.time()):
        await send_text(
            context, user_id, "⏱ لطفاً چند ثانیه صبر کنید و دوباره تلاش کنید.", trade_section_keyboard(),
        )
        return
    if store.binding_conflicts(user_id, uid):
        await send_text(
            context, user_id, "⚠️ امکان استفاده از این UID برای این حساب تلگرام وجود ندارد. با پشتیبانی تماس بگیرید.",
            trade_section_keyboard(),
        )
        return

    context.user_data["trade_next_check_at"] = now + 15
    store.save_uid(user_id, uid, status="submitted")
    checked_ms = time.time_ns() // 1_000_000
    try:
        result = await context.bot_data["xt_verifier"].verify(uid, end_ms=checked_ms)
    except XTUnavailable:
        store.save_uid(user_id, uid, status="unavailable")
        await send_text(
            context, user_id,
            "⚠️ بررسی حساب انجام نشد\n\nدر حال حاضر پاسخ معتبری از صرافی دریافت نشد. "
            "کمی بعد دوباره تلاش کنید یا با پشتیبانی تماس بگیرید.",
            keyboard,
        )
        return

    context.user_data.pop("trade_awaiting_uid", None)
    status = result.status
    store.save_uid(user_id, uid, status=status)
    if status == "eligible":
        await send_reward_result(context, user_id, uid, checked_ms)
    else:
        await send_text(context, user_id, RESULT_MESSAGES[status], keyboard)


async def send_reward_result(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, uid: str, checked_ms: int | None = None,
) -> None:
    keyboard = trade_keyboard()
    try:
        state, link = await issue_reward(context, user_id, uid, checked_ms=checked_ms)
    except (TelegramError, RewardConflict):
        text = "⚠️ ساخت درخواست عضویت انجام نشد. با پشتیبانی تماس بگیرید."
        keyboard = trade_section_keyboard()
    else:
        if state == "rejoin" and link:
            text = (
                "🔑 لینک عضویت دوباره در کانال VIP\n\n"
                "این لینک فقط برای حساب تلگرام شما معتبر است و ۱۰ دقیقه اعتبار دارد.\n\n"
                f"{link}"
            )
            keyboard = trade_section_keyboard()
        elif state == "invite" and link:
            text = (
                "🎉 شرایط حساب تأیید شد\n\nUID شما به این حساب تلگرام اختصاص یافت.\n"
                "این درخواست عضویت فقط برای حساب تلگرام شما معتبر است و ۱۰ دقیقه اعتبار دارد. "
                "پس از ارسال درخواست، شرایط شما دوباره بررسی می‌شود.\n\n"
                f"🎁 لینک عضویت شخصی:\n{link}"
            )
            keyboard = trade_section_keyboard()
        elif state == "conflict":
            text = "⚠️ امکان تخصیص این UID وجود ندارد. با پشتیبانی تماس بگیرید."
        else:
            text = "✅ شرایط حساب تأیید شد\n\nعضویت امن کانال هنوز پیکربندی نشده است. با پشتیبانی تماس بگیرید."
    await send_text(context, user_id, text, keyboard)
