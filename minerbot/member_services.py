"""Private account details and trade report shortcut."""

from telegram import Update
from telegram.ext import ContextTypes

from .keyboards import ACCOUNT_LABEL, persistent_menu_keyboard, trade_menu_keyboard
from .telegram_ui import cancel_input, require_membership, send_text
from .trade import show_trade_results

STATUS_LABELS = {
    "submitted": "ارسال‌شده",
    "unavailable": "بررسی ناموفق",
    "not_referred": "معرف تأیید نشد",
    "below_threshold": "موجودی کل کمتر از حد لازم",
    "no_futures_trade": "بدون معاملهٔ فیوچرز",
    "eligible": "واجد شرایط",
    "legacy_eligible": "تأیید بر اساس شرایط قبلی؛ نیاز به بررسی دوباره",
    "legacy_below_threshold": "عدم تأیید بر اساس شرایط قبلی؛ نیاز به بررسی دوباره",
}


async def account_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        return
    cancel_input(context)
    store = context.bot_data["contacts"]
    record = store.account(user.id)
    lines = [ACCOUNT_LABEL, f"شناسهٔ تلگرام: {user.id}"]
    if record:
        phone_suffix = record["phone_number"][-4:]
        uid = record["xt_uid"] or "ثبت نشده"
        status = STATUS_LABELS.get(record["xt_status"], "بررسی نشده")
        lines.extend([
            f"شمارهٔ ثبت‌شده: ***{phone_suffix}",
            f"UID ثبت‌شده: {uid}",
            f"آخرین نتیجهٔ ذخیره‌شده: {status}",
        ])
        if record["xt_checked_at"]:
            lines.append(f"زمان آخرین بررسی (UTC): {record['xt_checked_at']}")
    else:
        lines.append("شماره‌ای ثبت نشده است؛ برای ثبت شماره وارد اتاق ترید شوید.")
    subscription = "فعال" if store.is_subscribed(user.id) else "غیرفعال"
    lines.extend([
        f"اطلاعیه‌ها: {subscription}",
        "نتیجهٔ ذخیره‌شده تأیید لحظه‌ای حساب یا عضویت VIP نیست.",
    ])
    keyboard = trade_menu_keyboard() if context.user_data.get("active_section") == "trade" else persistent_menu_keyboard()
    await send_text(context, user.id, "\n\n".join(lines), keyboard)


async def performance_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    cancel_input(context)
    if update.effective_user and await require_membership(context, update.effective_user.id):
        await show_trade_results(context, update.effective_user.id)
