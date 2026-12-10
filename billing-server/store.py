"""VergeDocs Billing Fulfillment Store — SQLite Idempotency & Audit Ledger.

Guarantees exactly-once license issuance and email delivery across duplicate
Stripe and Gumroad webhook deliveries. Stores zero payment card details.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class FulfillmentRecord:
    """Persisted record of a fulfilled VergeDocs license order."""

    id: int
    provider: str
    event_id: str
    sale_id: str
    sku: str
    product_line: str
    tier: str
    buyer_email: str
    buyer_org: str
    amount_cents: int
    currency: str
    license_id: str
    license_token: str
    email_sent: bool
    email_provider: str
    email_message_id: str
    created_at: str
    updated_at: str

    def to_public_dict(self, *, include_token: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "provider": self.provider,
            "event_id": self.event_id,
            "sale_id": self.sale_id,
            "sku": self.sku,
            "product_line": self.product_line,
            "tier": self.tier,
            "buyer_email": self.buyer_email,
            "buyer_org": self.buyer_org,
            "amount_cents": self.amount_cents,
            "currency": self.currency,
            "license_id": self.license_id,
            "email_sent": self.email_sent,
            "email_provider": self.email_provider,
            "email_message_id": self.email_message_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if include_token:
            data["license_token"] = self.license_token
        return data


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fulfillments (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    provider          TEXT NOT NULL,
    event_id          TEXT NOT NULL,
    sale_id           TEXT NOT NULL DEFAULT '',
    sku               TEXT NOT NULL,
    product_line      TEXT NOT NULL,
    tier              TEXT NOT NULL,
    buyer_email       TEXT NOT NULL,
    buyer_org         TEXT NOT NULL,
    amount_cents      INTEGER NOT NULL DEFAULT 0,
    currency          TEXT NOT NULL DEFAULT 'usd',
    license_id        TEXT NOT NULL,
    license_token     TEXT NOT NULL,
    email_sent        INTEGER NOT NULL DEFAULT 0,
    email_provider    TEXT NOT NULL DEFAULT '',
    email_message_id  TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE(provider, event_id),
    UNIQUE(provider, sale_id)
);

CREATE INDEX IF NOT EXISTS idx_fulfillments_sale
    ON fulfillments(provider, sale_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_email
    ON fulfillments(buyer_email);

CREATE TABLE IF NOT EXISTS audit_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    provider    TEXT NOT NULL,
    event_id    TEXT NOT NULL DEFAULT '',
    event_type  TEXT NOT NULL,
    status      TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
"""


class FulfillmentStore:
    """Thread-safe SQLite store enforcing webhook idempotency and audit logging."""

    def __init__(self, db_path: str | Path = "fulfillments.db") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()

    @property
    def db_path(self) -> str:
        return self._db_path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> FulfillmentRecord:
        return FulfillmentRecord(
            id=int(row["id"]),
            provider=str(row["provider"]),
            event_id=str(row["event_id"]),
            sale_id=str(row["sale_id"]),
            sku=str(row["sku"]),
            product_line=str(row["product_line"]),
            tier=str(row["tier"]),
            buyer_email=str(row["buyer_email"]),
            buyer_org=str(row["buyer_org"]),
            amount_cents=int(row["amount_cents"]),
            currency=str(row["currency"]),
            license_id=str(row["license_id"]),
            license_token=str(row["license_token"]),
            email_sent=bool(row["email_sent"]),
            email_provider=str(row["email_provider"]),
            email_message_id=str(row["email_message_id"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    def get_by_event(self, provider: str, event_id: str) -> FulfillmentRecord | None:
        """Look up an existing fulfillment by ``(provider, event_id)``."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE provider = ? AND event_id = ?",
                (provider, event_id),
            ).fetchone()
            return self._row_to_record(row) if row is not None else None

    def get_by_sale(self, provider: str, sale_id: str) -> FulfillmentRecord | None:
        """Look up an existing fulfillment by ``(provider, sale_id)``."""
        if not sale_id:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE provider = ? AND sale_id = ? LIMIT 1",
                (provider, sale_id),
            ).fetchone()
            return self._row_to_record(row) if row is not None else None

    def find_existing(
        self, provider: str, event_id: str, sale_id: str = ""
    ) -> FulfillmentRecord | None:
        """Check whether an event or underlying sale has already been fulfilled."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE provider = ? AND event_id = ?",
                (provider, event_id),
            ).fetchone()
            if row is not None:
                return self._row_to_record(row)
            if sale_id:
                row = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND sale_id = ? LIMIT 1",
                    (provider, sale_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            return None

    def save_or_get_existing(
        self,
        *,
        provider: str,
        event_id: str,
        sale_id: str,
        sku: str,
        product_line: str,
        tier: str,
        buyer_email: str,
        buyer_org: str,
        amount_cents: int,
        currency: str,
        license_id: str,
        license_token: str,
    ) -> tuple[FulfillmentRecord, bool]:
        """Atomically persist a fulfillment or return the existing record.

        Returns ``(record, created)`` where ``created`` is ``False`` if the same
        ``(provider, event_id)`` or non-empty ``(provider, sale_id)`` was already
        recorded.
        """
        now = _utc_now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM fulfillments WHERE provider = ? AND event_id = ?",
                (provider, event_id),
            ).fetchone()
            if existing is not None:
                return self._row_to_record(existing), False

            if sale_id:
                existing_sale = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND sale_id = ? LIMIT 1",
                    (provider, sale_id),
                ).fetchone()
                if existing_sale is not None:
                    return self._row_to_record(existing_sale), False

            effective_sale_id = sale_id or event_id
            try:
                cursor = self._conn.execute(
                    """
                    INSERT INTO fulfillments (
                        provider, event_id, sale_id, sku, product_line, tier,
                        buyer_email, buyer_org, amount_cents, currency,
                        license_id, license_token, email_sent, email_provider,
                        email_message_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, '', '', ?, ?)
                    """,
                    (
                        provider,
                        event_id,
                        effective_sale_id,
                        sku,
                        product_line,
                        tier,
                        buyer_email,
                        buyer_org,
                        int(amount_cents),
                        (currency or "usd").lower(),
                        license_id,
                        license_token,
                        now,
                        now,
                    ),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                self._conn.rollback()
                existing_row = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND (event_id = ? OR sale_id = ?) LIMIT 1",
                    (provider, event_id, effective_sale_id),
                ).fetchone()
                if existing_row is not None:
                    return self._row_to_record(existing_row), False
                raise

            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return self._row_to_record(row), True

    def mark_email_sent(
        self,
        record_id: int,
        *,
        email_provider: str,
        email_message_id: str = "",
    ) -> FulfillmentRecord:
        """Mark a persisted fulfillment record as emailed."""
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                UPDATE fulfillments
                   SET email_sent = 1,
                       email_provider = ?,
                       email_message_id = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (email_provider, email_message_id, now, record_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE id = ?",
                (record_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_record(row)

    def log_audit(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str,
        status: str,
        detail: str = "",
    ) -> None:
        """Append a safe operational audit row (never store payment credentials)."""
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_events (provider, event_id, event_type, status, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (provider, event_id, event_type, status, detail[:500], _utc_now()),
            )
            self._conn.commit()

    def count_fulfillments(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS c FROM fulfillments").fetchone()
            return int(row["c"]) if row else 0

    def list_audit_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]
