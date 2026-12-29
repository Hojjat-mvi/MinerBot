"""Offline regression tests for free VIP activity reviews."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from telegram.constants import ChatMemberStatus

from minerbot.config import Settings
from minerbot.contacts import ContactStore
from minerbot.database import WEEK_MS
from minerbot.vip_reviews import RETRY_MS, review_due_members, vip_review_command
from minerbot.xt import Eligibility, XTUnavailable

BASELINE = 1767225600000
CHECK_AT = BASELINE + WEEK_MS


class VIPReviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = ContactStore(Path(directory.name) / "contacts.sqlite3")
        self.store.save(42, "+15551234567")
        self.store.save_uid(42, "123456", status="eligible")
        self.store.claim_binding(42, "123456", checked_ms=BASELINE)
        self.bot = SimpleNamespace(
            get_chat_member=AsyncMock(return_value=SimpleNamespace(status=ChatMemberStatus.MEMBER)),
            send_message=AsyncMock(),
        )
        self.verifier = SimpleNamespace(verify=AsyncMock(return_value=Eligibility(True, True, True)))
        self.application = SimpleNamespace(bot=self.bot, bot_data={
            "contacts": self.store,
            "settings": Settings(token="fake", xt_reward_channel_id=-100123, trade_admin_ids=(99,)),
            "xt_verifier": self.verifier,
        })

    async def review(self, time_ms):
        with patch("minerbot.vip_reviews.time.time_ns", return_value=time_ms * 1_000_000):
            await review_due_members(self.application)

    async def test_only_checks_after_a_week_and_counts_new_fills(self):
        await self.review(CHECK_AT - 1)
        self.verifier.verify.assert_not_awaited()
        await self.review(CHECK_AT)
        self.verifier.verify.assert_awaited_once_with("123456", start_ms=BASELINE + 1, end_ms=CHECK_AT)
        self.assertEqual(self.store.flagged_vip_reviews(), [])
        self.assertEqual(self.store.due_vip_reviews(CHECK_AT + WEEK_MS), [(42, "123456", CHECK_AT)])

    async def test_both_failures_flag_without_removing_membership(self):
        self.verifier.verify.return_value = Eligibility(True)
        await self.review(CHECK_AT)
        self.assertEqual(self.store.flagged_vip_reviews(), [(42, "balance_and_activity", CHECK_AT)])

    async def test_exchange_error_keeps_prior_flag_and_retries_same_window(self):
        self.verifier.verify.return_value = Eligibility(True, True)
        await self.review(CHECK_AT)
        self.verifier.verify.side_effect = XTUnavailable()
        next_check = CHECK_AT + WEEK_MS
        await self.review(next_check)
        self.assertEqual(self.store.flagged_vip_reviews(), [(42, "no_futures_trade", CHECK_AT)])
        self.assertEqual(self.store.due_vip_reviews(next_check + RETRY_MS - 1), [])
        self.verifier.verify.side_effect = None
        self.verifier.verify.return_value = Eligibility(True, True, True)
        await self.review(next_check + RETRY_MS)
        self.verifier.verify.assert_awaited_with("123456", start_ms=CHECK_AT + 1, end_ms=next_check + RETRY_MS)
        self.assertEqual(self.store.flagged_vip_reviews(), [])

    async def test_users_outside_the_vip_channel_are_not_flagged(self):
        self.bot.get_chat_member.return_value = SimpleNamespace(status=ChatMemberStatus.LEFT)
        await self.review(CHECK_AT)
        self.verifier.verify.assert_not_awaited()
        self.assertEqual(self.store.due_vip_reviews(CHECK_AT + WEEK_MS), [])

    def test_phone_reregistration_cannot_reset_an_existing_flag(self):
        self.store.finish_vip_review(42, BASELINE, CHECK_AT, "no_futures_trade")
        self.store.delete(42)
        self.store.save(42, "+15551234567")
        self.store.save_uid(42, "123456", status="eligible")
        self.store.claim_binding(42, "123456", checked_ms=CHECK_AT + 1000)
        self.assertEqual(self.store.flagged_vip_reviews(), [(42, "no_futures_trade", CHECK_AT)])
        self.assertEqual(self.store.due_vip_reviews(CHECK_AT + WEEK_MS), [])

    async def test_admin_can_read_flags_and_other_users_cannot(self):
        self.verifier.verify.return_value = Eligibility(True, True)
        await self.review(CHECK_AT)
        await vip_review_command(SimpleNamespace(effective_user=SimpleNamespace(id=42)), self.application)
        self.bot.send_message.assert_not_awaited()
        await vip_review_command(SimpleNamespace(effective_user=SimpleNamespace(id=99)), self.application)
        message = self.bot.send_message.await_args.kwargs
        self.assertEqual(message["chat_id"], 99)
        self.assertIn("42", message["text"])
        self.assertNotIn("123456", message["text"])
        self.assertNotIn("15551234567", message["text"])

    def test_existing_binding_starts_a_fresh_week_after_migration(self):
        with closing(sqlite3.connect(self.store.path)) as connection, connection:
            connection.execute("DROP TABLE vip_reviews")
            connection.execute("DELETE FROM app_metadata WHERE key='vip_reviews_migrated'")
        with patch("minerbot.database.time.time_ns", return_value=CHECK_AT * 1_000_000):
            migrated = ContactStore(self.store.path)
            self.assertEqual(migrated.due_vip_reviews(CHECK_AT), [])
        self.assertEqual(migrated.due_vip_reviews(CHECK_AT + WEEK_MS), [(42, "123456", CHECK_AT)])
        self.assertEqual(migrated.account(42)["xt_status"], "legacy_eligible")
