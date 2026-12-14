"""SQLite storage layer for the Telegram Bot Maker factory."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

VALID_TEMPLATES = ("welcome", "support", "echo")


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
    created_at: str


def mask_token(token: str) -> str:
    if len(token) <= 12:
        return "***"
    return f"{token[:6]}...{token[-4:]}"


class FactoryStore:
    """Persists user-created Telegram bots and their configuration."""

    def __init__(self, db_path: str = "bot_factory.db") -> None:
        self.db_path = db_path
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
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
            conn.execute(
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
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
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

    def delete_bot(self, record_id: int, owner_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            )
            if cur.rowcount == 0:
                raise ValueError("Bot not found.")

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
            created_at=row["created_at"],
        )
