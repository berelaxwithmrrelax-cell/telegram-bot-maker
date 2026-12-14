"""SQLite storage layer for the Telegram Bot Maker factory and its child bots."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

VALID_TEMPLATES = (
    "welcome",
    "support",
    "faq",
    "feedback",
    "music",
    "coupon",
    "notes",
    "poll",
    "fileinfo",
    "echo",
)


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


@dataclass(frozen=True)
class ChildProduct:
    id: int
    title: str
    price: float
    stock: int


@dataclass(frozen=True)
class ChildOrder:
    id: int
    user_id: int
    username: str
    product_id: int
    product_title: str
    amount: float
    payment_ref: str | None
    status: str
    delivered_code: str | None


def mask_token(token: str) -> str:
    if len(token) <= 12:
        return "***"
    return f"{token[:6]}...{token[-4:]}"


class FactoryStore:
    """Persists user-created bots, FAQ rules, child-bot notes, and coupon stores."""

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

                CREATE TABLE IF NOT EXISTS child_notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_record_id INTEGER NOT NULL REFERENCES managed_bots(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    is_done INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS child_products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_record_id INTEGER NOT NULL REFERENCES managed_bots(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    price REAL NOT NULL CHECK(price >= 0)
                );

                CREATE TABLE IF NOT EXISTS child_coupon_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL REFERENCES child_products(id) ON DELETE CASCADE,
                    code TEXT NOT NULL,
                    is_sold INTEGER NOT NULL DEFAULT 0,
                    order_id INTEGER
                );

                CREATE TABLE IF NOT EXISTS child_orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bot_record_id INTEGER NOT NULL REFERENCES managed_bots(id) ON DELETE CASCADE,
                    user_id INTEGER NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    product_id INTEGER NOT NULL REFERENCES child_products(id) ON DELETE CASCADE,
                    amount REAL NOT NULL,
                    payment_ref TEXT,
                    status TEXT NOT NULL DEFAULT 'pending_payment',
                    delivered_code TEXT
                );
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(managed_bots)").fetchall()}
            if "message_count" not in cols:
                conn.execute("ALTER TABLE managed_bots ADD COLUMN message_count INTEGER NOT NULL DEFAULT 0")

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

    def token_exists(self, token: str) -> bool:
        with self._connect() as conn:
            row = conn.execute("SELECT 1 FROM managed_bots WHERE token = ?", (token.strip(),)).fetchone()
        return row is not None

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

    # --- FAQ Rules ---
    def add_faq_rule(self, record_id: int, owner_id: int, keyword: str, reply_text: str) -> FaqRule:
        kw = keyword.strip().lower()
        ans = reply_text.strip()
        if not kw or not ans:
            raise ValueError("Both keyword and reply text are required.")
        with self._connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM managed_bots WHERE id = ? AND owner_id = ?",
                (record_id, owner_id),
            ).fetchone():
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
        return [FaqRule(id=r["id"], bot_record_id=r["bot_record_id"], keyword=r["keyword"], reply_text=r["reply_text"]) for r in rows]

    def find_faq_match(self, record_id: int, message_text: str) -> str | None:
        lowered = message_text.lower()
        for rule in self.list_faq_rules(record_id):
            if rule.keyword in lowered:
                return rule.reply_text
        return None

    # --- Analytics & Users ---
    def record_interaction(self, record_id: int, user_id: int) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE managed_bots SET message_count = message_count + 1 WHERE id = ?", (record_id,))
            conn.execute("INSERT OR IGNORE INTO bot_users (bot_record_id, user_id) VALUES (?, ?)", (record_id, user_id))

    def get_user_count(self, record_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM bot_users WHERE bot_record_id = ?", (record_id,)).fetchone()
        return int(row["cnt"]) if row else 0

    def list_bot_user_ids(self, record_id: int) -> list[int]:
        with self._connect() as conn:
            rows = conn.execute("SELECT user_id FROM bot_users WHERE bot_record_id = ?", (record_id,)).fetchall()
        return [int(r["user_id"]) for r in rows]

    # --- Child Notes Template ---
    def add_note(self, record_id: int, user_id: int, content: str) -> int:
        cleaned = content.strip()
        if not cleaned:
            raise ValueError("Note cannot be empty.")
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO child_notes (bot_record_id, user_id, content) VALUES (?, ?, ?)",
                (record_id, user_id, cleaned),
            )
            return int(cur.lastrowid)

    def list_notes(self, record_id: int, user_id: int) -> list[tuple[int, str, bool]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, content, is_done FROM child_notes WHERE bot_record_id = ? AND user_id = ? ORDER BY id ASC",
                (record_id, user_id),
            ).fetchall()
        return [(int(r["id"]), r["content"], bool(r["is_done"])) for r in rows]

    def mark_note_done(self, record_id: int, user_id: int, note_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE child_notes SET is_done = 1 WHERE id = ? AND bot_record_id = ? AND user_id = ?",
                (note_id, record_id, user_id),
            )
            return cur.rowcount > 0

    def clear_notes(self, record_id: int, user_id: int) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM child_notes WHERE bot_record_id = ? AND user_id = ?",
                (record_id, user_id),
            )
            return cur.rowcount

    # --- Child Coupon Store Template ---
    def add_child_product(self, record_id: int, title: str, price: float) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO child_products (bot_record_id, title, price) VALUES (?, ?, ?)",
                (record_id, title.strip(), price),
            )
            return int(cur.lastrowid)

    def add_child_codes(self, record_id: int, product_id: int, codes: list[str]) -> int:
        cleaned = [c.strip() for c in codes if c.strip()]
        if not cleaned:
            return 0
        with self._connect() as conn:
            if not conn.execute(
                "SELECT 1 FROM child_products WHERE id = ? AND bot_record_id = ?",
                (product_id, record_id),
            ).fetchone():
                raise ValueError(f"Product #{product_id} not found.")
            conn.executemany(
                "INSERT INTO child_coupon_codes (product_id, code) VALUES (?, ?)",
                [(product_id, c) for c in cleaned],
            )
            return len(cleaned)

    def list_child_products(self, record_id: int) -> list[ChildProduct]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT p.id, p.title, p.price, COUNT(c.id) AS stock
                FROM child_products p
                LEFT JOIN child_coupon_codes c ON c.product_id = p.id AND c.is_sold = 0
                WHERE p.bot_record_id = ?
                GROUP BY p.id
                ORDER BY p.id ASC
                """,
                (record_id,),
            ).fetchall()
        return [ChildProduct(id=r["id"], title=r["title"], price=r["price"], stock=r["stock"]) for r in rows]

    def create_child_order(self, record_id: int, user_id: int, username: str, product_id: int) -> ChildOrder:
        products = {p.id: p for p in self.list_child_products(record_id)}
        product = products.get(product_id)
        if not product:
            raise ValueError("Coupon product not found.")
        if product.stock <= 0:
            raise ValueError("This coupon is out of stock.")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO child_orders (bot_record_id, user_id, username, product_id, amount, status)
                VALUES (?, ?, ?, ?, ?, 'pending_payment')
                """,
                (record_id, user_id, username or str(user_id), product_id, product.price),
            )
            order_id = int(cur.lastrowid)
        order = self.get_child_order(record_id, order_id)
        assert order is not None
        return order

    def submit_child_payment(self, record_id: int, order_id: int, user_id: int, ref: str) -> ChildOrder:
        cleaned = ref.strip()
        if not cleaned:
            raise ValueError("Payment reference cannot be empty.")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, user_id, status FROM child_orders WHERE id = ? AND bot_record_id = ?",
                (order_id, record_id),
            ).fetchone()
            if not row or row["user_id"] != user_id:
                raise ValueError("Order not found.")
            if row["status"] not in ("pending_payment", "pending_approval"):
                raise ValueError(f"Order #{order_id} is already {row['status']}.")
            conn.execute(
                "UPDATE child_orders SET payment_ref = ?, status = 'pending_approval' WHERE id = ?",
                (cleaned, order_id),
            )
        order = self.get_child_order(record_id, order_id)
        assert order is not None
        return order

    def approve_child_order(self, record_id: int, order_id: int) -> ChildOrder:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            order_row = conn.execute(
                "SELECT id, product_id, status FROM child_orders WHERE id = ? AND bot_record_id = ?",
                (order_id, record_id),
            ).fetchone()
            if not order_row:
                raise ValueError(f"Order #{order_id} not found.")
            if order_row["status"] == "delivered":
                raise ValueError(f"Order #{order_id} is already delivered.")
            code_row = conn.execute(
                "SELECT id, code FROM child_coupon_codes WHERE product_id = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (order_row["product_id"],),
            ).fetchone()
            if not code_row:
                raise ValueError("No coupon codes left in stock.")
            conn.execute("UPDATE child_coupon_codes SET is_sold = 1, order_id = ? WHERE id = ?", (order_id, code_row["id"]))
            conn.execute("UPDATE child_orders SET status = 'delivered', delivered_code = ? WHERE id = ?", (code_row["code"], order_id))
        order = self.get_child_order(record_id, order_id)
        assert order is not None
        return order

    def reject_child_order(self, record_id: int, order_id: int) -> ChildOrder:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, status FROM child_orders WHERE id = ? AND bot_record_id = ?",
                (order_id, record_id),
            ).fetchone()
            if not row:
                raise ValueError(f"Order #{order_id} not found.")
            if row["status"] == "delivered":
                raise ValueError(f"Order #{order_id} is already delivered.")
            conn.execute("UPDATE child_orders SET status = 'rejected' WHERE id = ?", (order_id,))
        order = self.get_child_order(record_id, order_id)
        assert order is not None
        return order

    def list_child_pending_orders(self, record_id: int) -> list[ChildOrder]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT o.id, o.user_id, o.username, o.product_id, p.title AS product_title,
                       o.amount, o.payment_ref, o.status, o.delivered_code
                FROM child_orders o
                JOIN child_products p ON p.id = o.product_id
                WHERE o.bot_record_id = ? AND o.status = 'pending_approval'
                ORDER BY o.id DESC LIMIT 20
                """,
                (record_id,),
            ).fetchall()
        return [
            ChildOrder(
                id=r["id"],
                user_id=r["user_id"],
                username=r["username"],
                product_id=r["product_id"],
                product_title=r["product_title"],
                amount=r["amount"],
                payment_ref=r["payment_ref"],
                status=r["status"],
                delivered_code=r["delivered_code"],
            )
            for r in rows
        ]

    def get_child_order(self, record_id: int, order_id: int) -> ChildOrder | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT o.id, o.user_id, o.username, o.product_id, p.title AS product_title,
                       o.amount, o.payment_ref, o.status, o.delivered_code
                FROM child_orders o
                JOIN child_products p ON p.id = o.product_id
                WHERE o.id = ? AND o.bot_record_id = ?
                """,
                (order_id, record_id),
            ).fetchone()
        if not row:
            return None
        return ChildOrder(
            id=row["id"],
            user_id=row["user_id"],
            username=row["username"],
            product_id=row["product_id"],
            product_title=row["product_title"],
            amount=row["amount"],
            payment_ref=row["payment_ref"],
            status=row["status"],
            delivered_code=row["delivered_code"],
        )

    def list_child_user_orders(self, record_id: int, user_id: int) -> list[ChildOrder]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT o.id, o.user_id, o.username, o.product_id, p.title AS product_title,
                       o.amount, o.payment_ref, o.status, o.delivered_code
                FROM child_orders o
                JOIN child_products p ON p.id = o.product_id
                WHERE o.bot_record_id = ? AND o.user_id = ?
                ORDER BY o.id DESC LIMIT 15
                """,
                (record_id, user_id),
            ).fetchall()
        return [
            ChildOrder(
                id=r["id"],
                user_id=r["user_id"],
                username=r["username"],
                product_id=r["product_id"],
                product_title=r["product_title"],
                amount=r["amount"],
                payment_ref=r["payment_ref"],
                status=r["status"],
                delivered_code=r["delivered_code"],
            )
            for r in rows
        ]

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
