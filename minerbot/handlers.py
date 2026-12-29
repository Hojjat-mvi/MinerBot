"""Route Telegram text and inline buttons to the same feature screens."""

from functools import partial

from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from .catalog_views import (
    AGENCY_LABEL, show_catalog_callback, show_catalog_contact, show_prices, show_product,
)
from .content import MENU_TEXTS, PRODUCTS
from .eligibility import check_trade_uid, show_trade
from .keyboards import (
    ACCOUNT_LABEL,
    DECEMBER_REPORT_LABEL,
    FREE_LABEL,
    LIGHTNING_LABEL,
    MONTHLY_LABEL,
    NOVEMBER_REPORT_LABEL,
    REJOIN_LABEL,
    RESULTS_LABEL,
    SEPTEMBER_OCTOBER_REPORT_LABEL,
    SUBSCRIPTIONS_LABEL,
    TRADE_LABEL,
    TRAINING_LABEL,
    TUTORIALS_MEDIA_LABEL,
)
from .member_services import account_command
from .navigation import (
    HOME_TEXT, UNKNOWN_TEXT, handle_error, menu, show_home, show_lightning, show_unknown, start,
)
from .telegram_ui import cancel_input, require_membership
from .trade import (
    delete_phone,
    handle_contact,
    remind_trade_phone,
    show_subscriptions,
    show_trade_registration,
    show_trade_report,
    show_trade_results,
    show_trade_room,
    show_trade_section,
    show_trade_support,
    show_trade_tutorials,
)

__all__ = [
    "HOME_TEXT", "UNKNOWN_TEXT", "callback_handler", "delete_phone", "handle_contact",
    "handle_error", "handle_messages", "menu", "start",
]

SCREENS = {
    "home": show_home,
    "check_channel": show_home,
    "lightning": show_lightning,
    "trade": show_trade_room,
    "trade:subscriptions": show_subscriptions,
    "trade:results": show_trade_results,
    "trade:check": partial(show_trade, begin_check=True),
    "trade:free": show_trade,
    "trade:training": partial(show_trade_section, training=True),
    "trade:monthly": partial(show_trade_section, training=False),
    "trade:register": show_trade_registration,
    "trade:support": show_trade_support,
    "trade:tutorials": show_trade_tutorials,
    "prices": show_prices,
    "contact": show_catalog_contact,
    "agency": partial(show_catalog_contact, label=AGENCY_LABEL),
}

REPLY_SCREENS = {
    "🏠 منوی اصلی": "home",
    LIGHTNING_LABEL: "lightning",
    TRADE_LABEL: "trade",
    SUBSCRIPTIONS_LABEL: "trade:subscriptions",
    RESULTS_LABEL: "trade:results",
    "🔎 بررسی شرایط حساب XT": "trade:check",
    REJOIN_LABEL: "trade:check",
    FREE_LABEL: "trade:free",
    TRAINING_LABEL: "trade:training",
    MONTHLY_LABEL: "trade:monthly",
    "🔗 ثبت‌نام با کد اهوراماین": "trade:register",
    "💬 پشتیبانی": "trade:support",
    TUTORIALS_MEDIA_LABEL: "trade:tutorials",
    "💵 قیمت و درآمد دستگاه‌ها": "prices",
}

# Telegram keeps old reply buttons available until the bot replaces the keyboard.
LEGACY_LABELS = {
    "↩️ دریافت اشتراک": SUBSCRIPTIONS_LABEL,
    "↩️ بازگشت به اتاق ترید": TRADE_LABEL,
    "🆓 اشتراک رایگان": FREE_LABEL,
    "🎁 اشتراک رایگان": FREE_LABEL,
    "💳 اشتراک ماهانه": MONTHLY_LABEL,
    "عضویت رایگان کانال VIP": FREE_LABEL,
    "اشتراک با پرداخت هزینه": MONTHLY_LABEL,
    "دریافت اشتراک": SUBSCRIPTIONS_LABEL,
    "برآیند معاملات": RESULTS_LABEL,
    "📂 مشاهده گزارش‌های معاملات": RESULTS_LABEL,
    "🖼 گزارش ماه نوامبر": NOVEMBER_REPORT_LABEL,
    "🎬 گزارش معاملات ۶، ۷ و ۸ دسامبر": DECEMBER_REPORT_LABEL,
    "🎬 آموزش XT — ویدیوی اول": TUTORIALS_MEDIA_LABEL,
    "🎬 آموزش XT — ویدیوی دوم": TUTORIALS_MEDIA_LABEL,
    "اشتراک رایگان": FREE_LABEL,
    "آموزش کار با صرافی XT": TRAINING_LABEL,
    "اشتراک ماهانه": MONTHLY_LABEL,
    "🧑🏻‍🏫 اموزش کار با صرافی": TRAINING_LABEL,
    "␚ اشتراک ماهانه": MONTHLY_LABEL,
    "📈 ترید با اهوراماین": TRADE_LABEL,
    "اتاق ترید اهورا": TRADE_LABEL,
}
REPORT_LABELS = {SEPTEMBER_OCTOBER_REPORT_LABEL, NOVEMBER_REPORT_LABEL, DECEMBER_REPORT_LABEL}


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    chat = getattr(update, "effective_chat", None)
    if chat is not None and chat.type != ChatType.PRIVATE:
        return
    data = query.data
    if not isinstance(data, str):
        return
    if data == "member:account":
        await account_command(update, context)
        return
    user_id = query.from_user.id
    cancel_input(context)
    if not await require_membership(context, user_id):
        return
    screen = SCREENS.get(data)
    if screen:
        await screen(context, user_id)
    else:
        await show_catalog_callback(context, user_id, data)


async def handle_messages(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message, user = update.effective_message, update.effective_user
    if message is None or user is None:
        return
    text = (message.text or "").strip()
    if text == ACCOUNT_LABEL:
        await account_command(update, context)
        return
    text = LEGACY_LABELS.get(text, text)
    screen = SCREENS.get(REPLY_SCREENS.get(text))
    product = PRODUCTS.get(text)
    if screen or product or text in MENU_TEXTS or text in REPORT_LABELS:
        cancel_input(context)
    if not await require_membership(context, user.id):
        return
    if screen:
        await screen(context, user.id)
    elif product:
        await show_product(context, user.id, product)
    elif text in MENU_TEXTS:
        await show_catalog_contact(context, user.id, text)
    elif text in REPORT_LABELS:
        await show_trade_report(context, user.id, text)
    elif context.user_data.get("phone_requested_until"):
        await remind_trade_phone(context, user.id)
    elif context.user_data.get("trade_awaiting_uid"):
        await check_trade_uid(context, user.id, text)
    else:
        await show_unknown(context, user.id)
