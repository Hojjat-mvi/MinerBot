"""SQLite schema and migrations for the bot's persistent data."""

import sqlite3
import time

WEEK_MS = 7 * 24 * 60 * 60 * 1000


def initialize_schema(connection: sqlite3.Connection) -> None:
    """Apply schema changes and seed the broadcast audience atomically."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""CREATE TABLE IF NOT EXISTS contacts (
            telegram_user_id INTEGER PRIMARY KEY,
            phone_number TEXT NOT NULL,
            consent_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            xt_uid TEXT,
            xt_status TEXT,
            xt_checked_at TEXT
        )""")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(contacts)")}
        # Older installations have phone records without the XT fields.
        for name in ("xt_uid", "xt_status", "xt_checked_at"):
            if name not in columns:
                connection.execute(f"ALTER TABLE contacts ADD COLUMN {name} TEXT")
        connection.execute("""CREATE TABLE IF NOT EXISTS reward_bindings (
            xt_uid TEXT PRIMARY KEY, telegram_user_id INTEGER NOT NULL UNIQUE,
            approved_by INTEGER NOT NULL, approved_at TEXT NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS ownership_requests (
            telegram_user_id INTEGER PRIMARY KEY, xt_uid TEXT NOT NULL,
            requested_at TEXT NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS reward_admissions (
            invite_hash TEXT PRIMARY KEY, telegram_user_id INTEGER NOT NULL,
            xt_uid TEXT NOT NULL, channel_id INTEGER NOT NULL,
            expires_at INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS vip_joins (
            telegram_user_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            PRIMARY KEY (telegram_user_id, channel_id)
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS xt_check_limits (
            telegram_user_id INTEGER PRIMARY KEY, next_check_at REAL NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS broadcast_users (
            telegram_user_id INTEGER PRIMARY KEY, subscribed INTEGER NOT NULL DEFAULT 1
        )""")
        connection.execute("CREATE TABLE IF NOT EXISTS app_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        connection.execute("""CREATE TABLE IF NOT EXISTS vip_reviews (
            telegram_user_id INTEGER PRIMARY KEY,
            checked_through_ms INTEGER NOT NULL,
            next_check_ms INTEGER NOT NULL,
            review_reason TEXT,
            paused INTEGER NOT NULL DEFAULT 0
        )""")
        review_columns = {row[1] for row in connection.execute("PRAGMA table_info(vip_reviews)")}
        if "paused" not in review_columns:
            connection.execute("ALTER TABLE vip_reviews ADD COLUMN paused INTEGER NOT NULL DEFAULT 0")
        connection.execute("CREATE INDEX IF NOT EXISTS vip_reviews_due ON vip_reviews (next_check_ms)")
        if connection.execute("SELECT 1 FROM app_metadata WHERE key='vip_reviews_migrated'").fetchone() is None:
            # Existing bindings start a fresh activity window when weekly checks are introduced.
            now_ms = time.time_ns() // 1_000_000
            connection.execute(
                """
                INSERT OR IGNORE INTO vip_reviews (telegram_user_id, checked_through_ms, next_check_ms)
                SELECT telegram_user_id, ?, ? FROM reward_bindings JOIN contacts USING (telegram_user_id)
                WHERE reward_bindings.xt_uid = contacts.xt_uid
                """,
                (now_ms, now_ms + WEEK_MS),
            )
            # A cached decision under the old deposit rule is not a balance or futures decision.
            connection.execute(
                "UPDATE contacts SET xt_status = 'legacy_' || xt_status "
                "WHERE xt_status IN ('eligible', 'below_threshold')"
            )
            connection.execute("INSERT INTO app_metadata VALUES ('vip_reviews_migrated', '1')")
        if connection.execute("SELECT 1 FROM app_metadata WHERE key='broadcast_users_migrated'").fetchone() is None:
            connection.execute("INSERT OR IGNORE INTO broadcast_users (telegram_user_id) SELECT telegram_user_id FROM contacts")
            connection.execute("INSERT INTO app_metadata VALUES ('broadcast_users_migrated', '1')")
        connection.execute("""CREATE TABLE IF NOT EXISTS broadcasts (
            id TEXT PRIMARY KEY, admin_id INTEGER NOT NULL, body TEXT NOT NULL,
            state TEXT NOT NULL, created_at REAL NOT NULL
        )""")
        connection.execute("""CREATE TABLE IF NOT EXISTS broadcast_deliveries (
            broadcast_id TEXT NOT NULL, telegram_user_id INTEGER NOT NULL,
            state TEXT NOT NULL DEFAULT 'pending',
            PRIMARY KEY (broadcast_id, telegram_user_id)
        )""")
        # Each send removes a row from this index, keeping recipient lookup fast as the job progresses.
        connection.execute(
            "CREATE INDEX IF NOT EXISTS broadcast_pending_recipients "
            "ON broadcast_deliveries (broadcast_id, telegram_user_id) WHERE state='pending'"
        )
