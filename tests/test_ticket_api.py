"""Offline checks for authenticated ticket delivery and request validation."""

import hashlib
import hmac
import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from minerbot.config import Settings
from ticket_api import MAX_BODY_BYTES, TicketDelivery, TicketHandler

SECRET = b"offline-test-secret-with-32-bytes"
TICKET_ID = "63d0a36d-e901-4d86-b1c6-40edcc4c901a"


class TicketHandlerTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "id": TICKET_ID, "name": "Sample Name", "phone": "+15551234567",
            "message": "Please contact me.", "product": "Lightning node",
        }
        self.delivery = Mock()
        self.delivery.send.return_value = False

    def request(self, *, body=None, timestamp=None, signature=None, length=None):
        body = body if body is not None else json.dumps(self.payload, ensure_ascii=False).encode()
        timestamp = timestamp if timestamp is not None else str(int(time.time()))
        if signature is None:
            signature = hmac.new(SECRET, timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
        headers = (
            "POST /tickets HTTP/1.0\r\n"
            f"Content-Length: {len(body) if length is None else length}\r\n"
            "Content-Type: application/json\r\n"
            f"X-Ticket-Timestamp: {timestamp}\r\n"
            f"X-Ticket-Signature: {signature}\r\n\r\n"
        )
        handler = TicketHandler.__new__(TicketHandler)
        handler.rfile = BytesIO(headers.encode("latin-1") + body)
        handler.wfile = BytesIO()
        handler.client_address = ("127.0.0.1", 0)
        handler.server = SimpleNamespace(secret=SECRET, delivery=self.delivery)
        handler.handle_one_request()
        response, _, payload = handler.wfile.getvalue().partition(b"\r\n\r\n")
        return int(response.split()[1]), json.loads(payload)

    def test_valid_request_forwards_the_ticket(self):
        self.assertEqual(self.request(), (200, {"ok": True, "ticket_id": TICKET_ID}))
        ticket_id, text = self.delivery.send.call_args.args
        self.assertEqual(ticket_id, TICKET_ID)
        self.assertIn(self.payload["message"], text)

    def test_duplicate_response_preserves_the_original_contract(self):
        self.delivery.send.return_value = True
        status, response = self.request()
        self.assertEqual(status, 200)
        self.assertTrue(response["duplicate"])

    def test_bad_signature_and_expired_timestamp_do_not_deliver(self):
        for args in ({"signature": "0" * 64}, {"timestamp": str(int(time.time()) - 301)}):
            with self.subTest(args=args):
                self.assertEqual(self.request(**args)[0], 401)
        self.delivery.send.assert_not_called()

    def test_rejects_truncated_request_body(self):
        self.assertEqual(self.request(body=b"{}", length=20), (400, {"error": "incomplete_body"}))
        self.delivery.send.assert_not_called()

    def test_rejects_non_string_fields_and_noncanonical_ids(self):
        for field, value in (("message", {"body": "Hello"}), ("id", "-" * 36)):
            with self.subTest(field=field):
                body = json.dumps(self.payload | {field: value}).encode()
                self.assertEqual(self.request(body=body), (400, {"error": "invalid_ticket"}))
        self.delivery.send.assert_not_called()

    def test_rejects_text_that_would_require_multiple_telegram_messages(self):
        self.payload["message"] = "🙂" * 1950 + "a" * 200
        body = json.dumps(self.payload, ensure_ascii=False).encode()
        self.assertLessEqual(len(body), MAX_BODY_BYTES)
        self.assertEqual(self.request(body=body), (400, {"error": "invalid_ticket"}))
        self.delivery.send.assert_not_called()


class TicketDeliveryTests(unittest.TestCase):
    def test_concurrent_retries_and_restart_do_not_send_a_second_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(token="123:fake", data_dir=Path(directory), support_group_id=-100123)
            workers = [TicketDelivery(settings), TicketDelivery(settings)]
            first_delivery_started = Event()
            release_delivery = Event()
            ready = Barrier(len(workers))

            async def deliver(*_args):
                first_delivery_started.set()
                if not release_delivery.wait(timeout=3):
                    raise TimeoutError("Test delivery was not released")

            def send_ticket(worker):
                ready.wait(timeout=3)
                return worker.send(TICKET_ID, "Example ticket")

            with patch("ticket_api.send_to_group", new_callable=AsyncMock) as send:
                send.side_effect = deliver
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = [pool.submit(send_ticket, worker) for worker in workers]
                    try:
                        self.assertTrue(first_delivery_started.wait(timeout=3))
                    finally:
                        release_delivery.set()
                    results = [result.result() for result in results]
                self.assertCountEqual(results, [False, True])
                self.assertTrue(TicketDelivery(settings).send(TICKET_ID, "Example ticket"))
                send.assert_awaited_once()

    def test_failed_delivery_can_be_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(token="123:fake", data_dir=Path(directory), support_group_id=-100123)
            worker = TicketDelivery(settings)
            with patch("ticket_api.send_to_group", new_callable=AsyncMock) as send:
                send.side_effect = [RuntimeError("temporary error"), None]
                with self.assertRaises(RuntimeError):
                    worker.send(TICKET_ID, "Example ticket")
                self.assertFalse(worker.send(TICKET_ID, "Example ticket"))
                self.assertTrue(worker.send(TICKET_ID, "Example ticket"))
                self.assertEqual(send.await_count, 2)
