"""Native Telegram inline buttons; their surface follows the user's theme."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from .config import Settings
from .content import PRODUCTS, SUPPORT_CONTACTS, SALES_CONTACTS, TRADE_SUPPORT_USERNAME
from .catalog import Product

TRAINING_LABEL = "🎓 آموزش کار با صرافی XT"
FREE_LABEL = "🎁 عضویت رایگان کانال VIP"
MONTHLY_LABEL = "💳 اشتراک با پرداخت هزینه"
SUBSCRIPTIONS_LABEL = "🎟 دریافت اشتراک"
RESULTS_LABEL = "📊 برآیند معاملات"
SEPTEMBER_OCTOBER_REPORT_LABEL = "برآیند ماه سپتامبر و اکتبر"
TUTORIALS_MEDIA_LABEL = "🎬 تماشای ویدیوهای آموزشی XT"
NOVEMBER_REPORT_LABEL = "برآیند ماه نوامبر"
DECEMBER_REPORT_LABEL = "برآیند ۳ روز از ماه جاری (دسامبر)"

LIGHTNING_LABEL = "⚡ دستگاه‌های لایتنینگ"
TRADE_LABEL = "📈 اتاق ترید اهورا ماین"

PRODUCT_IDS = {product["order_callback"].removeprefix("order_delivery"): label for label, product in PRODUCTS.items()}


# Display rows use the existing product IDs so previously sent buttons keep working.
LIGHTNING_MODEL_ROWS = (("1", "2"), ("5", "3"), ("6", "4"))


def button(text: str, data: str, style: str | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=data, style=style)


def channel_keyboard(settings: Settings) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"📢 عضویت در {channel}", url=url, style="primary")]
        for channel, url in settings.required_channels
    ]
    rows.append([button("✅ عضو شدم؛ بررسی کن", "check_channel", "success")])
    return InlineKeyboardMarkup(rows)


def lightning_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        *[
            [button(PRODUCT_IDS[product_id], f"product:{product_id}", "primary") for product_id in row]
            for row in LIGHTNING_MODEL_ROWS
        ],
        [button("💵 قیمت و درآمد همهٔ مدل‌ها", "prices", "success")],
        [button("🤝 درخواست نمایندگی", "agency"), button("💬 ارتباط با ما", "contact")],
    ])


def navigation_keyboard(product_id: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    if product_id in PRODUCT_IDS:
        rows.append([button("↩️ بازگشت به دستگاه", f"product:{product_id}")])
    rows.append([button("⚡ دستگاه‌های لایتنینگ", "lightning")])
    rows.append([button("🏠 منوی اصلی", "home")])
    return InlineKeyboardMarkup(rows)


def contact_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(f"🛟 پشتیبانی {index} · @{username}", url=f"https://t.me/{username}", style="success")]
        for index, (username, _) in enumerate(SUPPORT_CONTACTS, 1)
    ]
    rows.extend([
        [InlineKeyboardButton(f"🛍 فروش {index} · @{username}", url=f"https://t.me/{username}", style="primary")]
        for index, (username, _) in enumerate(SALES_CONTACTS, 1)
    ])
    return InlineKeyboardMarkup(rows + [
        [button("⚡ دستگاه‌های لایتنینگ", "lightning")],
        [button("🏠 منوی اصلی", "home")],
    ])


def product_keyboard(product: Product) -> InlineKeyboardMarkup:
    product_id = product["order_callback"].removeprefix("order_delivery")

    def detail(label: str, topic: str, style: str | None = None) -> InlineKeyboardButton:
        return button(label, f"info:{product_id}:{topic}", style)

    return InlineKeyboardMarkup([
        [detail("💵 قیمت و روش سفارش", product["order_callback"], "success")],
        [detail("💰 درآمد دستگاه", product["income_callback"])]
        + ([detail("🎬 آموزش راه‌اندازی", product["setup_callback"])] if product["setup_callback"] else []),
        [detail("⚡ برق و اینترنت", "power_internet"), detail("🛡 گارانتی", "warranty")],
        [detail("🔧 نگهداری دستگاه", "setup_maintenance"), detail("🔌 وسایل موردنیاز", "tools")],
        [button("💬 مشاوره خرید", "contact", "primary")],
        [button("⚡ دستگاه‌های لایتنینگ", "lightning")],
        [button("🏠 منوی اصلی", "home")],
    ])


def lightning_menu_keyboard() -> ReplyKeyboardMarkup:
    """Show device shortcuts while allowing Telegram to dismiss the keyboard."""
    return ReplyKeyboardMarkup([
        *[
            [KeyboardButton(PRODUCT_IDS[product_id], style="primary") for product_id in row]
            for row in LIGHTNING_MODEL_ROWS
        ],
        [KeyboardButton("💵 قیمت و درآمد دستگاه‌ها", style="success")],
        [KeyboardButton("اخذ نمایندگی 👨‍💼"), KeyboardButton("ارتباط با ما 📧")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False,
       input_field_placeholder="یک دستگاه یا گزینه را انتخاب کنید…")


def trade_menu_keyboard() -> ReplyKeyboardMarkup:
    """Show trade shortcuts while allowing Telegram to dismiss the keyboard."""
    return ReplyKeyboardMarkup([
        [KeyboardButton(SUBSCRIPTIONS_LABEL, style="success")],
        [KeyboardButton(RESULTS_LABEL, style="primary")],
        [KeyboardButton(TRAINING_LABEL)],
        [KeyboardButton("👤 حساب من")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False,
       input_field_placeholder="یک گزینه را انتخاب کنید…")




def main_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [button(LIGHTNING_LABEL, "lightning", "primary")],
        [button(TRADE_LABEL, "trade", "success")],
        [button("👤 حساب من", "member:account")],
    ])


def persistent_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton(LIGHTNING_LABEL, style="primary")],
        [KeyboardButton(TRADE_LABEL, style="success")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False,
       input_field_placeholder="بخش موردنظر را انتخاب کنید…")


def trade_keyboard(referral_url: str = "") -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton("🔗 ثبت‌نام با کد اهوراماین", style="primary")],
        [KeyboardButton("🔎 بررسی شرایط حساب XT", style="success")],
        [KeyboardButton("↩️ دریافت اشتراک")],
        [KeyboardButton("↩️ بازگشت به اتاق ترید")],
        [KeyboardButton("💬 پشتیبانی")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)


def reward_keyboard(invite_url: str) -> ReplyKeyboardMarkup:
    # The fresh personal invite is in the confirmation message, never cached.
    return trade_section_keyboard()


def trade_section_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton("💬 پشتیبانی", style="success")],
        [KeyboardButton("↩️ بازگشت به اتاق ترید")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)


def trade_results_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton(SEPTEMBER_OCTOBER_REPORT_LABEL)],
        [KeyboardButton(NOVEMBER_REPORT_LABEL)],
        [KeyboardButton(DECEMBER_REPORT_LABEL)],
        *trade_section_keyboard().keyboard,
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)


XT_TUTORIAL_VIDEOS = {
    "اموزش استفاده سیگنال های کانال": "exchange-tutorial-telegram.mp4",
    "سیو سود": "exchange-tutorial2.mp4",
}


def trade_training_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton(TUTORIALS_MEDIA_LABEL)],
        *trade_section_keyboard().keyboard,
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)


def phone_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton("📱 اشتراک‌گذاری شمارهٔ من", request_contact=True, style="success")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, one_time_keyboard=True, is_persistent=False)


def subscription_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton("💬 پشتیبانی", style="success")],
        [KeyboardButton("↩️ دریافت اشتراک")],
        [KeyboardButton("↩️ بازگشت به اتاق ترید")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)


def subscription_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([
        [KeyboardButton(FREE_LABEL, style="success")],
        [KeyboardButton(MONTHLY_LABEL, style="primary")],
        [KeyboardButton("🏠 منوی اصلی")],
    ], resize_keyboard=True, is_persistent=False, one_time_keyboard=False)
