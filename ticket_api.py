"""Private authenticated HTTPS ingress for website support tickets."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from telegram import Bot
from telegram.constants import ChatType

from minerbot.config import load_settings

logger = logging.getLogger("ticket_api")
MAX_BODY = 8192
MAX_AGE_SECONDS = 300
ID_PATTERN = re.compile(r"^[0-9a-f-]{36}$")
DATA_DIR = os.getenv("DATA_DIR", "/app/data")
DB_PATH = os.path.join(DATA_DIR, "ticket_delivery.sqlite3")
DB_LOCK = threading.Lock()


def ticket_was_sent(ticket_id: str) -> bool:
    os.makedirs(DATA_DIR, exist_ok=True)
    with sqlite3.connect(DB_PATH) as db:
        db.execute("CREATE TABLE IF NOT EXISTS sent_tickets (ticket_id TEXT PRIMARY KEY, sent_at INTEGER NOT NULL)")
        return db.execute("SELECT 1 FROM sent_tickets WHERE ticket_id = ?", (ticket_id,)).fetchone() is not None


def mark_ticket_sent(ticket_id: str) -> None:
    with sqlite3.connect(DB_PATH) as db:
        db.execute("INSERT OR IGNORE INTO sent_tickets(ticket_id, sent_at) VALUES (?, ?)", (ticket_id, int(time.time())))


class TicketHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        # Ticket payloads and auth headers are private customer data.
        return

    def respond(self, status: int, payload: dict):
        encoded = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        if self.path != "/health":
            self.respond(404, {"error": "not_found"})
            return
        self.respond(200, {"ok": True})

    def do_POST(self):
        settings = load_settings()
        if not settings.ticket_ingress_secret or not settings.support_group_id:
            self.respond(503, {"error": "not_configured"})
            return
        if self.path != "/tickets":
            self.respond(404, {"error": "not_found"})
            return
        if self.headers.get("Transfer-Encoding"):
            self.respond(400, {"error": "invalid_request"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.respond(400, {"error": "invalid_length"})
            return
        if length < 1 or length > MAX_BODY:
            self.respond(413, {"error": "invalid_size"})
            return
        timestamp = self.headers.get("X-Ticket-Timestamp", "")
        signature = self.headers.get("X-Ticket-Signature", "")
        if not timestamp.isdigit() or abs(int(time.time()) - int(timestamp)) > MAX_AGE_SECONDS:
            self.respond(401, {"error": "invalid_timestamp"})
            return
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            self.respond(415, {"error": "json_required"})
            return
        body = self.rfile.read(length)
        expected = hmac.new(settings.ticket_ingress_secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            self.respond(401, {"error": "unauthorized"})
            return
        try:
            ticket = json.loads(body)
            if not isinstance(ticket, dict) or not ID_PATTERN.fullmatch(str(ticket.get("id", ""))):
                raise ValueError
            name, phone = str(ticket["name"]), str(ticket["phone"])
            message, product = str(ticket["message"]), str(ticket.get("product", ""))
            if not 2 <= len(name) <= 120 or not 1 <= len(phone) <= 32 or not 5 <= len(message) <= 3000 or len(product) > 200:
                raise ValueError
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            self.respond(400, {"error": "invalid_ticket"})
            return

        text = f"🎫 تیکت پشتیبانی\nشناسه: {ticket['id']}\nنام: {name}\nشماره تماس: {phone}"
        if product:
            text += f"\nمحصول: {product}"
        text += f"\nمتن پیام:\n{message}"
        try:
            with DB_LOCK:
                if ticket_was_sent(ticket["id"]):
                    self.respond(200, {"ok": True, "ticket_id": ticket["id"], "duplicate": True})
                    return
                asyncio.run(send_to_group(settings.token, settings.support_group_id, text))
                mark_ticket_sent(ticket["id"])
        except Exception as error:
            logger.error("Ticket delivery failed (%s)", type(error).__name__)
            self.respond(502, {"error": "telegram_delivery_failed"})
            return
        self.respond(200, {"ok": True, "ticket_id": ticket["id"]})


async def send_to_group(token: str, chat_id: int, text: str):
    async with Bot(token) as bot:
        chat = await bot.get_chat(chat_id)
        if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
            raise ValueError("Configured support chat is not a group")
        for offset in range(0, len(text), 3900):
            await bot.send_message(chat_id=chat_id, text=text[offset:offset + 3900])


def main():
    settings = load_settings()
    if not settings.ticket_ingress_secret or not settings.support_group_id:
        raise SystemExit("Set TICKET_INGRESS_SECRET and SUPPORT_GROUP_ID before starting ticket_api.")
    host = os.getenv("TICKET_API_HOST", "127.0.0.1")
    port = int(os.getenv("TICKET_API_PORT", "8080"))
    server = ThreadingHTTPServer((host, port), TicketHandler)
    server.timeout = 10
    server.daemon_threads = True
    Thread(target=server.serve_forever, daemon=True).start()
    logger.info("Ticket API listening on %s:%s", host, port)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
