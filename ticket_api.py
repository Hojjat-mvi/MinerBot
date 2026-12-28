"""Authenticated website ticket forwarding to the Telegram support group."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from telegram import Bot
from telegram.constants import ChatType

from minerbot.config import Settings, load_settings
from minerbot.logging_setup import configure_logging
from minerbot.presentation import TELEGRAM_TEXT_LIMIT, utf16_length

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 8192
MAX_REQUEST_AGE_SECONDS = 300
SOCKET_TIMEOUT_SECONDS = 10
DATABASE_WAIT_SECONDS = 30
TICKET_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
TIMESTAMP = re.compile(r"[0-9]{1,12}")
SIGNATURE = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Ticket:
    id: str
    name: str
    phone: str
    message: str
    product: str

    @classmethod
    def from_json(cls, body: bytes) -> "Ticket":
        fields = json.loads(body)
        if not isinstance(fields, dict):
            raise ValueError("Expected a JSON object")
        ticket_id = fields.get("id")
        if not isinstance(ticket_id, str) or not TICKET_ID.fullmatch(ticket_id):
            raise ValueError("Expected a canonical ticket ID")

        for field, minimum, maximum in (
            ("name", 2, 120), ("phone", 1, 32), ("message", 5, 3000), ("product", 0, 200),
        ):
            value = fields.get(field, "" if field == "product" else None)
            if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
                raise ValueError(f"Invalid ticket field: {field}")
            fields[field] = value.strip()
        return cls(ticket_id, fields["name"], fields["phone"], fields["message"], fields["product"])

    def telegram_text(self) -> str:
        fields = [
            "🎫 تیکت پشتیبانی",
            f"شناسه: {self.id}",
            f"نام: {self.name}",
            f"شماره تماس: {self.phone}",
        ]
        if self.product:
            fields.append(f"محصول: {self.product}")
        fields.extend(("متن پیام:", self.message))
        return "\n".join(fields)


class TicketDelivery:
    def __init__(self, settings: Settings):
        if settings.support_group_id is None:
            raise ValueError("Set SUPPORT_GROUP_ID before starting ticket_api.")
        self.token = settings.token
        self.chat_id = settings.support_group_id
        self.path = settings.data_dir / "ticket_delivery.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.path.chmod(0o600)
            db.execute("""
                CREATE TABLE IF NOT EXISTS sent_tickets (
                    ticket_id TEXT PRIMARY KEY, sent_at INTEGER NOT NULL
                )
            """)

    def send(self, ticket_id: str, text: str) -> bool:
        """Return True when the ticket has already been delivered."""
        with closing(sqlite3.connect(self.path, timeout=DATABASE_WAIT_SECONDS)) as db, db:
            # SQLite serializes the check and delivery even across service processes.
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM sent_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone():
                return True
            asyncio.run(send_to_group(self.token, self.chat_id, text))
            db.execute("INSERT INTO sent_tickets VALUES (?, ?)", (ticket_id, int(time.time())))
        return False


class TicketRequestError(Exception):
    def __init__(self, status: HTTPStatus, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class TicketHandler(BaseHTTPRequestHandler):
    server: "TicketServer"

    def setup(self) -> None:
        self.request.settimeout(SOCKET_TIMEOUT_SECONDS)
        super().setup()

    def log_message(self, _format, *_args) -> None:
        # Keep customer data and authentication headers out of request logs.
        pass

    def respond(self, status: HTTPStatus, payload: dict) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        if self.path == "/health":
            self.respond(HTTPStatus.OK, {"ok": True})
        else:
            self.respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/tickets":
            self.respond(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            ticket = Ticket.from_json(self.read_authenticated_body())
            text = ticket.telegram_text()
            # A single Telegram message avoids partially delivered tickets on retry.
            if utf16_length(text) > TELEGRAM_TEXT_LIMIT:
                raise ValueError("Ticket exceeds the Telegram message limit")
        except TicketRequestError as error:
            self.respond(error.status, {"error": error.code})
            return
        except (ValueError, RecursionError):
            self.respond(HTTPStatus.BAD_REQUEST, {"error": "invalid_ticket"})
            return

        try:
            duplicate = self.server.delivery.send(ticket.id, text)
        except Exception as error:
            logger.error("Ticket delivery failed (%s)", type(error).__name__)
            self.respond(HTTPStatus.BAD_GATEWAY, {"error": "telegram_delivery_failed"})
            return
        response = {"ok": True, "ticket_id": ticket.id}
        if duplicate:
            response["duplicate"] = True
        self.respond(HTTPStatus.OK, response)

    def read_authenticated_body(self) -> bytes:
        if "Transfer-Encoding" in self.headers:
            raise TicketRequestError(HTTPStatus.BAD_REQUEST, "invalid_request")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
            raise TicketRequestError(HTTPStatus.BAD_REQUEST, "invalid_length")
        length = int(lengths[0])
        if not 1 <= length <= MAX_BODY_BYTES:
            raise TicketRequestError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "invalid_size")
        timestamp = self.headers.get("X-Ticket-Timestamp", "")
        if not TIMESTAMP.fullmatch(timestamp) or abs(int(time.time()) - int(timestamp)) > MAX_REQUEST_AGE_SECONDS:
            raise TicketRequestError(HTTPStatus.UNAUTHORIZED, "invalid_timestamp")
        signature = self.headers.get("X-Ticket-Signature", "")
        if not SIGNATURE.fullmatch(signature):
            raise TicketRequestError(HTTPStatus.UNAUTHORIZED, "unauthorized")
        content_type = self.headers.get("Content-Type", "").partition(";")[0].strip().lower()
        if content_type != "application/json":
            raise TicketRequestError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "json_required")
        try:
            body = self.rfile.read(length)
        except TimeoutError:
            raise TicketRequestError(HTTPStatus.REQUEST_TIMEOUT, "body_timeout") from None
        if len(body) != length:
            raise TicketRequestError(HTTPStatus.BAD_REQUEST, "incomplete_body")

        # The website signs the exact body bytes, including any JSON whitespace.
        signed = timestamp.encode("ascii") + b"." + body
        expected = hmac.new(self.server.secret, signed, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise TicketRequestError(HTTPStatus.UNAUTHORIZED, "unauthorized")
        return body


class TicketServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], settings: Settings):
        self.secret = settings.ticket_ingress_secret.encode("utf-8")
        self.delivery = TicketDelivery(settings)
        super().__init__(address, TicketHandler)


async def send_to_group(token: str, chat_id: int, text: str) -> None:
    async with Bot(token) as bot:
        chat = await bot.get_chat(chat_id)
        if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
            raise ValueError("Configured support chat is not a group")
        await bot.send_message(chat_id=chat_id, text=text)


def main() -> None:
    try:
        settings = load_settings()
        if not settings.ticket_ingress_secret or settings.support_group_id is None:
            raise ValueError("Set TICKET_INGRESS_SECRET and SUPPORT_GROUP_ID before starting ticket_api.")
        port = int(os.getenv("TICKET_API_PORT", "8080"))
        if not 1 <= port <= 65535:
            raise ValueError("TICKET_API_PORT must be between 1 and 65535.")
    except ValueError as error:
        raise SystemExit(str(error)) from None

    configure_logging(settings)
    host = os.getenv("TICKET_API_HOST", "127.0.0.1")
    with TicketServer((host, port), settings) as server:
        logger.info("Ticket API listening on %s:%s", host, port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
