"""Shared catalog rendering so cards and detail screens use the same figures."""

from typing import TypedDict

from .content import PRODUCTS


class Product(TypedDict):
    description: str
    image: str
    order_callback: str
    income_callback: str
    setup_callback: str
    price_usd: int
    monthly_income_usd: int
    stock: int


CONVERSION_NOTE = "معادل تتر با فرض ۱ دلار ≈ ۱ USDT نمایش داده شده است."
CATALOG_NOTE = "منبع قیمت و موجودی: تصویر اهوراماین، ۲۰۲۶/۱۲/۱۴. برای تأیید قیمت و موجودی با فروش تماس بگیرید."
INCOME_DISCLAIMER = "درآمدهای اعلام‌شده صرفاً تخمینی بوده و تضمینی نیستند؛ میزان درآمد با توجه به شرایط شبکه لایتنینگ، حجم تراکنش‌ها و نوسانات بازار متغیر خواهد بود."
PERSIAN_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def amount(value: int) -> str:
    return f"{value:,}".translate(PERSIAN_DIGITS)


def financial_lines(product: Product) -> str:
    price = amount(product["price_usd"])
    income = amount(product["monthly_income_usd"])
    stock = f"{amount(product['stock'])} دستگاه" if product["stock"] else "ناموجود"
    return (
        f"💵 قیمت: {price} دلار (≈ {price} USDT)\n"
        f"💰 برآورد درآمد ماهانه: {income} دلار (≈ {income} USDT)\n"
        f"📦 موجودی اعلام‌شده: {stock}"
    )


def product_card(product: Product) -> str:
    return f"{product['description']}\n\n{financial_lines(product)}\n\n{CONVERSION_NOTE}\n{CATALOG_NOTE}"


def financial_details(product: Product, *, income: bool = False) -> str:
    title = "💰 درآمد دستگاه" if income else "💵 قیمت و روش سفارش"
    text = f"{title}\n\n{product['description'].splitlines()[0]}\n\n{financial_lines(product)}\n\n{CONVERSION_NOTE}\n{CATALOG_NOTE}"
    text += f"\n\n{INCOME_DISCLAIMER}"
    if not income:
        text += "\n\nبرای ثبت درخواست، از بخش «ارتباط با ما» نام خانوادگی، شمارهٔ تماس، شهر و تعداد دستگاه را برای مشاور فروش ارسال کنید."
    return text


def catalog_summary() -> str:
    lines = ["💵 قیمت و درآمد دستگاه‌ها", ""]
    for product in sorted(PRODUCTS.values(), key=lambda item: item["price_usd"]):
        lines.extend([product["description"].splitlines()[0], financial_lines(product), ""])
    return "\n".join(lines) + f"\n{CONVERSION_NOTE}\n{CATALOG_NOTE}\n\n{INCOME_DISCLAIMER}"
