"""Load runtime settings without exposing the bot token."""

import os
import re
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ASSET_DIR = BASE_DIR / "asset"


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    data_dir: Path = BASE_DIR / "data"
    required_channel_id: str = "@Ahuraminenode"
    channel_url: str = "https://t.me/Ahuraminenode"
    additional_channel_ids: tuple[str, ...] = ("@ahuramine",)

    xt_api_key: str = field(default="", repr=False)
    xt_api_secret: str = field(default="", repr=False)
    xt_referral_code: str = ""
    xt_referral_url: str = ""
    xt_reward_channel_url: str = field(default="", repr=False)  # Legacy only; never delivered.
    xt_reward_channel_id: int | None = None
    trade_admin_ids: tuple[int, ...] = ()
    support_group_id: int | None = None
    ticket_ingress_secret: str = field(default="", repr=False)

    @property
    def xt_ready(self) -> bool:
        return bool(self.xt_api_key and self.xt_api_secret and self.xt_referral_code)

    @property
    def required_channels(self) -> tuple[tuple[str, str], ...]:
        channels = [(self.required_channel_id, self.channel_url)]
        seen = {self.required_channel_id.casefold()}
        for channel in self.additional_channel_ids:
            if channel.casefold() not in seen:
                channels.append((channel, f"https://t.me/{channel.lstrip('@')}"))
                seen.add(channel.casefold())
        return tuple(channels)


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ValueError("Set BOT_TOKEN in the project .env file or environment.")
    reward_url = os.getenv("XT_REWARD_CHANNEL_URL", "").strip()
    if reward_url:
        parsed = urlsplit(reward_url)
        if (parsed.scheme != "https" or parsed.netloc != "t.me" or parsed.query or parsed.fragment
                or not re.fullmatch(r"/(?:\+|joinchat/)[A-Za-z0-9_-]+", parsed.path)):
            raise ValueError("XT_REWARD_CHANNEL_URL must be a private Telegram invite URL (https://t.me/+...).")
    raw_channel = os.getenv("XT_REWARD_CHANNEL_ID", "").strip()
    if raw_channel and not re.fullmatch(r"-100[0-9]+", raw_channel):
        raise ValueError("XT_REWARD_CHANNEL_ID must be the private channel's numeric -100... ID.")
    admin_values = [value.strip() for value in os.getenv("TRADE_ADMIN_IDS", "").split(",") if value.strip()]
    if any(not value.isascii() or not value.isdigit() or not 0 < int(value) <= 9223372036854775807 for value in admin_values):
        raise ValueError("TRADE_ADMIN_IDS must contain numeric Telegram user IDs.")
    raw_support_group = os.getenv("SUPPORT_GROUP_ID", "").strip()
    if raw_support_group and not re.fullmatch(r"-100[0-9]+", raw_support_group):
        raise ValueError("SUPPORT_GROUP_ID must be a numeric Telegram supergroup ID in -100... format.")
    ingress_secret = os.getenv("TICKET_INGRESS_SECRET", "").strip()
    if ingress_secret and len(ingress_secret) < 32:
        raise ValueError("TICKET_INGRESS_SECRET must contain at least 32 characters.")
    return Settings(
        token=token,
        data_dir=Path(os.getenv("DATA_DIR", str(BASE_DIR / "data"))).expanduser().resolve(),
        required_channel_id=os.getenv("REQUIRED_CHANNEL_ID", "@Ahuraminenode"),
        channel_url=os.getenv("CHANNEL_URL", "https://t.me/Ahuraminenode"),
        xt_api_key=os.getenv("XT_API_KEY", "").strip(),
        xt_api_secret=os.getenv("XT_API_SECRET", "").strip(),
        xt_referral_code=os.getenv("XT_REFERRAL_CODE", "").strip(),
        xt_referral_url=os.getenv("XT_REFERRAL_URL", "").strip(),
        xt_reward_channel_url=reward_url,
        xt_reward_channel_id=int(raw_channel) if raw_channel else None,
        trade_admin_ids=tuple(int(value) for value in admin_values),
        additional_channel_ids=tuple(
            channel.strip() for channel in os.getenv("ADDITIONAL_CHANNEL_IDS", "@ahuramine").split(",")
            if channel.strip()
        ),
        support_group_id=int(raw_support_group) if raw_support_group else None,
        ticket_ingress_secret=ingress_secret,
    )
