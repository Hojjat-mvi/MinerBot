"""Persistent contacts, VIP admissions, and broadcast delivery records."""

import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

from .database import WEEK_MS, initialize_schema


def normalize_phone(value: str) -> str | None:
    value = value.strip()
    if not re.fullmatch(r"\+?[1-9][0-9]{6,14}", value):
        return None
    return "+" + value.lstrip("+")


class RewardConflict(Exception):
    """A UID or Telegram account is already bound or the request is stale."""


class ContactStore:
    def __init__(self, path: Path):
        self.path = path
        self._database_uri = f"{path.absolute().as_uri()}?mode=rw"
        self._schema_ready = False
        self._schema_lock = Lock()

    def _connect(self) -> sqlite3.Connection:
        if not self._schema_ready:
            with self._schema_lock:
                if not self._schema_ready:
                    self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                    with closing(sqlite3.connect(self.path, timeout=5)) as connection:
                        self.path.chmod(0o600)
                        initialize_schema(connection)
                    self._schema_ready = True

        # If the persistent database disappears, surface the error instead of creating an empty file.
        connection = sqlite3.connect(self._database_uri, uri=True, timeout=5)
        try:
            connection.execute("PRAGMA secure_delete=ON")
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def has_contact(self, user_id: int) -> bool:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT 1 FROM contacts WHERE telegram_user_id = ?", (user_id,),
            ).fetchone()
            return row is not None

    def save(self, user_id: int, phone: str) -> None:
        phone = normalize_phone(phone)
        if phone is None:
            raise ValueError("Invalid contact phone format")
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                INSERT INTO contacts (telegram_user_id, phone_number, consent_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(telegram_user_id) DO UPDATE SET
                    phone_number = excluded.phone_number,
                    consent_at = excluded.consent_at,
                    updated_at = excluded.updated_at
                """,
                (user_id, phone, now, now),
            )

    def delete(self, user_id: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("DELETE FROM contacts WHERE telegram_user_id = ?", (user_id,))
            connection.execute("DELETE FROM ownership_requests WHERE telegram_user_id = ?", (user_id,))
            connection.execute("UPDATE vip_reviews SET paused = 1 WHERE telegram_user_id = ?", (user_id,))
            connection.execute("UPDATE reward_admissions SET consumed=1 WHERE telegram_user_id=?", (user_id,))

    def save_uid(self, user_id: int, uid: str, *, status: str) -> None:
        if not re.fullmatch(r"[1-9][0-9]{0,18}", uid) or int(uid) > 9223372036854775807:
            raise ValueError("Invalid XT UID")
        if status not in {"submitted", "unavailable", "not_referred", "below_threshold", "no_futures_trade", "eligible"}:
            raise ValueError("Invalid XT check status")
        now = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """UPDATE contacts SET xt_uid=?, xt_status=?, xt_checked_at=?, updated_at=?
                   WHERE telegram_user_id=?""",
                (uid, status, None if status == "submitted" else now, now, user_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Phone registration is required before saving an XT UID")

    def binding_matches(self, user_id: int, uid: str) -> bool:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT 1 FROM reward_bindings WHERE telegram_user_id = ? AND xt_uid = ?",
                (user_id, uid),
            ).fetchone()
            return row is not None

    def binding_conflicts(self, user_id: int, uid: str) -> bool:
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT 1 FROM reward_bindings
                WHERE (xt_uid = ? AND telegram_user_id != ?) OR (telegram_user_id = ? AND xt_uid != ?)
                """,
                (uid, user_id, user_id, uid),
            ).fetchone()
            return row is not None

    def claim_binding(self, user_id: int, uid: str, *, checked_ms: int | None = None) -> None:
        """Atomically assign an eligible UID to its first Telegram claimant."""
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            contact = connection.execute(
                "SELECT 1 FROM contacts WHERE telegram_user_id=? AND xt_uid=? AND xt_status='eligible'",
                (user_id, uid),
            ).fetchone()
            if contact is None:
                raise RewardConflict()
            existing = connection.execute(
                "SELECT xt_uid, telegram_user_id FROM reward_bindings WHERE xt_uid=? OR telegram_user_id=?",
                (uid, user_id),
            ).fetchall()
            if existing and existing != [(uid, user_id)]:
                raise RewardConflict()
            # Keep the existing schema: approved_by=0 denotes automatic XT qualification.
            connection.execute("INSERT OR IGNORE INTO reward_bindings VALUES (?, ?, 0, ?)",
                               (uid, user_id, datetime.now(timezone.utc).isoformat()))
            connection.execute("DELETE FROM ownership_requests WHERE telegram_user_id=?", (user_id,))
            now_ms = time.time_ns() // 1_000_000 if checked_ms is None else checked_ms
            connection.execute(
                "INSERT OR IGNORE INTO vip_reviews (telegram_user_id, checked_through_ms, next_check_ms) VALUES (?, ?, ?)",
                (user_id, now_ms, now_ms + WEEK_MS),
            )

    def due_vip_reviews(self, now_ms: int) -> list[tuple[int, str, int]]:
        with closing(self._connect()) as connection:
            return connection.execute(
                """
                SELECT review.telegram_user_id, binding.xt_uid, review.checked_through_ms
                FROM vip_reviews AS review JOIN reward_bindings AS binding USING (telegram_user_id)
                JOIN contacts AS contact USING (telegram_user_id)
                WHERE review.paused = 0 AND review.next_check_ms <= ?
                ORDER BY review.next_check_ms, review.telegram_user_id LIMIT 50
                """,
                (now_ms,),
            ).fetchall()

    def joined_vip_uid(self, user_id: int, channel_id: int) -> str | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT binding.xt_uid FROM vip_joins AS joined
                JOIN reward_bindings AS binding USING (telegram_user_id)
                WHERE joined.telegram_user_id = ? AND joined.channel_id = ?
                """,
                (user_id, channel_id),
            ).fetchone()
            return row[0] if row is not None else None

    def finish_vip_review(
        self, user_id: int, previous_ms: int, checked_ms: int, reason: str | None,
    ) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                """
                UPDATE vip_reviews SET checked_through_ms = ?, next_check_ms = ?, review_reason = ?, paused = 0
                WHERE telegram_user_id = ? AND checked_through_ms = ?
                """,
                (checked_ms, checked_ms + WEEK_MS, reason, user_id, previous_ms),
            )

    def defer_vip_review(self, user_id: int, previous_ms: int, retry_ms: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "UPDATE vip_reviews SET next_check_ms = ? WHERE telegram_user_id = ? AND checked_through_ms = ?",
                (retry_ms, user_id, previous_ms),
            )

    def pause_vip_review(self, user_id: int, previous_ms: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "UPDATE vip_reviews SET paused = 1 WHERE telegram_user_id = ? AND checked_through_ms = ?",
                (user_id, previous_ms),
            )

    def record_vip_join(self, user_id: int, channel_id: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute(
                "INSERT OR IGNORE INTO vip_joins (telegram_user_id, channel_id) VALUES (?, ?)",
                (user_id, channel_id),
            )
            connection.execute("UPDATE vip_reviews SET paused = 0 WHERE telegram_user_id = ?", (user_id,))

    def flagged_vip_reviews(self) -> list[tuple[int, str, int]]:
        with closing(self._connect()) as connection:
            return connection.execute(
                """
                SELECT telegram_user_id, review_reason, checked_through_ms FROM vip_reviews
                WHERE review_reason IS NOT NULL ORDER BY checked_through_ms DESC, telegram_user_id
                """,
            ).fetchall()

    def save_admission(self, user_id: int, uid: str, channel_id: int, digest: str, expires: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            eligible_binding = connection.execute(
                """
                SELECT 1
                FROM reward_bindings AS binding
                JOIN contacts AS contact USING (telegram_user_id)
                WHERE binding.telegram_user_id = ? AND binding.xt_uid = ?
                    AND (
                        (contact.xt_uid = binding.xt_uid AND contact.xt_status = 'eligible')
                        OR EXISTS (
                            SELECT 1 FROM vip_joins AS joined
                            WHERE joined.telegram_user_id = binding.telegram_user_id AND joined.channel_id = ?
                        )
                    )
                """,
                (user_id, uid, channel_id),
            ).fetchone()
            if eligible_binding is None:
                raise RewardConflict()
            connection.execute("UPDATE reward_admissions SET consumed=1 WHERE telegram_user_id=?", (user_id,))
            connection.execute(
                "INSERT INTO reward_admissions VALUES (?, ?, ?, ?, ?, 0)",
                (digest, user_id, uid, channel_id, expires),
            )

    def admission_for(self, digest: str) -> dict | None:
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute("SELECT * FROM reward_admissions WHERE invite_hash=?", (digest,)).fetchone()
            return dict(row) if row is not None else None

    def consume_admission(self, digest: str, user_id: int, now: float) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE reward_admissions SET consumed = 1
                WHERE invite_hash = ? AND telegram_user_id = ? AND consumed = 0 AND expires_at > ?
                """,
                (digest, user_id, now),
            )
            return cursor.rowcount == 1

    def take_xt_slot(self, user_id: int, now: float) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                INSERT INTO xt_check_limits (telegram_user_id, next_check_at) VALUES (?, ?)
                ON CONFLICT(telegram_user_id) DO UPDATE SET next_check_at = excluded.next_check_at
                WHERE xt_check_limits.next_check_at <= ?
                """,
                (user_id, now + 15, now),
            )
            return cursor.rowcount == 1

    def remember_user(self, user_id: int) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("INSERT OR IGNORE INTO broadcast_users (telegram_user_id) VALUES (?)", (user_id,))

    def subscribe_user(self, user_id: int, enabled: bool) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("INSERT INTO broadcast_users VALUES (?, ?) ON CONFLICT(telegram_user_id) DO UPDATE SET subscribed=excluded.subscribed", (user_id, int(enabled)))

    def is_subscribed(self, user_id: int) -> bool:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT subscribed FROM broadcast_users WHERE telegram_user_id=?", (user_id,)).fetchone()
            return bool(row and row[0])

    def broadcast_audience(self) -> int:
        with closing(self._connect()) as connection:
            return connection.execute("SELECT COUNT(*) FROM broadcast_users WHERE subscribed=1").fetchone()[0]

    def draft_broadcast(self, draft_id: str, admin_id: int, body: str, now: float) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("UPDATE broadcasts SET state='cancelled', body='' WHERE admin_id=? AND state='draft'", (admin_id,))
            connection.execute("INSERT INTO broadcasts VALUES (?, ?, ?, 'draft', ?)", (draft_id, admin_id, body, now))

    def broadcast_info(self, draft_id: str, admin_id: int) -> dict | None:
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute("SELECT * FROM broadcasts WHERE id=? AND admin_id=?", (draft_id, admin_id)).fetchone()
            return dict(row) if row else None

    def confirm_broadcast(self, draft_id: str, admin_id: int, now: float) -> bool:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM broadcasts WHERE state='running'").fetchone():
                return False
            changed = connection.execute("UPDATE broadcasts SET state='running' WHERE id=? AND admin_id=? AND state='draft' AND created_at>?", (draft_id, admin_id, now - 600)).rowcount
            if not changed:
                return False
            connection.execute("INSERT INTO broadcast_deliveries (broadcast_id, telegram_user_id) SELECT ?, telegram_user_id FROM broadcast_users WHERE subscribed=1", (draft_id,))
            return True

    def cancel_broadcast(self, draft_id: str, admin_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            return connection.execute("UPDATE broadcasts SET state='cancelled', body='' WHERE id=? AND admin_id=? AND state='draft'", (draft_id, admin_id)).rowcount == 1

    def next_broadcast_recipient(self, draft_id: str) -> int | None:
        with closing(self._connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT telegram_user_id FROM broadcast_deliveries
                WHERE broadcast_id = ? AND state = 'pending'
                ORDER BY telegram_user_id LIMIT 1
                """,
                (draft_id,),
            ).fetchone()
            if not row:
                return None
            user_id = row[0]
            connection.execute(
                "UPDATE broadcast_deliveries SET state = 'sending' WHERE broadcast_id = ? AND telegram_user_id = ?",
                (draft_id, user_id),
            )
            return user_id

    def record_delivery(self, draft_id: str, user_id: int, state: str) -> None:
        if state not in {'sent', 'failed', 'uncertain', 'skipped'}:
            raise ValueError("Invalid delivery state")
        with closing(self._connect()) as connection, connection:
            connection.execute("UPDATE broadcast_deliveries SET state=? WHERE broadcast_id=? AND telegram_user_id=?", (state, draft_id, user_id))

    def finish_broadcast(self, draft_id: str, state: str) -> None:
        if state not in {'completed', 'interrupted'}:
            raise ValueError("Invalid broadcast state")
        with closing(self._connect()) as connection, connection:
            connection.execute("UPDATE broadcast_deliveries SET state='uncertain' WHERE broadcast_id=? AND state='sending'", (draft_id,))
            connection.execute(
                "UPDATE broadcasts SET state = ?, body = '' WHERE id = ? AND state = 'running'",
                (state, draft_id),
            )

    def interrupt_broadcasts(self) -> None:
        with closing(self._connect()) as connection, connection:
            connection.execute("UPDATE broadcast_deliveries SET state='uncertain' WHERE state='sending'")
            connection.execute("UPDATE broadcasts SET state='interrupted', body='' WHERE state='running'")
            connection.execute("UPDATE broadcasts SET state='cancelled', body='' WHERE state='draft'")

    def latest_broadcast(self, admin_id: int) -> str | None:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT id FROM broadcasts WHERE admin_id=? ORDER BY created_at DESC LIMIT 1", (admin_id,)).fetchone()
            return row[0] if row else None

    def delivery_counts(self, draft_id: str) -> dict[str, int]:
        with closing(self._connect()) as connection:
            return dict(connection.execute("SELECT state, COUNT(*) FROM broadcast_deliveries WHERE broadcast_id=? GROUP BY state", (draft_id,)).fetchall())

    def account(self, user_id: int) -> dict | None:
        with closing(self._connect()) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute("SELECT * FROM contacts WHERE telegram_user_id=?", (user_id,)).fetchone()
            return dict(row) if row else None
