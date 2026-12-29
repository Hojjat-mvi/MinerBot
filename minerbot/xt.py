"""Read-only XT affiliate eligibility checks; no orders, transfers, or withdrawals."""

import asyncio
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode

import httpx

from .config import Settings

FUTURES_WINDOW_MS = 90 * 24 * 60 * 60 * 1000
MINIMUM_BALANCE = Decimal("100")
UID_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_uid(value: str) -> str | None:
    value = value.strip().translate(UID_TRANSLATION)
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        return None
    return value if int(value) <= 9223372036854775807 else None


class XTUnavailable(Exception):
    """Request failed or returned ambiguous data; never approve eligibility."""


@dataclass(frozen=True)
class Eligibility:
    referred: bool
    sufficient_balance: bool = False
    traded_futures: bool = False

    @property
    def eligible(self) -> bool:
        return self.status == "eligible"

    @property
    def status(self) -> str:
        if not self.referred:
            return "not_referred"
        if not self.sufficient_balance:
            return "below_threshold"
        if not self.traded_futures:
            return "no_futures_trade"
        return "eligible"


def signed_headers(app_key: str, secret: str, path: str, query: str, timestamp: int) -> dict[str, str]:
    headers = {
        "validate-algorithms": "HmacSHA256",
        "validate-appkey": app_key,
        "validate-recvwindow": "5000",
        "validate-timestamp": str(timestamp),
    }
    original = "&".join(f"{key}={value}" for key, value in sorted(headers.items()))
    original += f"#GET#{path}#{query}"
    headers["validate-signature"] = hmac.new(secret.encode(), original.encode(), hashlib.sha256).hexdigest()
    headers["Content-Type"] = "application/json"
    return headers


class XTVerifier:
    def __init__(self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def _get(self, client: httpx.AsyncClient, path: str, uid: str, **params: int):
        # A shared limit across Telegram users, including every step of a check.
        async with self._lock:
            delay = 0.5 - (time.monotonic() - self._last_request)
            if delay > 0:
                await asyncio.sleep(delay)
            query = urlencode(sorted({"uid": uid, **params}.items()))
            headers = signed_headers(self.settings.xt_api_key, self.settings.xt_api_secret,
                                     path, query, time.time_ns() // 1_000_000)
            self._last_request = time.monotonic()
            try:
                response = await client.get(f"https://api.xt.com{path}?{query}", headers=headers)
                response.raise_for_status()
                data = json.loads(response.text, parse_float=Decimal)
            except (httpx.HTTPError, ValueError):
                raise XTUnavailable("XT request unavailable") from None
            if not isinstance(data, dict) or type(data.get("rc")) is not int or data["rc"] != 0 or "result" not in data:
                raise XTUnavailable("XT rejected request or returned invalid data")
            return data["result"]

    async def verify(
        self, uid: str, *, start_ms: int | None = None, end_ms: int | None = None,
    ) -> Eligibility:
        if not self.settings.xt_ready or normalize_uid(uid) != uid:
            raise XTUnavailable("XT verification is not configured or UID is invalid")
        # Redirects are disabled so signed headers cannot be forwarded to another host.
        async with httpx.AsyncClient(timeout=10, follow_redirects=False, transport=self.transport) as client:
            invited = await self._get(client, "/v4/referal/invite/check", uid)
            if type(invited) is not bool:
                raise XTUnavailable("Invalid referral response")
            if not invited:
                return Eligibility(referred=False)
            info = await self._get(client, "/v4/referal/invite/single/user/info", uid)
            if not isinstance(info, dict) or str(info.get("uid")) != uid:
                raise XTUnavailable("User identity mismatch")
            code = info.get("registerInviteCode")
            if not isinstance(code, (str, int)) or isinstance(code, bool):
                raise XTUnavailable("Registration referral code unavailable")
            if str(code) != self.settings.xt_referral_code:
                return Eligibility(referred=False)
            balance_data = await self._get(client, "/v4/referal/invite/user/balance", uid)
            if not isinstance(balance_data, dict) or str(balance_data.get("userId")) != uid:
                raise XTUnavailable("Balance identity mismatch")
            try:
                balance = Decimal(str(balance_data["balance"]))
            except (KeyError, InvalidOperation, ValueError):
                raise XTUnavailable("Total balance unavailable") from None
            if not balance.is_finite():
                raise XTUnavailable("Invalid total balance")
            if balance < MINIMUM_BALANCE and start_ms is None:
                return Eligibility(referred=True)

            latest = time.time_ns() // 1_000_000 if end_ms is None else end_ms
            if start_ms is None:
                registered_at = str(info.get("registerTime", ""))
                if not re.fullmatch(r"[0-9]{12,13}", registered_at) or int(registered_at) > latest:
                    raise XTUnavailable("XT registration time unavailable")
                start_ms = int(registered_at)
            traded = await self._has_futures_trade(client, uid, start_ms, latest)
            return Eligibility(referred=True, sufficient_balance=balance >= MINIMUM_BALANCE, traded_futures=traded)

    async def _has_futures_trade(
        self, client: httpx.AsyncClient, uid: str, start_ms: int, end_ms: int,
    ) -> bool:
        # Search newest first, with one result per request. XT caps each interval at 90 days.
        while end_ms >= start_ms:
            window_start = max(start_ms, end_ms - FUTURES_WINDOW_MS)
            result = await self._get(
                client, "/v4/referal/invite/user/futures-trades", uid,
                startTime=window_start, endTime=end_ms, limit=1,
            )
            if not isinstance(result, dict):
                raise XTUnavailable("Invalid futures response")
            items = result.get("items")
            if not isinstance(items, list):
                raise XTUnavailable("Futures trades unavailable")
            if items:
                fill = items[0]
                if not isinstance(fill, dict):
                    raise XTUnavailable("Invalid futures trade")
                timestamp = str(fill.get("ts", ""))
                if (
                    str(fill.get("uid")) != uid or fill.get("bizType") != "futures"
                    or not re.fullmatch(r"[1-9][0-9]{0,19}", str(fill.get("fillId", "")))
                    or not re.fullmatch(r"[0-9]{1,13}", timestamp)
                    or not window_start <= int(timestamp) <= end_ms
                ):
                    raise XTUnavailable("Futures trade did not match the query")
                return True
            if result.get("hasNext") is not False:
                raise XTUnavailable("Incomplete futures response")
            end_ms = window_start - 1
        return False
