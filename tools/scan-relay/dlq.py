"""VergeDocs Scan Relay — Persistent Dead-Letter Queue (DLQ).

Captures failed Microsoft Graph scan deliveries with zero-PII inspection views
and optional atomic JSON persistence so administrators can inspect failure
counts and manually/API-retry queued scans once Entra or network issues clear.

Copyright (c) 2026 VergeDocs. All rights reserved.
"""

from __future__ import annotations

import base64
import datetime as _dt
import json
import os
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

from graph_sender import GraphSenderError, GraphSendResult, RelayMessage, ScanAttachment
from smtp_relay import RelayStats


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class DeadLetterEntry:
    """Single queued failed scan relay stored for manual or API retry."""

    id: str
    created_utc: str
    last_attempt_utc: str
    attempts: int
    copier_ip: str
    status: str  # "pending" | "delivered" | "exhausted"
    error: str
    attachment_count: int
    payload_bytes: int
    recipient_count: int
    message: RelayMessage

    def to_inspection_dict(self) -> dict[str, Any]:
        """Return strictly zero-PII operational metadata for /api/dlq inspection."""
        return {
            "id": self.id,
            "created_utc": self.created_utc,
            "last_attempt_utc": self.last_attempt_utc,
            "attempts": self.attempts,
            "copier_ip": self.copier_ip,
            "status": self.status,
            "error": self.error,
            "attachment_count": self.attachment_count,
            "payload_bytes": self.payload_bytes,
            "payload_kb": round(self.payload_bytes / 1024.0, 1),
            "recipient_count": self.recipient_count,
        }

    def to_storage_dict(self) -> dict[str, Any]:
        """Serialize full entry (including encoded attachments) for local disk persistence."""
        return {
            "id": self.id,
            "created_utc": self.created_utc,
            "last_attempt_utc": self.last_attempt_utc,
            "attempts": self.attempts,
            "copier_ip": self.copier_ip,
            "status": self.status,
            "error": self.error,
            "attachment_count": self.attachment_count,
            "payload_bytes": self.payload_bytes,
            "recipient_count": self.recipient_count,
            "message": {
                "mail_from": self.message.mail_from,
                "rcpt_to": list(self.message.rcpt_to),
                "subject": self.message.subject,
                "body_text": self.message.body_text,
                "body_html": self.message.body_html,
                "cc": list(self.message.cc),
                "reply_to": list(self.message.reply_to),
                "attachments": [
                    {
                        "filename": att.filename,
                        "content_type": att.content_type,
                        "data_b64": base64.b64encode(att.data).decode("ascii"),
                    }
                    for att in self.message.attachments
                ],
            },
        }

    @classmethod
    def from_storage_dict(cls, data: dict[str, Any]) -> "DeadLetterEntry":
        msg_d = data.get("message", {}) if isinstance(data.get("message"), dict) else {}
        atts: list[ScanAttachment] = []
        for raw_att in msg_d.get("attachments", []):
            if not isinstance(raw_att, dict):
                continue
            raw_bytes = base64.b64decode(str(raw_att.get("data_b64", "")).encode("ascii"))
            atts.append(
                ScanAttachment(
                    filename=str(raw_att.get("filename", "scan.bin")),
                    content_type=str(raw_att.get("content_type", "application/octet-stream")),
                    data=raw_bytes,
                )
            )
        msg = RelayMessage(
            mail_from=str(msg_d.get("mail_from", "")),
            rcpt_to=[str(x) for x in msg_d.get("rcpt_to", [])],
            subject=str(msg_d.get("subject", "Scanned Document")),
            body_text=str(msg_d.get("body_text", "")),
            body_html=str(msg_d.get("body_html", "")),
            cc=[str(x) for x in msg_d.get("cc", [])],
            reply_to=[str(x) for x in msg_d.get("reply_to", [])],
            attachments=atts,
        )
        return cls(
            id=str(data.get("id", uuid.uuid4().hex[:12])),
            created_utc=str(data.get("created_utc", _utc_now_iso())),
            last_attempt_utc=str(data.get("last_attempt_utc", _utc_now_iso())),
            attempts=int(data.get("attempts", 1)),
            copier_ip=str(data.get("copier_ip", "unknown")),
            status=str(data.get("status", "pending")),
            error=str(data.get("error", "")),
            attachment_count=int(data.get("attachment_count", len(atts))),
            payload_bytes=int(data.get("payload_bytes", sum(len(a.data) for a in atts))),
            recipient_count=int(data.get("recipient_count", len(msg.rcpt_to))),
            message=msg,
        )


class DeadLetterQueue:
    """Thread-safe persistent Dead-Letter Queue for failed scan relays."""

    def __init__(
        self,
        storage_path: Optional[str | Path] = None,
        *,
        max_entries: int = 500,
        max_attempts: int = 5,
    ) -> None:
        self._lock = threading.Lock()
        self.storage_path: Optional[Path] = Path(storage_path) if storage_path else None
        self.max_entries = max(1, int(max_entries))
        self.max_attempts = max(1, int(max_attempts))
        self._entries: list[DeadLetterEntry] = []
        if self.storage_path is not None and self.storage_path.is_file():
            self._load_locked()

    def _load_locked(self) -> None:
        assert self.storage_path is not None
        try:
            raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except Exception:
            self._entries = []
            return
        items = raw.get("entries", []) if isinstance(raw, dict) else []
        loaded: list[DeadLetterEntry] = []
        for item in items:
            if isinstance(item, dict):
                try:
                    loaded.append(DeadLetterEntry.from_storage_dict(item))
                except Exception:
                    continue
        self._entries = loaded[-self.max_entries :]

    def _save_locked(self) -> None:
        if self.storage_path is None:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "updated_utc": _utc_now_iso(),
            "entries": [entry.to_storage_dict() for entry in self._entries],
        }
        tmp_path = self.storage_path.with_name(f".{self.storage_path.name}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_path, self.storage_path)
        finally:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass

    def enqueue(
        self,
        message: RelayMessage,
        copier_ip: str,
        error: str,
        *,
        payload_bytes: Optional[int] = None,
    ) -> DeadLetterEntry:
        now_iso = _utc_now_iso()
        att_bytes = sum(len(a.data) for a in message.attachments)
        entry = DeadLetterEntry(
            id=f"dlq-{uuid.uuid4().hex[:12]}",
            created_utc=now_iso,
            last_attempt_utc=now_iso,
            attempts=1,
            copier_ip=copier_ip or "unknown",
            status="pending",
            error=(error or "Delivery failed")[:240],
            attachment_count=len(message.attachments),
            payload_bytes=int(payload_bytes if payload_bytes is not None else att_bytes),
            recipient_count=len(message.rcpt_to),
            message=message,
        )
        with self._lock:
            self._entries.insert(0, entry)
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[: self.max_entries]
            self._save_locked()
        return entry

    def list_entries(self, *, include_delivered: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            return [
                e.to_inspection_dict()
                for e in self._entries
                if include_delivered or e.status != "delivered"
            ]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            pending = sum(1 for e in self._entries if e.status == "pending")
            exhausted = sum(1 for e in self._entries if e.status == "exhausted")
            delivered = sum(1 for e in self._entries if e.status == "delivered")
            return {
                "pending_count": pending,
                "exhausted_count": exhausted,
                "delivered_count": delivered,
                "total_count": len(self._entries),
                "max_attempts": self.max_attempts,
                "persistent": self.storage_path is not None,
                "storage_file": self.storage_path.name if self.storage_path is not None else None,
            }

    def retry_entry(
        self,
        entry_id: str,
        sender: Callable[[RelayMessage], GraphSendResult],
        *,
        stats: Optional[RelayStats] = None,
    ) -> dict[str, Any]:
        with self._lock:
            target: Optional[DeadLetterEntry] = next((e for e in self._entries if e.id == entry_id), None)
            if target is None:
                return {"ok": False, "found": False, "id": entry_id, "error": f"DLQ entry '{entry_id}' not found."}
            if target.status == "delivered":
                return {
                    "ok": False,
                    "found": True,
                    "already_delivered": True,
                    "id": entry_id,
                    "error": f"DLQ entry '{entry_id}' has already been delivered.",
                    "entry": target.to_inspection_dict(),
                }
            msg = target.message
            copier_ip = target.copier_ip
            att_count = target.attachment_count
            payload_bytes = target.payload_bytes

        now_iso = _utc_now_iso()
        try:
            res = sender(msg)
            if not res.ok:
                raise GraphSenderError(res.error or f"Graph rejected (HTTP {res.status_code})", status_code=res.status_code)
        except Exception as exc:
            err_msg = str(exc)[:240]
            with self._lock:
                target.attempts += 1
                target.last_attempt_utc = now_iso
                target.error = err_msg
                if target.attempts >= self.max_attempts:
                    target.status = "exhausted"
                else:
                    target.status = "pending"
                self._save_locked()
                inspection = target.to_inspection_dict()
            if stats is not None:
                stats.record_failed(copier_ip, att_count, payload_bytes, f"DLQ retry failed: {err_msg[:80]}")
            return {"ok": False, "found": True, "id": entry_id, "error": err_msg, "entry": inspection}

        with self._lock:
            target.attempts += 1
            target.last_attempt_utc = now_iso
            target.status = "delivered"
            target.error = ""
            self._save_locked()
            inspection = target.to_inspection_dict()
        if stats is not None:
            stats.record_delivered(copier_ip, att_count, payload_bytes, upload_mode=res.upload_mode)
        return {
            "ok": True,
            "found": True,
            "id": entry_id,
            "upload_mode": res.upload_mode,
            "entry": inspection,
        }

    def retry_all(
        self,
        sender: Callable[[RelayMessage], GraphSendResult],
        *,
        stats: Optional[RelayStats] = None,
        include_exhausted: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            allowed_statuses = {"pending", "exhausted"} if include_exhausted else {"pending"}
            candidate_ids = [e.id for e in self._entries if e.status in allowed_statuses]

        results: list[dict[str, Any]] = []
        delivered_count = 0
        failed_count = 0
        for eid in candidate_ids:
            r = self.retry_entry(eid, sender, stats=stats)
            results.append(r)
            if r.get("ok"):
                delivered_count += 1
            else:
                failed_count += 1

        return {
            "ok": failed_count == 0,
            "attempted": len(candidate_ids),
            "delivered": delivered_count,
            "failed": failed_count,
            "results": results,
            "summary": self.summary(),
        }

    def purge_delivered(self) -> int:
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.status != "delivered"]
            removed = before - len(self._entries)
            if removed:
                self._save_locked()
            return removed

    def purge(
        self,
        *,
        include_all: bool = False,
        older_than_hours: Optional[float] = None,
    ) -> int:
        """Purge delivered, aged, or all DLQ items immediately."""
        cutoff: Optional[_dt.datetime] = None
        if older_than_hours is not None and older_than_hours >= 0:
            cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=float(older_than_hours))

        def _should_remove(entry: DeadLetterEntry) -> bool:
            if include_all:
                return True
            if entry.status == "delivered":
                return True
            if cutoff is not None:
                try:
                    ts = entry.created_utc.strip()
                    if ts.endswith("Z"):
                        ts = ts[:-1] + "+00:00"
                    created_dt = _dt.datetime.fromisoformat(ts)
                    if created_dt.tzinfo is None:
                        created_dt = created_dt.replace(tzinfo=_dt.timezone.utc)
                    if created_dt <= cutoff:
                        return True
                except ValueError:
                    pass
            return False

        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if not _should_remove(e)]
            removed = before - len(self._entries)
            if removed:
                self._save_locked()
            return removed
