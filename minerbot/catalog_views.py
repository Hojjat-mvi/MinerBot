"""Lightning catalog screens and current and legacy detail buttons."""

import logging

from telegram.constants import ParseMode
from telegram.ext import ContextTypes

from .catalog import Product, catalog_summary, financial_details, product_card
from .config import ASSET_DIR
from .content import CALLBACK_TEXTS, MENU_TEXTS, PRODUCTS, SETUP_VIDEOS, TRADE_SUPPORT_TEXT
from .keyboards import (
    PRODUCT_IDS,
    contact_keyboard,
    navigation_keyboard,
    product_keyboard,
    trade_section_keyboard,
)
from .navigation import UNKNOWN_TEXT, show_unknown
from .presentation import rtl_html
from .telegram_ui import send_text

logger = logging.getLogger(__name__)

CONTACT_LABEL = "ارتباط با ما 📧"
AGENCY_LABEL = "اخذ نمایندگی 👨‍💼"
COMMON_TOPICS = {"power_internet", "warranty", "setup_maintenance", "tools"}
FINANCIAL_TOPICS = {
    product[key]: (product, key == "income_callback")
    for product in PRODUCTS.values()
    for key in ("order_callback", "income_callback")
}


async def show_product(context: ContextTypes.DEFAULT_TYPE, user_id: int, product: Product) -> None:
    context.user_data["active_section"] = "lightning"
    text = product_card(product)
    keyboard = product_keyboard(product)
    if product["image"]:
        path = ASSET_DIR / product["image"]
        try:
            photo = path.open("rb")
        except OSError:
            logger.warning("Catalog photo unavailable: %s", path.name)
        else:
            with photo:
                await context.bot.send_photo(
                    chat_id=user_id, photo=photo, caption=rtl_html(text),
                    parse_mode=ParseMode.HTML, reply_markup=keyboard,
                )
            return
    await send_text(context, user_id, text, keyboard)


async def show_prices(context: ContextTypes.DEFAULT_TYPE, user_id: int) -> None:
    context.user_data["active_section"] = "lightning"
    await send_text(context, user_id, catalog_summary(), navigation_keyboard())


async def show_catalog_contact(
    context: ContextTypes.DEFAULT_TYPE, user_id: int, label: str = CONTACT_LABEL,
) -> None:
    if label == CONTACT_LABEL and context.user_data.get("active_section") == "trade":
        await send_text(context, user_id, TRADE_SUPPORT_TEXT, trade_section_keyboard())
    else:
        await send_text(context, user_id, MENU_TEXTS[label], contact_keyboard())


async def show_catalog_callback(context: ContextTypes.DEFAULT_TYPE, user_id: int, data: str) -> None:
    kind, _, value = data.partition(":")
    if kind == "product":
        label = PRODUCT_IDS.get(value)
        if label is None:
            await show_unknown(context, user_id)
        else:
            await show_product(context, user_id, PRODUCTS[label])
        return

    product_id = None
    if kind == "info":
        product_id, _, topic = value.partition(":")
        label = PRODUCT_IDS.get(product_id)
        if label is None or not topic:
            await show_unknown(context, user_id)
            return
        context.user_data["active_section"] = "lightning"
        product = PRODUCTS[label]
        if topic not in COMMON_TOPICS | {
            product["order_callback"], product["income_callback"], product["setup_callback"],
        }:
            await send_text(context, user_id, UNKNOWN_TEXT, navigation_keyboard(product_id))
            return
        data = topic

    # Legacy messages carry the topic directly without a product ID.
    keyboard = navigation_keyboard(product_id)
    if data in FINANCIAL_TOPICS:
        product, income = FINANCIAL_TOPICS[data]
        context.user_data["active_section"] = "lightning"
        await send_text(context, user_id, financial_details(product, income=income), keyboard)
    elif data in CALLBACK_TEXTS:
        context.user_data["active_section"] = "lightning"
        await send_text(context, user_id, CALLBACK_TEXTS[data], keyboard)
    elif data in SETUP_VIDEOS:
        context.user_data["active_section"] = "lightning"
        await show_setup_video(context, user_id, SETUP_VIDEOS[data], keyboard)
    else:
        await show_unknown(context, user_id)


async def show_setup_video(context: ContextTypes.DEFAULT_TYPE, user_id: int, video: str, keyboard) -> None:
    caption = rtl_html(
        "🎬 آموزش راه‌اندازی دستگاه\n\n"
        "اگر هنگام راه‌اندازی به مشکلی برخوردید، با پشتیبانی تماس بگیرید."
    )
    if video.startswith("https://"):
        await context.bot.send_video(
            chat_id=user_id, video=video, caption=caption,
            parse_mode=ParseMode.HTML, reply_markup=keyboard,
        )
        return
    try:
        file = (ASSET_DIR / video).open("rb")
    except OSError:
        await send_text(
            context, user_id,
            "🎬 ویدیو در دسترس نیست\n\nلطفاً برای دریافت آموزش با پشتیبانی تماس بگیرید.",
            keyboard,
        )
        return
    with file:
        await context.bot.send_video(
            chat_id=user_id, video=file, caption=caption,
            parse_mode=ParseMode.HTML, reply_markup=keyboard, write_timeout=120,
        )
