"""VergeDocs Airgap — Deterministic In-Memory PII / HIPAA / Tax Redaction Engine.

Zero-egress, zero-retention redaction engine supporting configurable compliance
profiles (``off``, ``strict``, ``hipaa``, ``tax_1099``), deterministic indexed
placeholders (``[SSN_1]``, ``[TIN_1]``, ``[EMAIL_1]``, etc.), and structured
redaction audit counts.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

VALID_PROFILES = ("off", "strict", "hipaa", "tax_1099")

_PROFILE_ENTITY_TYPES: dict[str, frozenset[str]] = {
    "off": frozenset(),
    "strict": frozenset({"SSN", "EIN", "TIN", "EMAIL", "PHONE", "CC", "DOB", "MRN", "IP"}),
    "hipaa": frozenset({"SSN", "EMAIL", "PHONE", "CC", "DOB", "MRN", "IP"}),
    "tax_1099": frozenset({"SSN", "EIN", "TIN", "EMAIL", "PHONE", "CC"}),
}

# Pre-compiled entity detectors (ordered carefully; overlap resolution picks longest/earliest).
_SSN_RE = re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
_EIN_RE = re.compile(r"\b(?!00)\d{2}-(?!0000000)\d{7}\b")
_TIN_LABELED_RE = re.compile(
    r"(?i)\b(?:tin|itin|ptin|payer[_\s]*tin|payee[_\s]*tin|transmitter[_\s]*tin)\s*[:=#]?\s*"
    r"(\*{2,3}-?\*{2,3}-?\d{4}|\d{3}-\d{2}-\d{4}|\d{2}-\d{7}|\d{9})\b"
)
_TIN_MASKED_RE = re.compile(r"(?<!\w)(?:\*{3}-\*{2}-\d{4}|\*{2}-\*{3}\d{4})(?!\w)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]\d{3}[-.\s]\d{4}\b"
)
_CC_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_DOB_RE = re.compile(
    r"(?i)\b(?:dob|date\s+of\s+birth|birth\s*date)\s*[:=#]?\s*"
    r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b"
)
_MRN_RE = re.compile(
    r"(?i)\b(?:mrn|medical\s+record(?:\s+number|#)?|patient[_\s]*id)\s*[:=#]?\s*"
    r"[A-Z0-9][A-Z0-9-]{3,15}\b"
)
_IP_RE = re.compile(
    r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b"
)


class RedactionError(ValueError):
    """Raised when an invalid redaction profile or configuration is supplied."""


def validate_profile(profile: str | None) -> str:
    """Normalize and validate a redaction profile string."""
    if profile is None or not str(profile).strip():
        return "off"
    norm = str(profile).strip().lower()
    if norm not in VALID_PROFILES:
        raise RedactionError(
            f"Unsupported redaction profile '{profile}'. Expected one of: {', '.join(VALID_PROFILES)}."
        )
    return norm


def _luhn_valid(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    # Reject trivial repeated zero strings
    if len(set(digits)) == 1 and digits[0] == "0":
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


@dataclass
class RedactionAudit:
    """Structured audit counts for a redaction pass (contains zero PII values)."""

    profile: str
    total_redactions: int = 0
    by_type: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "total_redactions": self.total_redactions,
            "by_type": dict(sorted(self.by_type.items())),
        }


class Redactor:
    """Deterministic indexed-placeholder PII/HIPAA/Tax redactor."""

    def __init__(self, profile: str = "off") -> None:
        self.profile = validate_profile(profile)
        self._enabled_types = _PROFILE_ENTITY_TYPES[self.profile]
        self._counters: dict[str, int] = {}
        self._value_map: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}
        self._total = 0

    def _get_or_create_placeholder(self, entity_type: str, raw_value: str) -> str:
        norm_val = raw_value.strip()
        if entity_type in ("CC", "PHONE", "SSN", "EIN"):
            key_val = re.sub(r"\s+", " ", norm_val)
        elif entity_type == "EMAIL":
            key_val = norm_val.lower()
        else:
            key_val = norm_val

        key = (entity_type, key_val)
        placeholder = self._value_map.get(key)
        if placeholder is None:
            idx = self._counters.get(entity_type, 0) + 1
            self._counters[entity_type] = idx
            placeholder = f"[{entity_type}_{idx}]"
            self._value_map[key] = placeholder
        return placeholder

    def _record_redactions(self, entity_type: str, count: int) -> None:
        if count > 0:
            self._counts[entity_type] = self._counts.get(entity_type, 0) + count
            self._total += count

    def _placeholder_for(self, entity_type: str, raw_value: str) -> str:
        placeholder = self._get_or_create_placeholder(entity_type, raw_value)
        self._record_redactions(entity_type, 1)
        return placeholder

    def _collect_matches(self, text: str) -> list[tuple[int, int, str, str]]:
        candidates: list[tuple[int, int, str, str]] = []
        enabled = self._enabled_types

        if "EMAIL" in enabled:
            for m in _EMAIL_RE.finditer(text):
                candidates.append((m.start(), m.end(), "EMAIL", m.group(0)))

        if "TIN" in enabled:
            for m in _TIN_LABELED_RE.finditer(text):
                candidates.append((m.start(1), m.end(1), "TIN", m.group(1)))
            for m in _TIN_MASKED_RE.finditer(text):
                candidates.append((m.start(), m.end(), "TIN", m.group(0)))

        if "SSN" in enabled:
            for m in _SSN_RE.finditer(text):
                candidates.append((m.start(), m.end(), "SSN", m.group(0)))

        if "EIN" in enabled:
            for m in _EIN_RE.finditer(text):
                candidates.append((m.start(), m.end(), "EIN", m.group(0)))

        if "CC" in enabled:
            for m in _CC_CANDIDATE_RE.finditer(text):
                raw = m.group(0).strip()
                digits = re.sub(r"\D", "", raw)
                # Ensure trimmed span boundaries
                start = m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))
                end = m.end() - (len(m.group(0)) - len(m.group(0).rstrip()))
                if _luhn_valid(digits):
                    candidates.append((start, end, "CC", raw))

        if "PHONE" in enabled:
            for m in _PHONE_RE.finditer(text):
                candidates.append((m.start(), m.end(), "PHONE", m.group(0)))

        if "DOB" in enabled:
            for m in _DOB_RE.finditer(text):
                candidates.append((m.start(), m.end(), "DOB", m.group(0)))

        if "MRN" in enabled:
            for m in _MRN_RE.finditer(text):
                candidates.append((m.start(), m.end(), "MRN", m.group(0)))

        if "IP" in enabled:
            for m in _IP_RE.finditer(text):
                candidates.append((m.start(), m.end(), "IP", m.group(0)))

        if not candidates:
            return []

        # Sort by earliest start, longest span, then type priority
        priority = {
            "EMAIL": 0,
            "TIN": 1,
            "SSN": 2,
            "EIN": 3,
            "CC": 4,
            "DOB": 5,
            "MRN": 6,
            "PHONE": 7,
            "IP": 8,
        }
        candidates.sort(key=lambda c: (c[0], -(c[1] - c[0]), priority.get(c[2], 99)))

        selected: list[tuple[int, int, str, str]] = []
        last_end = -1
        for start, end, etype, val in candidates:
            if start < last_end:
                continue
            selected.append((start, end, etype, val))
            last_end = end
        return selected

    def redact_text(self, text: str) -> str:
        """Redact a single string in place using accumulated deterministic placeholders."""
        if self.profile == "off" or not text:
            return text
        matches = self._collect_matches(text)
        if not matches:
            return text

        out: list[str] = []
        cursor = 0
        for start, end, etype, val in matches:
            if start > cursor:
                out.append(text[cursor:start])
            out.append(self._placeholder_for(etype, val))
            cursor = end
        if cursor < len(text):
            out.append(text[cursor:])
        return "".join(out)

    def redact_value(self, value: Any, *, _skip_keys: frozenset[str] = frozenset()) -> Any:
        """Recursively redact strings inside dicts/lists while preserving structural keys."""
        if self.profile == "off":
            return value
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self.redact_value(item, _skip_keys=_skip_keys) for item in value]
        if isinstance(value, dict):
            return {
                k: (v if k in _skip_keys else self.redact_value(v, _skip_keys=_skip_keys))
                for k, v in value.items()
            }
        return value

    def audit(self) -> RedactionAudit:
        return RedactionAudit(
            profile=self.profile,
            total_redactions=self._total,
            by_type=dict(self._counts),
        )


_METADATA_SAFE_KEYS = frozenset(
    {
        "format",
        "media_type",
        "engine",
        "parser_tier",
        "ole2_version",
        "project_format",
        "pst_format",
        "wpd_version",
        "engine_signature",
        "format_version",
        "encryption_method",
        "evaluation_watermark",
        "iris_csv_ready",
        "mermaid_diagram",
        "bates_prefix",
        "container_sha256",
        "custody_hash_algorithm",
    }
)


def redact_text(text: str, profile: str = "strict") -> tuple[str, dict[str, Any]]:
    """Redact a text string and return ``(redacted_text, audit_dict)``."""
    redactor = Redactor(profile=profile)
    cleaned = redactor.redact_text(text)
    return cleaned, redactor.audit().to_dict()


_TIN_COLUMN_RE = re.compile(
    r"\b(?:tin|ssn|ein|taxpayer\s*id|payee\s*tin|payer\s*tin)\b",
    re.IGNORECASE,
)


def _normalize_col_header(col: str) -> str:
    return re.sub(r"[_-]+", " ", str(col).strip().lower())


def _is_tin_column_header(col: str) -> bool:
    norm = _normalize_col_header(col)
    if "type" in norm.split():
        return False
    return bool(_TIN_COLUMN_RE.search(norm))


def redact_extraction_payload(
    markdown: str,
    tables: list[dict[str, Any]],
    metadata: dict[str, Any],
    *,
    profile: str = "off",
) -> tuple[str, list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Redact markdown, tables, and metadata consistently in a single audit pass."""
    redactor = Redactor(profile=profile)
    if redactor.profile == "off":
        return markdown, tables, metadata, redactor.audit().to_dict()

    # Collect unhyphenated 9-digit TIN/SSN/EIN values from structured TIN table columns & metadata
    # so unmasked IRIS CSV/FIRE tables are redacted consistently across markdown, tables, and metadata,
    # strictly respecting redactor._enabled_types and word-boundary column matching.
    known_tin_replacements: list[tuple[str, str]] = []
    if redactor._enabled_types & {"TIN", "SSN", "EIN"}:
        seen_tins: set[str] = set()
        for tbl in tables:
            raw_cols = [str(c) for c in tbl.get("columns", [])]
            cols_low = [c.strip().lower() for c in raw_cols]
            cols_norm = [_normalize_col_header(c) for c in raw_cols]
            tin_col_idxs = [i for i, c in enumerate(raw_cols) if _is_tin_column_header(c)]
            type_col_idxs: dict[int, int] = {}
            for i in tin_col_idxs:
                for cand in (cols_low[i] + " type", cols_low[i] + "_type", cols_norm[i] + " type"):
                    if cand in cols_low:
                        type_col_idxs[i] = cols_low.index(cand)
                        break
                    if cand in cols_norm:
                        type_col_idxs[i] = cols_norm.index(cand)
                        break
            for row in tbl.get("rows", []):
                for i in tin_col_idxs:
                    if i < len(row) and isinstance(row[i], str):
                        val = row[i].strip()
                        if len(val) == 9 and val.isdigit() and val not in seen_tins:
                            t_label = ""
                            if i in type_col_idxs and type_col_idxs[i] < len(row):
                                t_label = str(row[type_col_idxs[i]]).upper()
                            col_tokens = set(cols_norm[i].split())
                            if "SSN" in t_label or "ssn" in col_tokens:
                                etype = "SSN"
                            elif "EIN" in t_label or "ein" in col_tokens:
                                etype = "EIN"
                            else:
                                etype = "TIN"
                            if etype in redactor._enabled_types:
                                seen_tins.add(val)
                                known_tin_replacements.append((val, etype))
        tx_meta = metadata.get("transmitter") if isinstance(metadata, dict) else None
        if isinstance(tx_meta, dict):
            tx_tin = str(tx_meta.get("transmitter_tin") or "").strip()
            tx_etype = (
                "EIN"
                if "EIN" in redactor._enabled_types
                else ("TIN" if "TIN" in redactor._enabled_types else None)
            )
            if tx_etype is not None and len(tx_tin) == 9 and tx_tin.isdigit() and tx_tin not in seen_tins:
                seen_tins.add(tx_tin)
                known_tin_replacements.append((tx_tin, tx_etype))

    def _redact_with_known_tins(text: str) -> str:
        out = redactor.redact_text(text)
        for raw_tin, etype in known_tin_replacements:
            if raw_tin in out:
                pat = rf"(?<!\d){re.escape(raw_tin)}(?!\d)"
                if re.search(pat, out):
                    ph = redactor._get_or_create_placeholder(etype, raw_tin)
                    out, n_subs = re.subn(pat, ph, out)
                    if n_subs > 0:
                        redactor._record_redactions(etype, n_subs)
        return out

    redacted_md = _redact_with_known_tins(markdown)
    redacted_tables: list[dict[str, Any]] = []
    for tbl in tables:
        redacted_tables.append(
            {
                **tbl,
                "columns": [_redact_with_known_tins(str(c)) for c in tbl.get("columns", [])],
                "rows": [
                    [_redact_with_known_tins(str(cell)) if isinstance(cell, str) else cell for cell in row]
                    for row in tbl.get("rows", [])
                ],
            }
        )

    def _redact_meta(val: Any) -> Any:
        if isinstance(val, str):
            return _redact_with_known_tins(val)
        if isinstance(val, list):
            return [_redact_meta(item) for item in val]
        if isinstance(val, dict):
            return {k: (v if k in _METADATA_SAFE_KEYS else _redact_meta(v)) for k, v in val.items()}
        return val

    redacted_meta = _redact_meta(metadata)
    return redacted_md, redacted_tables, redacted_meta, redactor.audit().to_dict()
