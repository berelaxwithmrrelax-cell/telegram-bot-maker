"""SQLite storage layer for the Telegram Bot Maker factory."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

VALID_TEMPLATES = ("welcome", "support", "echo", "faq", "feedback")


@dataclass(frozen=True)
class ManagedBot:
    id: int
    owner_id: int
    tg_bot_id: int
    bot_username: str
    token: str
    template: str
    welcome_text: str
    status: str
    message_count: int
    created_at: str


@dataclass(frozen=True)
class FaqRule:
    id: int
    bot_record_id: int
    keyword: str
    reply_text: str


def mask_token(token: str) -> str:
    if len(token) <= 12:
        return "***"
    return f"{token[:6]}...{token[-4:]}"


class FactoryStore:
    """Persists user-created Telegram bots, FAQ rules, users, and stats."""

    def __init__(self, db_path: str = "bot_factory.db") -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS managed_bots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    owner_id INTEGER NOT NULL,
                    tg_bot_id INTEGER NOT NULL,
                    bot_username TEXT NOT NULL,
                    token TEXT NOT NULL UNIQUE,
                    template TEXT NOT NULL,
                    welcome_text TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'running',
                    message_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS faq_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_record_id INTEGER NOT NULL REFERENCES managed_bots(id) ON DELETE CASCADE,
                    keyword TEXT NOT NULL,
                    reply_text TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS bot_users (
                    bot_record_id INTEGER NOT NULL REFERENCES managed_bots(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL,
                    first_seen TEXT NOT NULL DEFAULT (datetime('now')),
                    PRIMARY KEY (bot_record_id, user_id)
                );
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(managed_bots)").fetchall()
            }
            if "message_count" not in cols:
                conn.execute(
                    "ALTER TABLE managed_bots ADD COLUMN message_count INTEGER NOT NULL DEFAULT 0"
                )

    def add_bot(
        self,
        owner_id: int,
        tg_bot_id: int,
        bot_username: str,
        token: str,
        template: str,
        welcome_text: str,
    ) -> ManagedBot:
        if template not in VALID_TEMPLATES:
            raise ValueError(f"Unsupported template: {template}")
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO managed_bots (owner_id, tg_bot_id, bot_username, token, template, welcome_text, status)
                    VALUES (?, ?, ?, ?, ?, ?, 'running')
                    """,
                    (owner_id, tg_bot_id, bot_username, token.strip(), template, welcome_text.strip()),
                )
                record_id = int(cur.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise ValueError("This bot token is already registered.") from exc
        record = self.get_bot(record_id)
        assert record is not None
        return record

    def get_bot(self, record_id: int) -> ManagedBot | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM managed_bots WHERE id = ?", (record_id,)).fetchone()
        return self._row_to_bot(row) if row else None

    def get_owner_bot(self, record_id: int, owner_id: int) -> ManagedBot | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ).fetchone()
        return self._row_to_bot(row) if row else None

    def list_owner_bots(self, owner_id: int) -> list[ManagedBot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM managed_bots WHERE owner_id = ? ORDER BY id DESC",
                (owner_id,),
            ).fetchall()
        return [self._row_to_bot(r) for r in rows]

    def list_running_bots(self) -> list[ManagedBot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM managed_bots WHERE status = 'running' ORDER BY id ASC"
            ).fetchall()
        return [self._row_to_bot(r) for r in rows]

    def set_status(self, record_id: int, owner_id: int, status: str) -> ManagedBot:
        if status not in ("running", "stopped"):
            raise ValueError("Invalid status.")
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE managed_bots SET status = ? WHERE id = ? AND owner_id = ?",
                (status, record_id, owner_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Bot not found.")
        record = self.get_bot(record_id)
        assert record is not None
        return record

    def update_welcome(self, record_id: int, owner_id: int, welcome_text: str) -> ManagedBot:
        cleaned = welcome_text.strip()
        if not cleaned:
            raise ValueError("Welcome text cannot be empty.")
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE managed_bots SET welcome_text = ? WHERE id = ? AND owner_id = ?",
                (cleaned, record_id, owner_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Bot not found.")
        record = self.get_bot(record_id)
        assert record is not None
        return record

    def delete_bot(self, record_id: int, owner_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Bot not found.")

    def add_faq_rule(self, record_id: int, owner_id: int, keyword: str, reply_text: str) -> FaqRule:
        kw = keyword.strip().lower()
        ans = reply_text.strip()
        if not kw or not ans:
            raise ValueError("Both keyword and reply text are required.")
        with self._connect() as conn:
            bot_row = conn.execute(
                "SELECT 1 FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ).fetchone()
            if not bot_row:
                raise ValueError("Bot not found.")
            cur = conn.execute(
                "INSERT INTO faq_rules (bot_record_id, keyword, reply_text) VALUES (?, ?, ?)",
                (record_id, kw, ans),
            )
            rule_id = int(cur.lastrowid)
        return FaqRule(id=rule_id, bot_record_id=record_id, keyword=kw, reply_text=ans)

    def list_faq_rules(self, record_id: int) -> list[FaqRule]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, bot_record_id, keyword, reply_text FROM faq_rules WHERE bot_record_id = ? ORDER BY id ASC",
                (record_id,),
            ).fetchall()
        return [
            FaqRule(
                id=r["id"],
                bot_record_id=r["bot_record_id"],
                keyword=r["keyword"],
                reply_text=r["reply_text"],
            )
            for r in rows
        ]

    def clear_faq_rules(self, record_id: int, owner_id: int) -> int:
        with self._connect() as conn:
            bot_row = conn.execute(
                "SELECT 1 FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ).fetchone()
            if not bot_row:
                raise ValueError("Bot not found.")
            cur = conn.execute("DELETE FROM faq_rules WHERE bot_record_id = ?", (record_id,))
            return cur.rowcount

    def find_faq_match(self, record_id: int, message_text: str) -> str | None:
        lowered = message_text.lower()
        for rule in self.list_faq_rules(record_id):
            if rule.keyword in lowered:
                return rule.reply_text
        return None

    def record_interaction(self, record_id: int, user_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE managed_bots SET message_count = message_count + 1 WHERE id = ?",
                (record_id,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO bot_users (bot_record_id, user_id) VALUES (?, ?)",
                (record_id, user_id),
            )

    def get_user_count(self, record_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM bot_users WHERE bot_record_id = ?",
                (record_id,),
            ).fetchone()
        return int(row["cnt"]) if row else 0

    def list_bot_user_ids(self, record_id: int) -> list[int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT user_id FROM bot_users WHERE bot_record_id = ?",
                (record_id,),
            ).fetchall()
        return [int(r["user_id"]) for r in rows]

    @staticmethod
    def _row_to_bot(row: sqlite3.Row) -> ManagedBot:
        return ManagedBot(
            id=row["id"],
            owner_id=row["owner_id"],
            tg_bot_id=row["tg_bot_id"],
            bot_username=row["bot_username"],
            token=row["token"],
            template=row["template"],
            welcome_text=row["welcome_text"],
            status=row["status"],
            message_count=int(row["message_count"]),
            created_at=row["created_at"],
        )
