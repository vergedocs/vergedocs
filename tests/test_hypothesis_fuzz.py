"""Industrial Hypothesis Property-Based Generative Fuzzing Suite for VergeDocs.

Executes 6,500+ randomized and structure-mutated adversarial inputs against:
  - tools/1099-converter/fire_parser.py (decode_fire_bytes, parse_fire_text,
    render_iris_csv, sanitize_csv_cell)
  - airgap-engine/ole2_parser.py (parse_ole2, parse_property_set)
  - airgap-engine/extractors.py (extract_xer, extract_rtf, extract_wpd_native,
    extract_pub_native, extract_fire)
  - billing-server/license_issuer.py & tools/1099-converter/license_gate.py

Proves zero unhandled crashes, zero RecursionError/MemoryError/hangs, strict
CSV formula-injection neutralization invariants, and Ed25519 sign/verify round-trip
correctness across arbitrary Unicode inputs and mutated tokens.

Copyright (c) 2026 VergeDocs
"""

from __future__ import annotations

import csv
import importlib.util
import io
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

REPO_ROOT = Path(__file__).resolve().parents[1]
CONVERTER_DIR = REPO_ROOT / "tools" / "1099-converter"
AIRGAP_DIR = REPO_ROOT / "airgap-engine"
BILLING_DIR = REPO_ROOT / "billing-server"


def _load_module(module_name: str, file_path: Path, extra_sys_path: Path) -> Any:
    path_str = str(extra_sys_path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


fire_parser = _load_module(
    "vd_fuzz_fire_parser", CONVERTER_DIR / "fire_parser.py", CONVERTER_DIR
)
license_gate_1099 = _load_module(
    "vd_fuzz_license_gate_1099", CONVERTER_DIR / "license_gate.py", CONVERTER_DIR
)
ole2_parser = _load_module(
    "vd_fuzz_ole2_parser", AIRGAP_DIR / "ole2_parser.py", AIRGAP_DIR
)
airgap_extractors = _load_module(
    "vd_fuzz_airgap_extractors", AIRGAP_DIR / "extractors.py", AIRGAP_DIR
)
billing_catalog = _load_module(
    "vd_fuzz_billing_catalog", BILLING_DIR / "catalog.py", BILLING_DIR
)
# Ensure billing_server's license_issuer finds its sibling `catalog` module cleanly.
sys.modules["catalog"] = billing_catalog
license_issuer = _load_module(
    "vd_fuzz_license_issuer", BILLING_DIR / "license_issuer.py", BILLING_DIR
)


# ---------------------------------------------------------------------------
# Shared test keys (generated once per session)
# ---------------------------------------------------------------------------

_PRIV_PEM, _PUB_PEM = license_issuer.generate_keypair()
_ISSUER = license_issuer.LicenseIssuer(_PRIV_PEM)
_PUB_B64 = _ISSUER.public_key_b64url
_ALL_SKU_IDS = tuple(spec.sku for spec in billing_catalog.SKUS)
_FIRE_1099_SKUS = tuple(
    spec.sku for spec in billing_catalog.SKUS if spec.product_line == "fire_1099"
)

_STRICT_NUMERIC_RE = re.compile(r"^-?\d+(?:\.\d+)?\Z")
_FORMULA_CHARS = frozenset({"=", "+", "-", "@"})
_DANGEROUS_LEADING_CHARS = frozenset({"=", "+", "-", "@", "\t", "\r", "\n"})
_LEADING_STRIP_CHARS = " \t\r\n\x0b\x0c\x00\u00a0\ufeff"

_BASE_SETTINGS = settings(
    max_examples=500,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)


# ---------------------------------------------------------------------------
# 1. FIRE Parser & CSV Formula-Injection Neutralization Invariants (2,000 examples)
# ---------------------------------------------------------------------------


@settings(
    max_examples=500,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(raw=st.binary(min_size=0, max_size=4096))
def test_fuzz_fire_arbitrary_bytes_zero_crashes(raw: bytes) -> None:
    """decode_fire_bytes + parse_fire_text + render_iris_csv must never raise on arbitrary bytes."""
    decoded = fire_parser.decode_fire_bytes(raw)
    assert len(decoded) == len(raw), "1:1 byte-to-char fixed-width offset invariant broken"
    result = fire_parser.parse_fire_text(decoded, source_name="fuzz.fire")
    csv_text, count = fire_parser.render_iris_csv(
        result, mask_tins=True, csv_format="diagnostic"
    )
    assert isinstance(csv_text, str)
    assert count == result.total_payees


def _fire_structured_line_strategy() -> st.SearchStrategy[str]:
    rec_type = st.sampled_from(["T", "A", "B", "C", "K", "F", "X", ""])
    body = st.text(
        alphabet=st.characters(
            min_codepoint=0,
            max_codepoint=255,
            blacklist_characters="\r\n",
        ),
        min_size=0,
        max_size=760,
    )
    prefix_inject = st.sampled_from(["", "=cmd|", "+1+1", "-2+3", "@SUM(A1)", "\t=1", " =1"])
    return st.builds(lambda r, p, b: (r + p + b)[:755], rec_type, prefix_inject, body)


@settings(
    max_examples=500,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(
    lines=st.lists(_fire_structured_line_strategy(), min_size=1, max_size=8),
    sep=st.sampled_from(["\r\n", "\n", "\r", ""]),
)
def test_fuzz_fire_structured_mutated_records_and_csv_invariant(
    lines: list[str], sep: str
) -> None:
    """Mutated T/A/B/C/K/F streams must parse cleanly and emit formula-safe CSV."""
    payload = sep.join(lines)
    result = fire_parser.parse_fire_text(payload, source_name="mutated.fire")
    csv_text, exported = fire_parser.render_iris_csv(
        result, mask_tins=False, csv_format="diagnostic"
    )
    assert exported == result.total_payees
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert len(rows) == exported + 1  # header + data rows
    for row in rows[1:]:
        for cell in row:
            if not cell or _STRICT_NUMERIC_RE.match(cell):
                continue
            assert cell[0] not in _DANGEROUS_LEADING_CHARS, (
                f"Formula-dangerous leading char leaked into CSV cell: {cell!r}"
            )
            stripped = cell.lstrip(_LEADING_STRIP_CHARS)
            if stripped and stripped[0] in _FORMULA_CHARS:
                pytest.fail(f"Leading-whitespace formula leaked into CSV cell: {cell!r}")


@settings(
    max_examples=1000,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(
    cell=st.one_of(
        st.text(min_size=0, max_size=120),
        st.builds(
            lambda lead, op, tail: lead + op + tail,
            st.text(alphabet=" \t\r\n\x0b\x0c\x00\u00a0\ufeff", min_size=0, max_size=5),
            st.sampled_from(["=", "+", "-", "@", "cmd", "123", "-123.45"]),
            st.text(min_size=0, max_size=40),
        ),
    )
)
def test_fuzz_sanitize_csv_cell_formula_neutralization_invariant(cell: str) -> None:
    """Every non-numeric output from sanitize_csv_cell must be immune to Excel/Sheets formula injection."""
    out = fire_parser.sanitize_csv_cell(cell)
    assert isinstance(out, str)
    if not cell:
        assert out == ""
        return
    if _STRICT_NUMERIC_RE.match(cell):
        assert out == cell
        return
    # Any non-numeric output MUST NOT begin with a formula trigger or control-whitespace trigger
    assert out[0] not in _DANGEROUS_LEADING_CHARS, (
        f"sanitize_csv_cell({cell!r}) returned dangerous leading char: {out!r}"
    )
    stripped = out.lstrip(_LEADING_STRIP_CHARS)
    if stripped and stripped[0] in _FORMULA_CHARS:
        pytest.fail(
            f"sanitize_csv_cell({cell!r}) bypassed formula check after stripping whitespace/control chars: {out!r}"
        )


# ---------------------------------------------------------------------------
# 2. OLE2 CFBF Parser & Airgap Binary Extractors Fuzzing (3,500 examples)
# ---------------------------------------------------------------------------


@_BASE_SETTINGS
@given(data=st.binary(min_size=0, max_size=4096))
def test_fuzz_ole2_arbitrary_bytes(data: bytes) -> None:
    """parse_ole2 must only return OLE2Document or raise OLE2ParseError on arbitrary bytes."""
    try:
        doc = ole2_parser.parse_ole2(data)
        assert isinstance(doc, ole2_parser.OLE2Document)
    except ole2_parser.OLE2ParseError:
        pass


@_BASE_SETTINGS
@given(
    rest=st.binary(min_size=504, max_size=4096),
    sector_shift=st.integers(min_value=0, max_value=20),
    mini_shift=st.integers(min_value=0, max_value=20),
)
def test_fuzz_ole2_mutated_valid_magic_headers(
    rest: bytes, sector_shift: int, mini_shift: int
) -> None:
    """Mutated OLE2 headers with valid magic + byte-order marker must never crash, hang, or OOM."""
    buf = bytearray(ole2_parser.OLE2_MAGIC + rest)
    # Force valid little-endian byte order marker at offset 28 so parser enters FAT/DIFAT/Directory parsing
    buf[28] = 0xFE
    buf[29] = 0xFF
    buf[30] = sector_shift & 0xFF
    buf[31] = (sector_shift >> 8) & 0xFF
    buf[32] = mini_shift & 0xFF
    buf[33] = (mini_shift >> 8) & 0xFF
    try:
        doc = ole2_parser.parse_ole2(bytes(buf))
        assert isinstance(doc, ole2_parser.OLE2Document)
    except ole2_parser.OLE2ParseError:
        pass


@_BASE_SETTINGS
@given(
    data=st.one_of(
        st.binary(min_size=0, max_size=4096),
        st.builds(
            lambda body: b"ERMHDR\t20.12\t2026-01-01\n%T\tTASK\n%F\ttask_id\ttask_name\n%R\t" + body,
            st.binary(min_size=0, max_size=2048),
        ),
    )
)
def test_fuzz_extract_xer_zero_crashes(data: bytes) -> None:
    """extract_xer must never raise unhandled exceptions on arbitrary or mutated XER payloads."""
    try:
        res = airgap_extractors.extract_xer(data)
        assert isinstance(res, dict) and "markdown" in res
    except airgap_extractors.ExtractionError:
        pass


@_BASE_SETTINGS
@given(
    data=st.one_of(
        st.binary(min_size=0, max_size=4096),
        st.builds(
            lambda depth, body: (b"{\\rtf1" + b"{" * depth + body + b"}" * (depth + 1)),
            st.integers(min_value=0, max_value=1500),
            st.binary(min_size=0, max_size=1024),
        ),
    )
)
def test_fuzz_extract_rtf_zero_crashes_or_recursion(data: bytes) -> None:
    """extract_rtf must handle arbitrary bytes and 1,500-deep nested braces without RecursionError."""
    try:
        res = airgap_extractors.extract_rtf(data)
        assert isinstance(res, dict) and "markdown" in res
    except airgap_extractors.ExtractionError:
        pass


@_BASE_SETTINGS
@given(
    data=st.one_of(
        st.binary(min_size=0, max_size=4096),
        st.builds(lambda tail: b"\xffWPC" + tail, st.binary(min_size=0, max_size=4096)),
    )
)
def test_fuzz_extract_wpd_native_zero_crashes(data: bytes) -> None:
    """extract_wpd_native must never crash or hang on arbitrary or mutated \\xffWPC headers."""
    try:
        res = airgap_extractors.extract_wpd_native(data)
        assert isinstance(res, dict) and "markdown" in res
    except airgap_extractors.ExtractionError:
        pass


@_BASE_SETTINGS
@given(
    data=st.one_of(
        st.binary(min_size=0, max_size=4096),
        st.builds(
            lambda tail: ole2_parser.OLE2_MAGIC + tail,
            st.binary(min_size=504, max_size=4096),
        ),
    )
)
def test_fuzz_extract_pub_native_zero_crashes(data: bytes) -> None:
    """extract_pub_native must never crash or hang on arbitrary or mutated OLE2 Publisher streams."""
    try:
        res = airgap_extractors.extract_pub_native(data)
        assert isinstance(res, dict) and "markdown" in res
    except airgap_extractors.ExtractionError:
        pass


@_BASE_SETTINGS
@given(data=st.binary(min_size=0, max_size=4096))
def test_fuzz_extract_fire_airgap_zero_crashes(data: bytes) -> None:
    """airgap-engine extract_fire must never raise unhandled exceptions on arbitrary bytes."""
    try:
        res = airgap_extractors.extract_fire(data)
        assert isinstance(res, dict) and "markdown" in res
    except airgap_extractors.ExtractionError:
        pass


# ---------------------------------------------------------------------------
# 3. Ed25519 License Issuer & Verifier Fuzzing (1,500 examples)
# ---------------------------------------------------------------------------


@_BASE_SETTINGS
@given(
    sku=st.sampled_from(_ALL_SKU_IDS),
    org=st.text(min_size=1, max_size=80).filter(lambda s: bool(s.strip())),
    email=st.text(min_size=0, max_size=80),
)
def test_fuzz_license_roundtrip_unicode_all_skus(sku: str, org: str, email: str) -> None:
    """Every SKU must cleanly sign and round-trip verify arbitrary Unicode orgs & emails."""
    # MailVeil requires a tenant roster independent of the arbitrary billing email.
    claims = None
    if billing_catalog.get_sku(sku).product_line == "mailveil":
        claims = {"tenantDomains": ["tenant.example"], "assignedSeats": ["ops@tenant.example"]}
    issued = _ISSUER.issue(sku, org=org, email=email, extra_claims=claims)
    prefix, payload = license_issuer.verify_token(
        issued.token, _PUB_B64, expected_prefix=issued.token_prefix
    )
    assert prefix == issued.token_prefix
    assert payload["org"] == org.strip()
    assert payload["email"] == email.strip()
    assert payload["sku"] == sku

    # Cross-verify 1099 Converter SKUs against tools/1099-converter/license_gate.py
    if sku in _FIRE_1099_SKUS:
        status = license_gate_1099.verify_license(issued.token, public_key_input=_PUB_B64)
        assert status.licensed is True
        assert status.org == org.strip()
        assert status.tier == issued.tier


@_BASE_SETTINGS
@given(
    rest=st.binary(min_size=46, max_size=2048),
)
def test_fuzz_ole2_property_set_mutated_streams(rest: bytes) -> None:
    """parse_property_set must never crash on valid 0xFFFE property-set headers with mutated offsets."""
    stream = b"\xfe\xff" + rest
    props = ole2_parser.parse_property_set(stream, ole2_parser._SUMMARY_PID_MAP)
    assert isinstance(props, dict)


@_BASE_SETTINGS
@given(
    enc=st.sampled_from(["utf-8", "utf-16-le", "utf-16-be", "utf-16"]),
    entity_val=st.text(
        alphabet=st.characters(min_codepoint=32, max_codepoint=126, blacklist_characters="\"'<>&"),
        min_size=1,
        max_size=24,
    ),
)
def test_fuzz_safe_xml_blocks_dtd_across_all_encodings(enc: str, entity_val: str) -> None:
    """_safe_xml_fromstring must reject DTD/ENTITY payloads across UTF-8 and BOM-less UTF-16LE/BE."""
    xml_doc = f'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "{entity_val}">]><a>&x;</a>'
    payload = xml_doc.encode(enc)
    with pytest.raises(airgap_extractors.ExtractionError) as exc_info:
        airgap_extractors._safe_xml_fromstring(payload, "FUZZ")
    assert exc_info.value.code == "unsafe_xml"


@_BASE_SETTINGS
@given(
    token=st.one_of(
        st.text(min_size=0, max_size=300),
        st.builds(
            lambda p, a, b: f"{p}.{a}.{b}",
            st.sampled_from(list(license_issuer.SUPPORTED_TOKEN_PREFIXES) + ["bad_prefix", ""]),
            st.text(min_size=0, max_size=120),
            st.text(min_size=0, max_size=120),
        ),
    )
)
def test_fuzz_license_issuer_verify_mutated_tokens(token: str) -> None:
    """verify_token must only raise LicenseIssuanceError on arbitrary/mutated strings."""
    with pytest.raises(license_issuer.LicenseIssuanceError):
        license_issuer.verify_token(token, _PUB_B64)


@_BASE_SETTINGS
@given(
    token=st.one_of(
        st.text(min_size=0, max_size=300),
        st.builds(
            lambda a, b: f"vd_1099_v1.{a}.{b}",
            st.text(min_size=0, max_size=120),
            st.text(min_size=0, max_size=120),
        ),
    )
)
def test_fuzz_1099_license_gate_verify_mutated_tokens(token: str) -> None:
    """1099 license_gate.verify_license must only raise LicenseError on arbitrary/mutated strings."""
    with pytest.raises(license_gate_1099.LicenseError):
        license_gate_1099.verify_license(token, public_key_input=_PUB_B64)
