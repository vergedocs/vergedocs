"""VergeDocs Billing Fulfillment Store — SQLite Idempotency, Async Sessions & Audit Ledger.

Guarantees exactly-once license issuance and email delivery across duplicate
Stripe and Gumroad webhook deliveries, tracks separate email delivery states
(pending / simulated / sent / failed), delayed async checkout sessions,
price/entitlement review anomalies, and refund/dispute entitlement revocations.
Stores zero payment card details.

Copyright (c) 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_DELIVERY_STATUSES: frozenset[str] = frozenset({"pending", "sent", "simulated", "failed"})
VALID_ENTITLEMENT_STATUSES: frozenset[str] = frozenset({"active", "refunded", "disputed"})
VALID_PENDING_SESSION_STATUSES: frozenset[str] = frozenset({"pending", "succeeded", "failed"})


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
    delivery_status: str = "pending"
    entitlement_status: str = "active"
    entitlement_note: str = ""
    payment_intent_id: str = ""
    session_id: str = ""
    charge_id: str = ""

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
            "delivery_status": self.delivery_status,
            "entitlement_status": self.entitlement_status,
            "entitlement_note": self.entitlement_note,
            "email_provider": self.email_provider,
            "email_message_id": self.email_message_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if include_token:
            data["license_token"] = self.license_token
        return data


@dataclass(frozen=True)
class PendingSessionRecord:
    """Persisted record of an unpaid / delayed asynchronous checkout session."""

    id: int
    provider: str
    session_id: str
    payment_intent_id: str
    event_id: str
    sku: str
    buyer_email: str
    buyer_org: str
    amount_cents: int
    currency: str
    status: str
    detail: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ReviewAnomalyRecord:
    """Quarantined purchase anomaly awaiting manual operator review."""

    id: int
    provider: str
    event_id: str
    sale_id: str
    sku: str
    buyer_email: str
    actual_amount_cents: int | None
    raw_amount: str
    expected_amount_cents: int
    currency: str
    reason: str
    detail: str
    status: str
    created_at: str


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fulfillments (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    provider            TEXT NOT NULL,
    event_id            TEXT NOT NULL,
    sale_id             TEXT NOT NULL DEFAULT '',
    sku                 TEXT NOT NULL,
    product_line        TEXT NOT NULL,
    tier                TEXT NOT NULL,
    buyer_email         TEXT NOT NULL,
    buyer_org           TEXT NOT NULL,
    amount_cents        INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL DEFAULT 'usd',
    license_id          TEXT NOT NULL,
    license_token       TEXT NOT NULL,
    email_sent          INTEGER NOT NULL DEFAULT 0,
    delivery_status     TEXT NOT NULL DEFAULT 'pending',
    entitlement_status  TEXT NOT NULL DEFAULT 'active',
    entitlement_note    TEXT NOT NULL DEFAULT '',
    payment_intent_id   TEXT NOT NULL DEFAULT '',
    session_id          TEXT NOT NULL DEFAULT '',
    charge_id           TEXT NOT NULL DEFAULT '',
    email_provider      TEXT NOT NULL DEFAULT '',
    email_message_id    TEXT NOT NULL DEFAULT '',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE(provider, event_id),
    UNIQUE(provider, sale_id)
);

CREATE INDEX IF NOT EXISTS idx_fulfillments_sale
    ON fulfillments(provider, sale_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_email
    ON fulfillments(buyer_email);

CREATE TABLE IF NOT EXISTS pending_sessions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    provider            TEXT NOT NULL,
    session_id          TEXT NOT NULL,
    payment_intent_id   TEXT NOT NULL DEFAULT '',
    event_id            TEXT NOT NULL DEFAULT '',
    sku                 TEXT NOT NULL DEFAULT '',
    buyer_email         TEXT NOT NULL DEFAULT '',
    buyer_org           TEXT NOT NULL DEFAULT '',
    amount_cents        INTEGER NOT NULL DEFAULT 0,
    currency            TEXT NOT NULL DEFAULT 'usd',
    status              TEXT NOT NULL DEFAULT 'pending',
    detail              TEXT NOT NULL DEFAULT '',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE(provider, session_id)
);

CREATE INDEX IF NOT EXISTS idx_pending_sessions_pi
    ON pending_sessions(provider, payment_intent_id);

CREATE TABLE IF NOT EXISTS review_queue (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    provider              TEXT NOT NULL,
    event_id              TEXT NOT NULL DEFAULT '',
    sale_id               TEXT NOT NULL DEFAULT '',
    sku                   TEXT NOT NULL DEFAULT '',
    buyer_email           TEXT NOT NULL DEFAULT '',
    actual_amount_cents   INTEGER,
    raw_amount            TEXT NOT NULL DEFAULT '',
    expected_amount_cents INTEGER NOT NULL DEFAULT 0,
    currency              TEXT NOT NULL DEFAULT '',
    reason                TEXT NOT NULL,
    detail                TEXT NOT NULL DEFAULT '',
    status                TEXT NOT NULL DEFAULT 'pending_review',
    created_at            TEXT NOT NULL
);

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

# Static schema migration DDL for databases created before these columns existed.
_FULFILLMENT_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("delivery_status", "ALTER TABLE fulfillments ADD COLUMN delivery_status TEXT NOT NULL DEFAULT 'pending'"),
    ("entitlement_status", "ALTER TABLE fulfillments ADD COLUMN entitlement_status TEXT NOT NULL DEFAULT 'active'"),
    ("entitlement_note", "ALTER TABLE fulfillments ADD COLUMN entitlement_note TEXT NOT NULL DEFAULT ''"),
    ("payment_intent_id", "ALTER TABLE fulfillments ADD COLUMN payment_intent_id TEXT NOT NULL DEFAULT ''"),
    ("session_id", "ALTER TABLE fulfillments ADD COLUMN session_id TEXT NOT NULL DEFAULT ''"),
    ("charge_id", "ALTER TABLE fulfillments ADD COLUMN charge_id TEXT NOT NULL DEFAULT ''"),
)

_POST_MIGRATION_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_fulfillments_pi
    ON fulfillments(provider, payment_intent_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_session
    ON fulfillments(provider, session_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_charge
    ON fulfillments(provider, charge_id);
"""


class FulfillmentStore:
    """Thread-safe SQLite store enforcing webhook idempotency and audit logging."""

    def __init__(self, db_path: str | Path = "fulfillments.db") -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._db_path, timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout=30000;")
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.executescript(_SCHEMA_SQL)
            self._migrate_schema_locked()
            self._conn.executescript(_POST_MIGRATION_INDEXES_SQL)
            self._conn.commit()

    def _migrate_schema_locked(self) -> None:
        cols = {
            str(r["name"])
            for r in self._conn.execute("PRAGMA table_info(fulfillments)").fetchall()
        }
        for col_name, ddl in _FULFILLMENT_MIGRATIONS:
            if col_name not in cols:
                self._conn.execute(ddl)
        # Backfill delivery_status for legacy rows where email_sent=1 but delivery_status defaulted to pending
        self._conn.execute(
            """
            UPDATE fulfillments
               SET delivery_status = 'sent'
             WHERE email_sent = 1
               AND delivery_status = 'pending'
               AND lower(email_provider) NOT IN ('dry_run', 'mock', 'memory')
            """
        )

    @property
    def db_path(self) -> str:
        return self._db_path

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> FulfillmentRecord:
        keys = set(row.keys())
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
            delivery_status=str(row["delivery_status"]) if "delivery_status" in keys else ("sent" if row["email_sent"] else "pending"),
            entitlement_status=str(row["entitlement_status"]) if "entitlement_status" in keys else "active",
            entitlement_note=str(row["entitlement_note"]) if "entitlement_note" in keys else "",
            payment_intent_id=str(row["payment_intent_id"]) if "payment_intent_id" in keys else "",
            session_id=str(row["session_id"]) if "session_id" in keys else "",
            charge_id=str(row["charge_id"]) if "charge_id" in keys else "",
        )

    @staticmethod
    def _row_to_pending(row: sqlite3.Row) -> PendingSessionRecord:
        return PendingSessionRecord(
            id=int(row["id"]),
            provider=str(row["provider"]),
            session_id=str(row["session_id"]),
            payment_intent_id=str(row["payment_intent_id"]),
            event_id=str(row["event_id"]),
            sku=str(row["sku"]),
            buyer_email=str(row["buyer_email"]),
            buyer_org=str(row["buyer_org"]),
            amount_cents=int(row["amount_cents"]),
            currency=str(row["currency"]),
            status=str(row["status"]),
            detail=str(row["detail"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _row_to_anomaly(row: sqlite3.Row) -> ReviewAnomalyRecord:
        raw_act = row["actual_amount_cents"]
        return ReviewAnomalyRecord(
            id=int(row["id"]),
            provider=str(row["provider"]),
            event_id=str(row["event_id"]),
            sale_id=str(row["sale_id"]),
            sku=str(row["sku"]),
            buyer_email=str(row["buyer_email"]),
            actual_amount_cents=int(raw_act) if raw_act is not None else None,
            raw_amount=str(row["raw_amount"]),
            expected_amount_cents=int(row["expected_amount_cents"]),
            currency=str(row["currency"]),
            reason=str(row["reason"]),
            detail=str(row["detail"]),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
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
        self,
        provider: str,
        event_id: str,
        sale_id: str = "",
        *,
        payment_intent_id: str = "",
        session_id: str = "",
    ) -> FulfillmentRecord | None:
        """Check whether an event or underlying sale/payment_intent/session has already been fulfilled."""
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
            if payment_intent_id:
                row = self._conn.execute(
                    """
                    SELECT * FROM fulfillments
                     WHERE provider = ?
                       AND (payment_intent_id = ? OR sale_id = ?)
                     LIMIT 1
                    """,
                    (provider, payment_intent_id, payment_intent_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            if session_id:
                row = self._conn.execute(
                    """
                    SELECT * FROM fulfillments
                     WHERE provider = ?
                       AND (session_id = ? OR sale_id = ?)
                     LIMIT 1
                    """,
                    (provider, session_id, session_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            return None

    def find_for_entitlement_update(
        self,
        provider: str,
        *,
        sale_id: str = "",
        payment_intent_id: str = "",
        session_id: str = "",
        charge_id: str = "",
    ) -> FulfillmentRecord | None:
        """Locate the original fulfillment row for a refund or dispute webhook."""
        with self._lock:
            if sale_id:
                row = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND sale_id = ? LIMIT 1",
                    (provider, sale_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            if payment_intent_id:
                row = self._conn.execute(
                    """
                    SELECT * FROM fulfillments
                     WHERE provider = ?
                       AND (payment_intent_id = ? OR sale_id = ?)
                     LIMIT 1
                    """,
                    (provider, payment_intent_id, payment_intent_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            if charge_id:
                row = self._conn.execute(
                    """
                    SELECT * FROM fulfillments
                     WHERE provider = ?
                       AND (charge_id = ? OR sale_id = ?)
                     LIMIT 1
                    """,
                    (provider, charge_id, charge_id),
                ).fetchone()
                if row is not None:
                    return self._row_to_record(row)
            if session_id:
                row = self._conn.execute(
                    """
                    SELECT * FROM fulfillments
                     WHERE provider = ?
                       AND (session_id = ? OR sale_id = ?)
                     LIMIT 1
                    """,
                    (provider, session_id, session_id),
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
        payment_intent_id: str = "",
        session_id: str = "",
        charge_id: str = "",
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

            if payment_intent_id:
                existing_pi = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND (payment_intent_id = ? OR sale_id = ?) LIMIT 1",
                    (provider, payment_intent_id, payment_intent_id),
                ).fetchone()
                if existing_pi is not None:
                    return self._row_to_record(existing_pi), False

            if session_id:
                existing_sess = self._conn.execute(
                    "SELECT * FROM fulfillments WHERE provider = ? AND (session_id = ? OR sale_id = ?) LIMIT 1",
                    (provider, session_id, session_id),
                ).fetchone()
                if existing_sess is not None:
                    return self._row_to_record(existing_sess), False

            effective_sale_id = sale_id or event_id
            try:
                cursor = self._conn.execute(
                    """
                    INSERT INTO fulfillments (
                        provider, event_id, sale_id, sku, product_line, tier,
                        buyer_email, buyer_org, amount_cents, currency,
                        license_id, license_token, email_sent, delivery_status,
                        entitlement_status, entitlement_note,
                        payment_intent_id, session_id, charge_id,
                        email_provider, email_message_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'pending', 'active', '', ?, ?, ?, '', '', ?, ?)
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
                        payment_intent_id,
                        session_id,
                        charge_id,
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

    def mark_delivery_status(
        self,
        record_id: int,
        *,
        delivery_status: str,
        email_provider: str = "",
        email_message_id: str = "",
    ) -> FulfillmentRecord:
        """Update delivery_status ('pending'|'simulated'|'sent'|'failed') accurately.

        ``email_sent`` is set to 1 ONLY when ``delivery_status == 'sent'``.
        Simulated dry-run deliveries NEVER set ``email_sent = 1``.
        """
        status_norm = delivery_status.strip().lower()
        if status_norm not in VALID_DELIVERY_STATUSES:
            raise ValueError(f"Invalid delivery_status: {delivery_status!r}")
        sent_flag = 1 if status_norm == "sent" else 0
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                UPDATE fulfillments
                   SET email_sent = ?,
                       delivery_status = ?,
                       email_provider = ?,
                       email_message_id = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (sent_flag, status_norm, email_provider, email_message_id, now, record_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE id = ?",
                (record_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_record(row)

    def mark_email_sent(
        self,
        record_id: int,
        *,
        email_provider: str,
        email_message_id: str = "",
    ) -> FulfillmentRecord:
        """Mark a persisted fulfillment record as genuinely emailed (delivery_status='sent')."""
        return self.mark_delivery_status(
            record_id,
            delivery_status="sent",
            email_provider=email_provider,
            email_message_id=email_message_id,
        )

    def update_entitlement_status(
        self,
        record_id: int,
        *,
        entitlement_status: str,
        note: str = "",
    ) -> FulfillmentRecord:
        """Update a fulfillment's entitlement_status ('active'|'refunded'|'disputed')."""
        status_norm = entitlement_status.strip().lower()
        if status_norm not in VALID_ENTITLEMENT_STATUSES:
            raise ValueError(f"Invalid entitlement_status: {entitlement_status!r}")
        now = _utc_now()
        with self._lock:
            self._conn.execute(
                """
                UPDATE fulfillments
                   SET entitlement_status = ?,
                       entitlement_note = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (status_norm, note[:500], now, record_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE id = ?",
                (record_id,),
            ).fetchone()
            assert row is not None
            return self._row_to_record(row)

    # --- Pending Asynchronous Payment Sessions (ACH / SEPA / Boleto) ---

    def upsert_pending_session(
        self,
        *,
        provider: str,
        session_id: str,
        payment_intent_id: str = "",
        event_id: str = "",
        sku: str = "",
        buyer_email: str = "",
        buyer_org: str = "",
        amount_cents: int = 0,
        currency: str = "usd",
        status: str = "pending",
        detail: str = "",
    ) -> PendingSessionRecord:
        status_norm = status.strip().lower()
        if status_norm not in VALID_PENDING_SESSION_STATUSES:
            raise ValueError(f"Invalid pending session status: {status!r}")
        now = _utc_now()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM pending_sessions WHERE provider = ? AND session_id = ?",
                (provider, session_id),
            ).fetchone()
            if existing is None:
                self._conn.execute(
                    """
                    INSERT INTO pending_sessions (
                        provider, session_id, payment_intent_id, event_id, sku,
                        buyer_email, buyer_org, amount_cents, currency, status,
                        detail, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        provider,
                        session_id,
                        payment_intent_id,
                        event_id,
                        sku,
                        buyer_email,
                        buyer_org,
                        int(amount_cents),
                        (currency or "usd").lower(),
                        status_norm,
                        detail[:500],
                        now,
                        now,
                    ),
                )
            else:
                # Never downgrade a 'succeeded' session back to 'pending' on out-of-order delivery
                effective_status = (
                    "succeeded"
                    if str(existing["status"]) == "succeeded" and status_norm == "pending"
                    else status_norm
                )
                self._conn.execute(
                    """
                    UPDATE pending_sessions
                       SET payment_intent_id = CASE WHEN ? != '' THEN ? ELSE payment_intent_id END,
                           event_id = CASE WHEN ? != '' THEN ? ELSE event_id END,
                           sku = CASE WHEN ? != '' THEN ? ELSE sku END,
                           buyer_email = CASE WHEN ? != '' THEN ? ELSE buyer_email END,
                           buyer_org = CASE WHEN ? != '' THEN ? ELSE buyer_org END,
                           amount_cents = CASE WHEN ? > 0 THEN ? ELSE amount_cents END,
                           currency = CASE WHEN ? != '' THEN ? ELSE currency END,
                           status = ?,
                           detail = CASE WHEN ? != '' THEN ? ELSE detail END,
                           updated_at = ?
                     WHERE provider = ? AND session_id = ?
                    """,
                    (
                        payment_intent_id,
                        payment_intent_id,
                        event_id,
                        event_id,
                        sku,
                        sku,
                        buyer_email,
                        buyer_email,
                        buyer_org,
                        buyer_org,
                        int(amount_cents),
                        int(amount_cents),
                        (currency or "").lower(),
                        (currency or "").lower(),
                        effective_status,
                        detail[:500],
                        detail[:500],
                        now,
                        provider,
                        session_id,
                    ),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM pending_sessions WHERE provider = ? AND session_id = ?",
                (provider, session_id),
            ).fetchone()
            assert row is not None
            return self._row_to_pending(row)

    def get_pending_session(self, provider: str, session_id: str) -> PendingSessionRecord | None:
        if not session_id:
            return None
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM pending_sessions WHERE provider = ? AND session_id = ?",
                (provider, session_id),
            ).fetchone()
            return self._row_to_pending(row) if row is not None else None

    # --- Price / Entitlement Reconciliation Quarantine Queue ---

    def record_review_anomaly(
        self,
        *,
        provider: str,
        event_id: str,
        sale_id: str,
        sku: str,
        buyer_email: str,
        actual_amount_cents: int | None,
        raw_amount: str,
        expected_amount_cents: int,
        currency: str,
        reason: str,
        detail: str = "",
    ) -> ReviewAnomalyRecord:
        now = _utc_now()
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT INTO review_queue (
                    provider, event_id, sale_id, sku, buyer_email,
                    actual_amount_cents, raw_amount, expected_amount_cents,
                    currency, reason, detail, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?)
                """,
                (
                    provider,
                    event_id,
                    sale_id,
                    sku,
                    buyer_email,
                    actual_amount_cents,
                    str(raw_amount)[:200],
                    int(expected_amount_cents),
                    (currency or "").lower()[:16],
                    reason[:100],
                    detail[:500],
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM review_queue WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            assert row is not None
            return self._row_to_anomaly(row)

    def list_review_queue(self, limit: int = 50) -> list[ReviewAnomalyRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM review_queue ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [self._row_to_anomaly(r) for r in rows]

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
