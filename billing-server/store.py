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
VALID_ENTITLEMENT_STATUSES: frozenset[str] = frozenset(
    {"active", "partially_refunded", "refunded", "disputed"}
)
VALID_PENDING_SESSION_STATUSES: frozenset[str] = frozenset({"pending", "succeeded", "failed"})
VALID_REVERSAL_KINDS: frozenset[str] = frozenset({"refund", "dispute_created", "dispute_closed"})
VALID_REVERSAL_QUEUE_STATUSES: frozenset[str] = frozenset({"pending_reconciliation", "reconciled"})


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
    amount_total_cents: int = 0
    refunded_amount_cents: int = 0

    def to_public_dict(self, *, include_token: bool = False) -> dict[str, Any]:
        total_cents = self.amount_total_cents if self.amount_total_cents else self.amount_cents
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
            "amount_total_cents": total_cents,
            "refunded_amount_cents": self.refunded_amount_cents,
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


@dataclass(frozen=True)
class PendingReversalRecord:
    """Durable out-of-order / unmatched refund or dispute callback queued for reconciliation."""

    id: int
    provider: str
    event_id: str
    event_type: str
    reversal_kind: str
    sale_id: str
    payment_intent_id: str
    session_id: str
    charge_id: str
    refund_amount_cents: int | None
    is_cumulative_amount: bool
    full_refund_flag: bool
    dispute_status: str
    note: str
    status: str
    reconciled_license_id: str
    created_at: str
    reconciled_at: str


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fulfillments (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    provider              TEXT NOT NULL,
    event_id              TEXT NOT NULL,
    sale_id               TEXT NOT NULL DEFAULT '',
    sku                   TEXT NOT NULL,
    product_line          TEXT NOT NULL,
    tier                  TEXT NOT NULL,
    buyer_email           TEXT NOT NULL,
    buyer_org             TEXT NOT NULL,
    amount_cents          INTEGER NOT NULL DEFAULT 0,
    amount_total_cents    INTEGER NOT NULL DEFAULT 0,
    refunded_amount_cents INTEGER NOT NULL DEFAULT 0,
    currency              TEXT NOT NULL DEFAULT 'usd',
    license_id            TEXT NOT NULL,
    license_token         TEXT NOT NULL,
    email_sent            INTEGER NOT NULL DEFAULT 0,
    delivery_status       TEXT NOT NULL DEFAULT 'pending',
    entitlement_status    TEXT NOT NULL DEFAULT 'active',
    entitlement_note      TEXT NOT NULL DEFAULT '',
    payment_intent_id     TEXT NOT NULL DEFAULT '',
    session_id            TEXT NOT NULL DEFAULT '',
    charge_id             TEXT NOT NULL DEFAULT '',
    subscription_id       TEXT NOT NULL DEFAULT '',
    email_provider        TEXT NOT NULL DEFAULT '',
    email_message_id      TEXT NOT NULL DEFAULT '',
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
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
    status                TEXT NOT NULL DEFAULT 'needs_review',
    created_at            TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pending_reversals (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    provider              TEXT NOT NULL,
    event_id              TEXT NOT NULL,
    event_type            TEXT NOT NULL,
    reversal_kind         TEXT NOT NULL,
    sale_id               TEXT NOT NULL DEFAULT '',
    payment_intent_id     TEXT NOT NULL DEFAULT '',
    session_id            TEXT NOT NULL DEFAULT '',
    charge_id             TEXT NOT NULL DEFAULT '',
    refund_amount_cents   INTEGER,
    is_cumulative_amount  INTEGER NOT NULL DEFAULT 1,
    full_refund_flag      INTEGER NOT NULL DEFAULT 0,
    dispute_status        TEXT NOT NULL DEFAULT '',
    note                  TEXT NOT NULL DEFAULT '',
    status                TEXT NOT NULL DEFAULT 'pending_reconciliation',
    reconciled_license_id TEXT NOT NULL DEFAULT '',
    created_at            TEXT NOT NULL,
    reconciled_at         TEXT NOT NULL DEFAULT '',
    UNIQUE(provider, event_id)
);

CREATE INDEX IF NOT EXISTS idx_pending_reversals_lookup
    ON pending_reversals(provider, status, sale_id, payment_intent_id, charge_id, session_id);

CREATE TABLE IF NOT EXISTS applied_reversals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    provider    TEXT NOT NULL,
    event_id    TEXT NOT NULL,
    record_id   INTEGER NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE(provider, event_id)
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
    ("subscription_id", "ALTER TABLE fulfillments ADD COLUMN subscription_id TEXT NOT NULL DEFAULT ''"),
    ("charge_id", "ALTER TABLE fulfillments ADD COLUMN charge_id TEXT NOT NULL DEFAULT ''"),
    ("amount_total_cents", "ALTER TABLE fulfillments ADD COLUMN amount_total_cents INTEGER NOT NULL DEFAULT 0"),
    ("refunded_amount_cents", "ALTER TABLE fulfillments ADD COLUMN refunded_amount_cents INTEGER NOT NULL DEFAULT 0"),
)

_POST_MIGRATION_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_fulfillments_pi
    ON fulfillments(provider, payment_intent_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_session
    ON fulfillments(provider, session_id);

CREATE INDEX IF NOT EXISTS idx_fulfillments_subscription
    ON fulfillments(provider, subscription_id);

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
        # Backfill amount_total_cents from amount_cents on legacy rows
        self._conn.execute(
            """
            UPDATE fulfillments
               SET amount_total_cents = amount_cents
             WHERE amount_total_cents = 0
               AND amount_cents > 0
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
        amount_cents = int(row["amount_cents"])
        raw_total = int(row["amount_total_cents"]) if "amount_total_cents" in keys else amount_cents
        amount_total_cents = raw_total if raw_total > 0 else amount_cents
        refunded_amount_cents = int(row["refunded_amount_cents"]) if "refunded_amount_cents" in keys else 0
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
            amount_cents=amount_cents,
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
            amount_total_cents=amount_total_cents,
            refunded_amount_cents=refunded_amount_cents,
        )

    @staticmethod
    def _row_to_pending_reversal(row: sqlite3.Row) -> PendingReversalRecord:
        raw_amt = row["refund_amount_cents"]
        return PendingReversalRecord(
            id=int(row["id"]),
            provider=str(row["provider"]),
            event_id=str(row["event_id"]),
            event_type=str(row["event_type"]),
            reversal_kind=str(row["reversal_kind"]),
            sale_id=str(row["sale_id"]),
            payment_intent_id=str(row["payment_intent_id"]),
            session_id=str(row["session_id"]),
            charge_id=str(row["charge_id"]),
            refund_amount_cents=int(raw_amt) if raw_amt is not None else None,
            is_cumulative_amount=bool(row["is_cumulative_amount"]),
            full_refund_flag=bool(row["full_refund_flag"]),
            dispute_status=str(row["dispute_status"]),
            note=str(row["note"]),
            status=str(row["status"]),
            reconciled_license_id=str(row["reconciled_license_id"]),
            created_at=str(row["created_at"]),
            reconciled_at=str(row["reconciled_at"]),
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

    def latest_mailveil_token(self, provider: str, subscription_id: str) -> str | None:
        """Retrieve the previous signed roster for this subscription's renewal."""
        if not subscription_id:
            return None
        with self._lock:
            row = self._conn.execute(
                """SELECT license_token, entitlement_status FROM fulfillments
                   WHERE provider = ? AND subscription_id = ? AND product_line = 'mailveil'
                   ORDER BY rowid DESC LIMIT 1""",
                (provider, subscription_id),
            ).fetchone()
            return row["license_token"] if row and row["entitlement_status"] == "active" else None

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
        subscription_id: str = "",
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
            amt = int(amount_cents)
            try:
                cursor = self._conn.execute(
                    """
                    INSERT INTO fulfillments (
                        provider, event_id, sale_id, sku, product_line, tier,
                        buyer_email, buyer_org, amount_cents, amount_total_cents,
                        refunded_amount_cents, currency,
                        license_id, license_token, email_sent, delivery_status,
                        entitlement_status, entitlement_note,
                        payment_intent_id, session_id, charge_id, subscription_id,
                        email_provider, email_message_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, 0, 'pending', 'active', '', ?, ?, ?, ?, '', '', ?, ?)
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
                        amt,
                        amt,
                        (currency or "usd").lower(),
                        license_id,
                        license_token,
                        payment_intent_id,
                        session_id,
                        charge_id,
                        subscription_id,
                        now,
                        now,
                    ),
                )
                new_id = int(cursor.lastrowid)
                self._reconcile_pending_reversals_for_record_locked(new_id, now=now)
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
                (new_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"Inserted fulfillment row id={new_id} not found")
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
        refunded_amount_cents: int | None = None,
        charge_id: str = "",
    ) -> FulfillmentRecord:
        """Update a fulfillment's entitlement_status ('active'|'partially_refunded'|'refunded'|'disputed')."""
        status_norm = entitlement_status.strip().lower()
        if status_norm not in VALID_ENTITLEMENT_STATUSES:
            raise ValueError(f"Invalid entitlement_status: {entitlement_status!r}")
        now = _utc_now()
        with self._lock:
            if refunded_amount_cents is not None:
                self._conn.execute(
                    """
                    UPDATE fulfillments
                       SET entitlement_status = ?,
                           entitlement_note = ?,
                           refunded_amount_cents = ?,
                           charge_id = CASE WHEN charge_id = '' AND ? != '' THEN ? ELSE charge_id END,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (
                        status_norm,
                        note[:500],
                        max(0, int(refunded_amount_cents)),
                        charge_id,
                        charge_id,
                        now,
                        record_id,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE fulfillments
                       SET entitlement_status = ?,
                           entitlement_note = ?,
                           charge_id = CASE WHEN charge_id = '' AND ? != '' THEN ? ELSE charge_id END,
                           updated_at = ?
                     WHERE id = ?
                    """,
                    (status_norm, note[:500], charge_id, charge_id, now, record_id),
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM fulfillments WHERE id = ?",
                (record_id,),
            ).fetchone()
            if row is None:
                raise RuntimeError(f"Fulfillment row id={record_id} not found")
            return self._row_to_record(row)

    @staticmethod
    def _compute_refund_transition(
        *,
        current_status: str,
        amount_total_cents: int,
        current_refunded_cents: int,
        cumulative_refunded_cents: int | None = None,
        refund_delta_cents: int | None = None,
        full_refund_flag: bool = False,
    ) -> tuple[int, str]:
        """Compute updated (refunded_amount_cents, entitlement_status) distinguishing partial vs full refunds."""
        total = max(0, int(amount_total_cents))
        cur_ref = max(0, int(current_refunded_cents))

        if refund_delta_cents is not None:
            new_ref = cur_ref + max(0, int(refund_delta_cents))
        elif cumulative_refunded_cents is not None:
            amt = max(0, int(cumulative_refunded_cents))
            # If a subsequent refund webhook supplies the incremental refund delta alongside
            # refunded=True (e.g., 100 already refunded + 4800 with refunded=True on a 4900 order),
            # accumulate cleanly; otherwise treat Stripe charge.amount_refunded as cumulative.
            if full_refund_flag and cur_ref > 0 and amt < total and (cur_ref + amt) >= total:
                new_ref = cur_ref + amt
            else:
                new_ref = max(cur_ref, amt)
        elif full_refund_flag:
            new_ref = max(cur_ref, total)
        else:
            new_ref = cur_ref

        if current_status == "disputed":
            if total > 0 and new_ref >= total:
                new_status = "refunded"
            else:
                new_status = "disputed"
        elif total > 0:
            if new_ref >= total:
                new_status = "refunded"
            elif new_ref > 0:
                new_status = "partially_refunded"
            else:
                new_status = current_status
        else:
            if full_refund_flag or new_ref > 0:
                new_status = "refunded"
            else:
                new_status = current_status

        return new_ref, new_status

    def _apply_refund_locked(
        self,
        record_id: int,
        *,
        cumulative_refunded_cents: int | None = None,
        refund_delta_cents: int | None = None,
        full_refund_flag: bool = False,
        provider: str = "",
        event_id: str = "",
        charge_id: str = "",
        note: str = "",
        now: str,
    ) -> FulfillmentRecord:
        row = self._conn.execute(
            "SELECT * FROM fulfillments WHERE id = ?",
            (record_id,),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Fulfillment row id={record_id} not found")

        if provider and event_id:
            already = self._conn.execute(
                "SELECT 1 FROM applied_reversals WHERE provider = ? AND event_id = ?",
                (provider, event_id),
            ).fetchone()
            if already is not None:
                return self._row_to_record(row)

        rec = self._row_to_record(row)
        total_cents = rec.amount_total_cents if rec.amount_total_cents > 0 else rec.amount_cents
        new_ref, new_status = self._compute_refund_transition(
            current_status=rec.entitlement_status,
            amount_total_cents=total_cents,
            current_refunded_cents=rec.refunded_amount_cents,
            cumulative_refunded_cents=cumulative_refunded_cents,
            refund_delta_cents=refund_delta_cents,
            full_refund_flag=full_refund_flag,
        )
        self._conn.execute(
            """
            UPDATE fulfillments
               SET refunded_amount_cents = ?,
                   entitlement_status = ?,
                   entitlement_note = ?,
                   charge_id = CASE WHEN charge_id = '' AND ? != '' THEN ? ELSE charge_id END,
                   updated_at = ?
             WHERE id = ?
            """,
            (new_ref, new_status, note[:500], charge_id, charge_id, now, record_id),
        )
        if provider and event_id:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO applied_reversals (provider, event_id, record_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (provider, event_id, record_id, now),
            )
        updated_row = self._conn.execute(
            "SELECT * FROM fulfillments WHERE id = ?",
            (record_id,),
        ).fetchone()
        if updated_row is None:
            raise RuntimeError(f"Fulfillment row id={record_id} not found after refund update")
        return self._row_to_record(updated_row)

    def apply_refund(
        self,
        record_id: int,
        *,
        cumulative_refunded_cents: int | None = None,
        refund_delta_cents: int | None = None,
        full_refund_flag: bool = False,
        provider: str = "",
        event_id: str = "",
        charge_id: str = "",
        note: str = "",
    ) -> FulfillmentRecord:
        """Persist cumulative refunded_amount_cents and distinguish partial vs full refund status."""
        now = _utc_now()
        with self._lock:
            rec = self._apply_refund_locked(
                record_id,
                cumulative_refunded_cents=cumulative_refunded_cents,
                refund_delta_cents=refund_delta_cents,
                full_refund_flag=full_refund_flag,
                provider=provider,
                event_id=event_id,
                charge_id=charge_id,
                note=note,
                now=now,
            )
            self._conn.commit()
            return rec

    def _apply_dispute_locked(
        self,
        record_id: int,
        *,
        reversal_kind: str,
        dispute_status: str = "",
        provider: str = "",
        event_id: str = "",
        charge_id: str = "",
        note: str = "",
        now: str,
    ) -> FulfillmentRecord:
        row = self._conn.execute(
            "SELECT * FROM fulfillments WHERE id = ?",
            (record_id,),
        ).fetchone()
        if row is None:
            raise RuntimeError(f"Fulfillment row id={record_id} not found")

        if provider and event_id:
            already = self._conn.execute(
                "SELECT 1 FROM applied_reversals WHERE provider = ? AND event_id = ?",
                (provider, event_id),
            ).fetchone()
            if already is not None:
                return self._row_to_record(row)

        rec = self._row_to_record(row)
        total_cents = rec.amount_total_cents if rec.amount_total_cents > 0 else rec.amount_cents
        if reversal_kind == "dispute_closed":
            ds_norm = (dispute_status or "").strip().lower()
            if ds_norm in ("won", "warning_closed"):
                if total_cents > 0 and rec.refunded_amount_cents >= total_cents:
                    new_status = "refunded"
                elif total_cents > 0 and rec.refunded_amount_cents > 0:
                    new_status = "partially_refunded"
                else:
                    new_status = "active"
            else:
                new_status = "disputed"
        else:
            new_status = "disputed"

        self._conn.execute(
            """
            UPDATE fulfillments
               SET entitlement_status = ?,
                   entitlement_note = ?,
                   charge_id = CASE WHEN charge_id = '' AND ? != '' THEN ? ELSE charge_id END,
                   updated_at = ?
             WHERE id = ?
            """,
            (new_status, note[:500], charge_id, charge_id, now, record_id),
        )
        if provider and event_id:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO applied_reversals (provider, event_id, record_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (provider, event_id, record_id, now),
            )
        updated_row = self._conn.execute(
            "SELECT * FROM fulfillments WHERE id = ?",
            (record_id,),
        ).fetchone()
        if updated_row is None:
            raise RuntimeError(f"Fulfillment row id={record_id} not found after dispute update")
        return self._row_to_record(updated_row)

    def apply_dispute_update(
        self,
        record_id: int,
        *,
        reversal_kind: str = "dispute_created",
        dispute_status: str = "",
        provider: str = "",
        event_id: str = "",
        charge_id: str = "",
        note: str = "",
    ) -> FulfillmentRecord:
        """Apply a dispute creation or resolution update to an existing fulfillment."""
        if reversal_kind not in ("dispute_created", "dispute_closed"):
            raise ValueError(f"Invalid dispute reversal_kind: {reversal_kind!r}")
        now = _utc_now()
        with self._lock:
            rec = self._apply_dispute_locked(
                record_id,
                reversal_kind=reversal_kind,
                dispute_status=dispute_status,
                provider=provider,
                event_id=event_id,
                charge_id=charge_id,
                note=note,
                now=now,
            )
            self._conn.commit()
            return rec

    # --- Durable Out-of-Order / Unmatched Reversals Reconciliation Queue ---

    def record_pending_reversal(
        self,
        *,
        provider: str,
        event_id: str,
        event_type: str,
        reversal_kind: str,
        sale_id: str = "",
        payment_intent_id: str = "",
        session_id: str = "",
        charge_id: str = "",
        refund_amount_cents: int | None = None,
        is_cumulative_amount: bool = True,
        full_refund_flag: bool = False,
        dispute_status: str = "",
        note: str = "",
    ) -> PendingReversalRecord:
        """Durably store an out-of-order / unmatched refund or dispute callback for reconciliation."""
        kind_norm = reversal_kind.strip().lower()
        if kind_norm not in VALID_REVERSAL_KINDS:
            raise ValueError(f"Invalid reversal_kind: {reversal_kind!r}")
        now = _utc_now()
        eff_event_id = event_id or f"{event_type}:{sale_id or payment_intent_id or charge_id or now}"
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM pending_reversals WHERE provider = ? AND event_id = ?",
                (provider, eff_event_id),
            ).fetchone()
            if existing is not None:
                return self._row_to_pending_reversal(existing)

            cursor = self._conn.execute(
                """
                INSERT INTO pending_reversals (
                    provider, event_id, event_type, reversal_kind,
                    sale_id, payment_intent_id, session_id, charge_id,
                    refund_amount_cents, is_cumulative_amount, full_refund_flag,
                    dispute_status, note, status, reconciled_license_id,
                    created_at, reconciled_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_reconciliation', '', ?, '')
                """,
                (
                    provider,
                    eff_event_id,
                    event_type,
                    kind_norm,
                    sale_id,
                    payment_intent_id,
                    session_id,
                    charge_id,
                    int(refund_amount_cents) if refund_amount_cents is not None else None,
                    1 if is_cumulative_amount else 0,
                    1 if full_refund_flag else 0,
                    dispute_status[:64],
                    note[:500],
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM pending_reversals WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Inserted pending_reversals row not found")
            return self._row_to_pending_reversal(row)

    def list_pending_reversals(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
    ) -> list[PendingReversalRecord]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM pending_reversals WHERE status = ? ORDER BY id ASC LIMIT ?",
                    (status.strip().lower(), int(limit)),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM pending_reversals ORDER BY id ASC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [self._row_to_pending_reversal(r) for r in rows]

    def _reconcile_pending_reversals_for_record_locked(
        self, record_id: int, *, now: str
    ) -> int:
        """Apply any queued out-of-order refunds/disputes that match a newly persisted fulfillment."""
        row = self._conn.execute(
            "SELECT * FROM fulfillments WHERE id = ?",
            (record_id,),
        ).fetchone()
        if row is None:
            return 0
        rec = self._row_to_record(row)

        candidate_ids = {
            v
            for v in (rec.sale_id, rec.payment_intent_id, rec.session_id, rec.charge_id)
            if v
        }
        if not candidate_ids:
            return 0

        pending_rows = self._conn.execute(
            """
            SELECT * FROM pending_reversals
             WHERE provider = ?
               AND status = 'pending_reconciliation'
             ORDER BY id ASC
            """,
            (rec.provider,),
        ).fetchall()

        reconciled_count = 0
        for prow in pending_rows:
            prev = self._row_to_pending_reversal(prow)
            rev_ids = {
                v
                for v in (prev.sale_id, prev.payment_intent_id, prev.session_id, prev.charge_id)
                if v
            }
            if not (candidate_ids & rev_ids):
                continue

            if prev.reversal_kind == "refund":
                if prev.is_cumulative_amount:
                    self._apply_refund_locked(
                        record_id,
                        cumulative_refunded_cents=prev.refund_amount_cents,
                        full_refund_flag=prev.full_refund_flag,
                        provider=prev.provider,
                        event_id=prev.event_id,
                        charge_id=prev.charge_id,
                        note=prev.note,
                        now=now,
                    )
                else:
                    self._apply_refund_locked(
                        record_id,
                        refund_delta_cents=prev.refund_amount_cents,
                        full_refund_flag=prev.full_refund_flag,
                        provider=prev.provider,
                        event_id=prev.event_id,
                        charge_id=prev.charge_id,
                        note=prev.note,
                        now=now,
                    )
            else:
                self._apply_dispute_locked(
                    record_id,
                    reversal_kind=prev.reversal_kind,
                    dispute_status=prev.dispute_status,
                    provider=prev.provider,
                    event_id=prev.event_id,
                    charge_id=prev.charge_id,
                    note=prev.note,
                    now=now,
                )

            self._conn.execute(
                """
                UPDATE pending_reversals
                   SET status = 'reconciled',
                       reconciled_license_id = ?,
                       reconciled_at = ?
                 WHERE id = ?
                """,
                (rec.license_id, now, prev.id),
            )
            reconciled_count += 1
        return reconciled_count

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
        status: str = "needs_review",
    ) -> ReviewAnomalyRecord:
        now = _utc_now()
        status_clean = (status or "needs_review").strip().lower()[:64]
        with self._lock:
            cursor = self._conn.execute(
                """
                INSERT INTO review_queue (
                    provider, event_id, sale_id, sku, buyer_email,
                    actual_amount_cents, raw_amount, expected_amount_cents,
                    currency, reason, detail, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    status_clean,
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM review_queue WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Inserted review_queue row not found")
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
