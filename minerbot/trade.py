"""Trade menus, phone registration, and report delivery."""

import logging
import time

from telegram import Update
from telegram.constants import ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .config import ASSET_DIR
from .contacts import normalize_phone
from .content import TRADE_PERFORMANCE_TEXT, TRADE_SUPPORT_TEXT, VIP_SUBSCRIPTION_TEXT
from .keyboards import (
    NOVEMBER_REPORT_LABEL,
    SEPTEMBER_OCTOBER_REPORT_LABEL,
    XT_TUTORIAL_VIDEOS,
    persistent_menu_keyboard,
    phone_keyboard,
    subscription_keyboard,
    subscription_menu_keyboard,
    trade_keyboard,
    trade_menu_keyboard,
    trade_results_keyboard,
    trade_training_keyboard,
)
from .presentation import rtl_html
from .telegram_ui import (
    INPUT_TIMEOUT_SECONDS,
    cancel_input,
    require_membership,
    send_text,
    settings_for,
)

logger = logging.getLogger(__name__)

TRADE_ROOM_TITLE = "📈 اتاق ترید اهورا"
TRADE_ROOM_TEXT = (
    f"{TRADE_ROOM_TITLE}\n\nیکی از گزینه‌های زیر را انتخاب کنید:\n"
    "• 🎟 دریافت اشتراک\n• 📊 برآیند معاملات\n• 🎓 آموزش کار با صرافی XT"
)
PHONE_CONSENT_TEXT = (
    "📱 ثبت شماره برای ورود به اتاق ترید\n\n"
    "برای استفاده از بخش ترید، شمارهٔ حساب تلگرام خود را با دکمهٔ زیر به اشتراک بگذارید.\n"
    "با زدن دکمه، با ذخیرهٔ شماره در اهوراماین برای ثبت‌نام و پیگیری خدمات ترید موافقت می‌کنید. "
    "UID صرافی که بعداً ارسال می‌کنید نیز به همین پرونده اضافه می‌شود.\n"
    "شماره را تایپ نکنید و مخاطب شخص دیگری را نفرستید.\n\n"
    "برای حذف شماره و UID پرونده، دستور /deletephone را بفرستید. "
    "برای جلوگیری از شروع دوبارهٔ شرایط عضویت، سابقهٔ تخصیص و نتیجهٔ بررسی هفتگی نگهداری می‌شود. "
    "می‌توانید بدون ثبت شماره از بخش لایتنینگ استفاده کنید."
)


async def show_trade_room(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if await require_trade_phone(context, user_id):
        await send_text(context, user_id, TRADE_ROOM_TEXT, trade_menu_keyboard())


async def show_trade_section(context: ContextTypes.DEFAULT_TYPE, user_id: int, *, training: bool) -> None:
    if not await require_trade_phone(context, user_id):
        return
    text = (
        "🎓 آموزش کار با صرافی XT\n\nبرای دریافت هر دو ویدیوی آموزشی، دکمهٔ تماشای ویدیوهای آموزشی XT را بزنید."
        if training else
        VIP_SUBSCRIPTION_TEXT
    )
    await send_text(context, user_id, text, trade_training_keyboard() if training else subscription_keyboard())


async def require_trade_phone(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> bool:
    context.user_data["active_section"] = "trade"
    if context.bot_data["contacts"].has_contact(user_id):
        return True
    context.user_data.pop("trade_awaiting_uid", None)
    context.user_data["phone_requested_until"] = time.monotonic() + INPUT_TIMEOUT_SECONDS
    await send_text(context, user_id, PHONE_CONSENT_TEXT, phone_keyboard())
    return False


async def remind_trade_phone(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if time.monotonic() < context.user_data.get("phone_requested_until", 0):
        await send_text(
            context, user_id,
            "📱 لطفاً شمارهٔ حساب خود را با دکمهٔ «اشتراک‌گذاری شمارهٔ من» ارسال کنید.",
            phone_keyboard(),
        )
    else:
        context.user_data.pop("phone_requested_until", None)
        await send_text(
            context, user_id,
            "📱 ابتدا وارد اتاق ترید شوید و دکمهٔ اشتراک‌گذاری شماره را بزنید.",
            persistent_menu_keyboard(),
        )


async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat = getattr(update, "effective_chat", None)
    if chat is not None and chat.type != ChatType.PRIVATE:
        return
    message, user = update.effective_message, update.effective_user
    if message is None or user is None:
        return
    if not await require_membership(context, user.id):
        return
    if time.monotonic() >= context.user_data.get("phone_requested_until", 0):
        await remind_trade_phone(context, user.id)
        return
    contact = message.contact
    if contact is None or contact.user_id != user.id or not normalize_phone(contact.phone_number):
        await send_text(
            context, user.id,
            "⚠️ لطفاً فقط شمارهٔ حساب خود را با دکمهٔ «اشتراک‌گذاری شمارهٔ من» ارسال کنید.",
            phone_keyboard(),
        )
        return
    context.bot_data["contacts"].save(user.id, contact.phone_number)
    context.user_data.pop("phone_requested_until", None)
    # Remove the contact message from the chat when Telegram permits it.
    try:
        await message.delete()
    except TelegramError:
        pass
    await send_text(
        context, user.id, f"✅ شمارهٔ شما ثبت شد.\n\n{TRADE_ROOM_TEXT}",
        trade_menu_keyboard(), bold_lines=(TRADE_ROOM_TITLE,),
    )


async def delete_phone(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user is None:
        return
    user_id = update.effective_user.id
    context.bot_data["contacts"].delete(user_id)
    cancel_input(context)
    context.user_data["active_section"] = "home"
    await send_text(
        context, user_id,
        "🗑 شماره و UID پروندهٔ شما حذف شدند و دعوت‌های استفاده‌نشده غیرفعال شدند. "
        "سابقهٔ تخصیص و نتیجهٔ بررسی هفتگی برای جلوگیری از شروع دوبارهٔ شرایط عضویت حفظ می‌شود. "
        "برای ورود دوباره به ترید باید شماره را به اشتراک بگذارید.",
        persistent_menu_keyboard(),
    )


async def show_subscriptions(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if not await require_trade_phone(context, user_id):
        return
    await send_text(context, user_id,
                    "🎟 دریافت اشتراک\n\nنوع اشتراک موردنظر را انتخاب کنید:\n🎁 عضویت رایگان کانال VIP\n💳 اشتراک با پرداخت هزینه",
                    subscription_menu_keyboard())


async def show_trade_results(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if not await require_trade_phone(context, user_id):
        return
    await send_text(
        context, user_id,
        "📊 برآیند معاملات\n\nبرای مشاهدهٔ گزارش، بازهٔ موردنظر را از منوی زیر انتخاب کنید.",
        trade_results_keyboard(),
    )


async def show_trade_report(context: ContextTypes.DEFAULT_TYPE, user_id: int, label: str) -> None:
    if not await require_trade_phone(context, user_id):
        return
    keyboard = trade_results_keyboard()
    if label == SEPTEMBER_OCTOBER_REPORT_LABEL:
        await send_text(context, user_id, TRADE_PERFORMANCE_TEXT, keyboard,
                        bold_lines=("برآیند ۴۵ روز گذشته",))
    elif label == NOVEMBER_REPORT_LABEL:
        await send_trade_media(context, user_id, label, "trade-summary-nov.jpg", keyboard,
                               is_photo=True)
    else:
        await send_trade_media(context, user_id, "برآیند معاملات ۶، ۷ و ۸ دسامبر",
                               "trade-summary.mp4", keyboard)


async def send_trade_media(context: ContextTypes.DEFAULT_TYPE, user_id: int, label: str, filename: str, keyboard, *,
                           is_photo: bool = False) -> None:
    path = ASSET_DIR / filename
    try:
        media = path.open("rb")
    except OSError:
        logger.warning("Trade media unavailable: %s", path.name)
        await send_text(context, user_id, "فایل فعلاً در دسترس نیست.", keyboard)
        return
    with media:
        if is_photo:
            await context.bot.send_photo(
                chat_id=user_id, photo=media, caption=rtl_html(label),
                parse_mode=ParseMode.HTML, reply_markup=keyboard,
            )
        else:
            await context.bot.send_video(
                chat_id=user_id, video=media, caption=rtl_html(label),
                parse_mode=ParseMode.HTML, reply_markup=keyboard,
                supports_streaming=True, write_timeout=120,
            )


async def show_trade_registration(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if await require_trade_phone(context, user_id):
        url = settings_for(context).xt_referral_url
        link = url if url.startswith("https://") else "لینک ثبت‌نام هنوز تنظیم نشده است."
        await send_text(context, user_id, f"🔗 ثبت‌نام با کد اهوراماین\n\n{link}", trade_keyboard())


async def show_trade_support(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if await require_trade_phone(context, user_id):
        await send_text(context, user_id, TRADE_SUPPORT_TEXT, subscription_keyboard())


async def show_trade_tutorials(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    if await require_trade_phone(context, user_id):
        keyboard = trade_training_keyboard()
        for title, filename in XT_TUTORIAL_VIDEOS.items():
            await send_trade_media(context, user_id, title, filename, keyboard)
