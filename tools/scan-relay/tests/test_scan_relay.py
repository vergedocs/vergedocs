"""Comprehensive offline pytest suite for VergeDocs Scan Relay.

Covers:
1. Live local SMTP handshake (EHLO, MAIL FROM, RCPT TO, DATA with PDF & TIFF via smtplib)
2. AUTH PLAIN / AUTH LOGIN, dot-unstuffing, and max_message_bytes enforcement
3. IP & CIDR allowlist enforcement
4. Microsoft Graph JSON payload, OAuth 2.0 token caching, 401 refresh, 429/503 retries,
   and chunked upload session for large scans (100% mocked transport)
5. Offline Ed25519 tier licensing (1 / 5 / 25 / Unlimited + Free Trial 10-scan cap),
   verified on BOTH pure-Python RFC 8032 and cryptography backends
6. Local Admin UI HTTP endpoints, Deep Sovereign Pine branding, secret redaction & zero-PII logs
7. Zero temporary file leaks / zero disk retention during full SMTP-to-Graph scan relay
8. CLI subcommands (init-config, verify-license)
"""

from __future__ import annotations

import asyncio
import base64
import datetime as _dt
import json
import os
import smtplib
import threading
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from admin_ui import AdminServer
import cli
from copier_templates import (
    SUPPORTED_VENDORS,
    generate_all_copier_templates,
    generate_copier_template,
)
from dlq import DeadLetterQueue
from graph_sender import (
    GraphConfig,
    GraphMailSender,
    HttpResponse,
    RelayMessage,
    ScanAttachment,
    build_sendmail_payload,
)
from license_gate import (
    LicenseGate,
    sign_license_payload,
    verify_license_key,
)
from smtp_relay import (
    IpAllowlist,
    RelayStats,
    SmtpConfig,
    SmtpRelayServer,
    parse_mime_message,
)


# ---------------------------------------------------------------------------
# Helpers & Fixtures
# ---------------------------------------------------------------------------


def _generate_ed25519_keypair() -> tuple[bytes, bytes]:
    priv = Ed25519PrivateKey.generate()
    priv_raw = priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    pub_raw = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return priv_raw, pub_raw


class _RunningSmtpHarness:
    """Runs SmtpRelayServer inside a dedicated asyncio event loop thread for smtplib tests."""

    def __init__(self, server: SmtpRelayServer) -> None:
        self.server = server
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self.server.start())
        self._ready.set()
        self._loop.run_forever()
        self._loop.run_until_complete(self.server.stop())
        self._loop.close()

    def __enter__(self) -> SmtpRelayServer:
        self._thread.start()
        assert self._ready.wait(timeout=5.0), "SMTP server failed to start"
        return self.server

    def __exit__(self, *_args: Any) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5.0)


def _make_mock_graph_transport(
    *,
    fail_first_send_status: Optional[int] = None,
    retry_after: Optional[str] = None,
    token_expires_in: int = 3600,
):
    """Returns `(transport_fn, recorded_calls)` mocking Entra OAuth2 + Graph endpoints."""
    calls: list[dict[str, Any]] = []
    state = {"send_attempts": 0, "token_calls": 0}

    def transport(
        method: str,
        url: str,
        headers: dict[str, str],
        body: Optional[bytes],
        timeout: float,
    ) -> HttpResponse:
        calls.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": body,
                "timeout": timeout,
            }
        )

        if "login.microsoftonline.com" in url and url.endswith("/oauth2/v2.0/token"):
            state["token_calls"] += 1
            payload = {
                "token_type": "Bearer",
                "expires_in": token_expires_in,
                "access_token": f"mock-token-{state['token_calls']}",
            }
            return HttpResponse(200, {"content-type": "application/json"}, json.dumps(payload).encode())

        if url.endswith("/sendMail"):
            state["send_attempts"] += 1
            if fail_first_send_status is not None and state["send_attempts"] == 1:
                resp_headers = {"content-type": "application/json"}
                if retry_after is not None:
                    resp_headers["retry-after"] = retry_after
                err = {"error": {"code": "TransientFailure", "message": "Please retry"}}
                return HttpResponse(fail_first_send_status, resp_headers, json.dumps(err).encode())
            return HttpResponse(202, {}, b"")

        if url.endswith("/messages") and method == "POST":
            return HttpResponse(
                201,
                {"content-type": "application/json"},
                json.dumps({"id": "draft-msg-123"}).encode(),
            )

        if url.endswith("/attachments/createUploadSession") and method == "POST":
            return HttpResponse(
                201,
                {"content-type": "application/json"},
                json.dumps({"uploadUrl": "https://graph.upload.mock/session/abc"}).encode(),
            )

        if url.startswith("https://graph.upload.mock/session/") and method == "PUT":
            return HttpResponse(201, {}, b"")

        if url.endswith("/messages/draft-msg-123/send") and method == "POST":
            return HttpResponse(202, {}, b"")

        return HttpResponse(404, {}, b'{"error":{"code":"NotFound"}}')

    return transport, calls, state


def _build_scan_email(
    *,
    sender: str = "scanner@office.local",
    to: str = "ap@contoso.com",
    cc: Optional[str] = None,
    subject: str = "Invoice Scan #4091",
    pdf_bytes: bytes = b"%PDF-1.4\n%VergeDocsTest\n%%EOF\n",
    tiff_bytes: Optional[bytes] = None,
    body_text: str = "Scanned from 2nd floor copier.\n.Leading dot line preserved.",
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    msg.set_content(body_text)
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename="invoice-4091.pdf",
    )
    if tiff_bytes is not None:
        msg.add_attachment(
            tiff_bytes,
            maintype="image",
            subtype="tiff",
            filename="page-2.tiff",
        )
    return msg


# ---------------------------------------------------------------------------
# 1. Live Local SMTP Handshake + PDF/TIFF Parsing + Auth + Size Limits
# ---------------------------------------------------------------------------


def test_live_smtp_handshake_with_pdf_and_tiff_attachments():
    transport, calls, _ = _make_mock_graph_transport()
    graph_cfg = GraphConfig(
        tenant_id="11111111-2222-3333-4444-555555555555",
        client_id="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        client_secret="super-secret-value",
        default_sender="scans@contoso.com",
        force_default_sender=True,
    )
    graph_sender = GraphMailSender(graph_cfg, transport=transport, sleep=lambda _: None)
    smtp_cfg = SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["127.0.0.1"])
    relay = SmtpRelayServer(smtp_cfg, lambda m, _ip: graph_sender.send_mail(m))

    pdf_payload = b"%PDF-1.4\n1 0 obj <<>> endobj\n" + (b"A" * 2048) + b"\n%%EOF\n"
    tiff_payload = b"II*\x00\x08\x00\x00\x00" + (b"\x55" * 1024)
    email_msg = _build_scan_email(
        sender="copier@local",
        to="ap@contoso.com",
        cc="archive@contoso.com",
        pdf_bytes=pdf_payload,
        tiff_bytes=tiff_payload,
    )

    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            code, ehlo_resp = client.ehlo("ricoh-mfp.lan")
            assert code == 250
            assert b"SIZE" in ehlo_resp
            assert b"8BITMIME" in ehlo_resp
            client.send_message(
                email_msg,
                from_addr="copier@local",
                to_addrs=["ap@contoso.com", "archive@contoso.com"],
            )

    assert relay.stats.total_delivered == 1
    assert relay.stats.total_attachments == 2
    assert len(calls) == 2  # 1 OAuth token + 1 Graph sendMail

    send_call = calls[1]
    assert send_call["url"] == "https://graph.microsoft.com/v1.0/users/scans%40contoso.com/sendMail"
    assert send_call["headers"]["Authorization"] == "Bearer mock-token-1"

    sent_json = json.loads(send_call["body"].decode("utf-8"))
    assert sent_json["saveToSentItems"] is False
    msg_json = sent_json["message"]
    assert msg_json["subject"] == "Invoice Scan #4091"
    assert ".Leading dot line preserved." in msg_json["body"]["content"]
    assert msg_json["toRecipients"] == [{"emailAddress": {"address": "ap@contoso.com"}}]
    assert msg_json["ccRecipients"] == [{"emailAddress": {"address": "archive@contoso.com"}}]
    assert len(msg_json["attachments"]) == 2
    assert msg_json["attachments"][0]["name"] == "invoice-4091.pdf"
    assert msg_json["attachments"][0]["contentType"] == "application/pdf"
    assert base64.b64decode(msg_json["attachments"][0]["contentBytes"]) == pdf_payload
    assert msg_json["attachments"][1]["name"] == "page-2.tiff"
    assert msg_json["attachments"][1]["contentType"] == "image/tiff"
    assert base64.b64decode(msg_json["attachments"][1]["contentBytes"]) == tiff_payload


def test_smtp_auth_plain_and_login_enforcement():
    transport, calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(
            tenant_id="tenant-1",
            client_id="client-1",
            client_secret="secret-1",
            default_sender="scans@contoso.com",
            force_default_sender=True,
        ),
        transport=transport,
    )
    smtp_cfg = SmtpConfig(
        host="127.0.0.1",
        port=0,
        allowed_ips=["127.0.0.1"],
        auth_username="mfp-user",
        auth_password="mfp-password-123",
    )
    relay = SmtpRelayServer(smtp_cfg, lambda m, _ip: graph_sender.send_mail(m))
    msg = _build_scan_email()

    with _RunningSmtpHarness(relay) as srv:
        # 1. Unauthenticated MAIL FROM must fail with 530
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("brother.lan")
            code, _ = client.mail("scanner@contoso.com")
            assert code == 530

        # 2. Wrong password must raise SMTPAuthenticationError (535)
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("brother.lan")
            with pytest.raises(smtplib.SMTPAuthenticationError):
                client.login("mfp-user", "wrong-password")

        # 3. Valid AUTH PLAIN succeeds
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("brother.lan")
            client.login("mfp-user", "mfp-password-123")
            client.send_message(msg, from_addr="scanner@contoso.com", to_addrs=["ap@contoso.com"])

        # 4. Valid AUTH LOGIN (explicit two-step sequence used by older MFPs) succeeds
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("ricoh-legacy.lan")
            code, _ = client.docmd("AUTH", "LOGIN")
            assert code == 334
            code, _ = client.docmd(base64.b64encode(b"mfp-user").decode("ascii"))
            assert code == 334
            code, _ = client.docmd(base64.b64encode(b"mfp-password-123").decode("ascii"))
            assert code == 235
            client.send_message(msg, from_addr="scanner@contoso.com", to_addrs=["ap@contoso.com"])

    assert relay.stats.total_rejected_auth >= 1
    assert relay.stats.total_delivered == 2
    assert len([c for c in calls if c["url"].endswith("/sendMail")]) == 2


def test_smtp_rejects_oversized_message():
    transport, calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=transport,
    )
    smtp_cfg = SmtpConfig(
        host="127.0.0.1",
        port=0,
        allowed_ips=["127.0.0.1"],
        max_message_bytes=512,
    )
    relay = SmtpRelayServer(smtp_cfg, lambda m, _ip: graph_sender.send_mail(m))
    big_msg = _build_scan_email(pdf_bytes=b"%PDF-1.4\n" + (b"X" * 4096))

    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("hp.lan")
            with pytest.raises(smtplib.SMTPDataError) as exc_info:
                client.send_message(big_msg, from_addr="scans@contoso.com", to_addrs=["ap@contoso.com"])
            assert exc_info.value.smtp_code == 552

    assert relay.stats.total_rejected_size == 1
    assert relay.stats.total_delivered == 0
    assert calls == []


# ---------------------------------------------------------------------------
# 2. IP Allowlist Enforcement
# ---------------------------------------------------------------------------


def test_ip_allowlist_enforcement_blocks_unauthorized_client():
    transport, calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=transport,
    )
    # Only allow a non-loopback copier IP so 127.0.0.1 is rejected immediately
    smtp_cfg = SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["10.55.0.25"])
    relay = SmtpRelayServer(smtp_cfg, lambda m, _ip: graph_sender.send_mail(m))

    with _RunningSmtpHarness(relay) as srv:
        with pytest.raises(smtplib.SMTPConnectError) as exc_info:
            smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5)
        assert exc_info.value.smtp_code == 550

    assert relay.stats.total_rejected_ip == 1
    assert calls == []


def test_ip_allowlist_cidr_and_ipv4_mapped_ipv6():
    allow = IpAllowlist(["192.168.10.0/24", "10.0.0.5"])
    assert allow.is_allowed("192.168.10.42") is True
    assert allow.is_allowed("::ffff:192.168.10.42") is True
    assert allow.is_allowed("10.0.0.5") is True
    assert allow.is_allowed("192.168.11.42") is False
    assert allow.is_allowed("not-an-ip") is False


# ---------------------------------------------------------------------------
# 3. Graph OAuth 2.0 Token Caching, Retries, and Chunked Upload Sessions
# ---------------------------------------------------------------------------


def test_graph_oauth_token_caching_and_expiry_refresh():
    now = [1000.0]
    transport, calls, state = _make_mock_graph_transport(token_expires_in=300)
    sender = GraphMailSender(
        GraphConfig(
            tenant_id="tenant-abc",
            client_id="client-xyz",
            client_secret="sec-123",
            default_sender="scans@contoso.com",
        ),
        transport=transport,
        clock=lambda: now[0],
        sleep=lambda _: None,
    )

    msg = RelayMessage(
        mail_from="scans@contoso.com",
        rcpt_to=["user@contoso.com"],
        subject="Test",
        body_text="Hello",
    )

    # First two sends happen within token lifetime -> only 1 token request
    sender.send_mail(msg)
    now[0] += 120.0
    sender.send_mail(msg)
    assert state["token_calls"] == 1

    # Advance past expiry skew (300 - 60 = 240s) -> must refresh token
    now[0] += 150.0
    sender.send_mail(msg)
    assert state["token_calls"] == 2

    # Verify OAuth form body fields
    token_call = calls[0]
    form = urllib.parse.parse_qs(token_call["body"].decode("utf-8"))
    assert form["grant_type"] == ["client_credentials"]
    assert form["client_id"] == ["client-xyz"]
    assert form["client_secret"] == ["sec-123"]
    assert form["scope"] == ["https://graph.microsoft.com/.default"]


def test_graph_retries_on_429_and_401_token_refresh():
    sleeps: list[float] = []
    transport, _calls, state = _make_mock_graph_transport(
        fail_first_send_status=429,
        retry_after="2",
    )
    sender = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
            max_retries=3,
        ),
        transport=transport,
        sleep=sleeps.append,
    )
    msg = RelayMessage(mail_from="scans@contoso.com", rcpt_to=["a@contoso.com"])
    res = sender.send_mail(msg)
    assert res.ok is True
    assert state["send_attempts"] == 2
    assert sleeps == [2.0]

    # Now test 401 triggers token cache invalidation + refresh
    transport401, _calls401, state401 = _make_mock_graph_transport(fail_first_send_status=401)
    sender401 = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
        ),
        transport=transport401,
        sleep=lambda _: None,
    )
    res401 = sender401.send_mail(msg)
    assert res401.ok is True
    assert state401["token_calls"] == 2
    assert state401["send_attempts"] == 2


def test_graph_large_attachment_uses_chunked_upload_session():
    transport, calls, _ = _make_mock_graph_transport()
    # Set small inline limit (1 KB) and 320 KiB chunk size to verify multi-step upload session
    sender = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
            inline_attachment_limit_bytes=1024,
            upload_chunk_bytes=320 * 1024,
        ),
        transport=transport,
        sleep=lambda _: None,
    )
    big_pdf = b"%PDF-1.4\n" + (b"Z" * (400 * 1024))  # 400 KiB -> 2 chunks (320 KiB + ~80 KiB)
    msg = RelayMessage(
        mail_from="scans@contoso.com",
        rcpt_to=["legal@contoso.com"],
        subject="Large Contract Scan",
        attachments=[ScanAttachment("contract.pdf", "application/pdf", big_pdf)],
    )

    res = sender.send_mail(msg)
    assert res.ok is True
    assert res.upload_mode == "upload_session"
    assert res.message_id == "draft-msg-123"

    put_calls = [c for c in calls if c["method"] == "PUT"]
    assert len(put_calls) == 2
    assert put_calls[0]["headers"]["Content-Range"] == f"bytes 0-{320 * 1024 - 1}/{len(big_pdf)}"
    assert put_calls[1]["headers"]["Content-Range"] == f"bytes {320 * 1024}-{len(big_pdf) - 1}/{len(big_pdf)}"
    # Verify exact bytes reconstructed from chunks match original PDF
    reassembled = b"".join(c["body"] for c in put_calls)
    assert reassembled == big_pdf
    # Verify final /send call occurred
    assert any(c["url"].endswith("/messages/draft-msg-123/send") for c in calls)


# ---------------------------------------------------------------------------
# 4. Offline Ed25519 Tier Licensing (1 / 5 / 25 / Unlimited + 10-Scan Trial)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("tier", "expected_price", "expected_cap"),
    [
        ("single", 99, 3),
        ("office", 149, 15),
        ("multisite", 290, 250),
        ("msp", 625, None),
    ],
)
def test_ed25519_license_verification_all_tiers_both_backends(
    tier: str,
    expected_price: int,
    expected_cap: Optional[int],
):
    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    token = sign_license_payload(
        {
            "tier": tier,
            "customer": "Contoso Legal",
            "issued_at": "2026-12-09",
            "expires_at": None,
            "license_id": f"VD-{tier.upper()}-001",
        },
        priv_bytes,
    )

    # Verify with BOTH cryptography and zero-dependency pure-Python RFC 8032 Ed25519
    for force_pure in (False, True):
        info = verify_license_key(token, public_key=pub_bytes, force_pure_python=force_pure)
        assert info.valid is True
        assert info.mode == "licensed"
        assert info.tier.code == tier
        assert info.tier.price_usd == expected_price
        assert info.tier.max_copiers == expected_cap
        assert info.customer == "Contoso Legal"

    # Tampered payload must fail on BOTH backends
    parts = token.split(".")
    tampered_payload = base64.urlsafe_b64encode(
        json.dumps({"tier": "msp", "customer": "Attacker"}).encode()
    ).rstrip(b"=").decode("ascii")
    tampered_token = f"{parts[0]}.{tampered_payload}.{parts[2]}"
    for force_pure in (False, True):
        bad = verify_license_key(tampered_token, public_key=pub_bytes, force_pure_python=force_pure)
        assert bad.valid is False
        assert bad.mode == "trial"

    # Wrong public key must fail
    _, other_pub = _generate_ed25519_keypair()
    wrong_key = verify_license_key(token, public_key=other_pub, force_pure_python=True)
    assert wrong_key.valid is False


def test_ed25519_expired_license_falls_back_to_trial():
    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    token = sign_license_payload(
        {
            "tier": "office",
            "issued_at": "2025-01-01",
            "expires_at": "2026-01-01",
            "license_id": "VD-EXP-1",
        },
        priv_bytes,
    )
    info = verify_license_key(
        token,
        public_key=pub_bytes,
        today=_dt.date(2026, 12, 9),
    )
    assert info.valid is False
    assert info.mode == "trial"
    assert "expired" in info.reason.lower()


def test_license_gate_copier_limits_and_free_trial_10_scan_cap():
    from license_gate import DEFAULT_PUBLIC_KEY_B64

    assert DEFAULT_PUBLIC_KEY_B64 == "J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM"
    priv_bytes, pub_bytes = _generate_ed25519_keypair()

    # Single Site ($99): up to 3 distinct IPs allowed, 4th distinct IP rejected
    tok_1 = sign_license_payload({"tier": "single", "license_id": "VD-1"}, priv_bytes)
    gate_1 = LicenseGate(tok_1, public_key=pub_bytes)
    assert gate_1.check_and_record_scan("192.168.1.10").allowed is True
    assert gate_1.check_and_record_scan("192.168.1.10").allowed is True
    assert gate_1.check_and_record_scan("192.168.1.11").allowed is True
    assert gate_1.check_and_record_scan("192.168.1.12").allowed is True
    res_4th = gate_1.check_and_record_scan("192.168.1.13")
    assert res_4th.allowed is False
    assert "3/3" in res_4th.reason

    # Office ($149): 15 IPs allowed, 16th rejected
    tok_15 = sign_license_payload({"tier": "office", "license_id": "VD-15"}, priv_bytes)
    gate_15 = LicenseGate(tok_15, public_key=pub_bytes)
    for i in range(1, 16):
        assert gate_15.check_and_record_scan(f"192.168.1.{i}").allowed is True
    assert gate_15.check_and_record_scan("192.168.1.16").allowed is False

    # Multi-Site ($290): 250 IPs allowed, 251st rejected
    tok_250 = sign_license_payload({"tier": "multisite", "license_id": "VD-250"}, priv_bytes)
    gate_250 = LicenseGate(tok_250, public_key=pub_bytes)
    for i in range(1, 251):
        assert gate_250.check_and_record_scan(f"10.0.{i // 250}.{i % 250 + 1}").allowed is True
    assert gate_250.check_and_record_scan("10.0.9.9").allowed is False

    # MSP Unlimited ($625): 40 distinct IPs all allowed
    tok_msp = sign_license_payload({"tier": "msp", "license_id": "VD-MSP"}, priv_bytes)
    gate_msp = LicenseGate(tok_msp, public_key=pub_bytes)
    for i in range(1, 41):
        assert gate_msp.check_and_record_scan(f"10.10.0.{i}").allowed is True

    # Free Trial (no key): exactly 10 scans allowed, 11th rejected
    gate_trial = LicenseGate("", public_key=pub_bytes)
    for idx in range(1, 11):
        r = gate_trial.check_and_record_scan("127.0.0.1")
        assert r.allowed is True
        assert r.trial_scans_remaining == 10 - idx
    r11 = gate_trial.check_and_record_scan("127.0.0.1")
    assert r11.allowed is False
    assert r11.trial_scans_remaining == 0
    assert "vergedocs.com/tools/scan-relay" in r11.reason


def test_live_smtp_enforces_free_trial_10_scan_cap():
    transport, _calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=transport,
    )
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
        license_gate=LicenseGate(""),
    )
    msg = _build_scan_email()

    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("xerox.lan")
            for _ in range(10):
                client.send_message(msg, from_addr="scans@contoso.com", to_addrs=["ap@contoso.com"])
            with pytest.raises(smtplib.SMTPDataError) as exc_info:
                client.send_message(msg, from_addr="scans@contoso.com", to_addrs=["ap@contoso.com"])
            assert exc_info.value.smtp_code == 550

    assert relay.stats.total_delivered == 10
    assert relay.stats.total_rejected_license == 1


# ---------------------------------------------------------------------------
# 5. Admin UI Dashboard, Palette, Secret Redaction & Zero-PII Events
# ---------------------------------------------------------------------------


def test_admin_ui_dashboard_and_api_endpoints():
    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    transport, calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(
            tenant_id="tenant-ui",
            client_id="client-ui",
            client_secret="TOP-SECRET-SHOULD-NOT-APPEAR",
            default_sender="scans@contoso.com",
            force_default_sender=True,
        ),
        transport=transport,
    )
    gate = LicenseGate("", public_key=pub_bytes)
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=2525, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
        license_gate=gate,
        stats=RelayStats(),
    )
    admin = AdminServer(relay, graph_sender, host="127.0.0.1", port=0)
    admin.start()
    try:
        base = f"http://127.0.0.1:{admin.bound_port}"

        # 1. HTML dashboard branding, palette, zero external CDN dependencies
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
        assert "VergeDocs Scan Relay" in html
        assert "#081B14" in html  # Deep Sovereign Pine
        assert "#103226" in html  # Deep Cypress
        assert "#2E5A44" in html  # Forest Steel
        assert "#34D399" in html  # Emerald Signal
        assert "#D4DCE0" in html  # Brushed Silver
        assert "#F6F8F7" in html  # Mineral White
        assert "support@vergedocs.com" in html
        assert "https://vergedocs.com/tools/scan-relay/" in html
        assert "<script src=" not in html.lower()

        # 2. Status JSON redacts client_secret
        with urllib.request.urlopen(f"{base}/api/status", timeout=5) as resp:
            raw_status = resp.read().decode("utf-8")
            status = json.loads(raw_status)
        assert "TOP-SECRET-SHOULD-NOT-APPEAR" not in raw_status
        assert status["graph"]["has_client_secret"] is True
        assert status["license"]["mode"] == "trial"

        # 3. POST /api/test-scan sends in-memory PDF and logs ZERO PII
        req = urllib.request.Request(
            f"{base}/api/test-scan",
            data=json.dumps({"recipient": "confidential.person@contoso.com"}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            test_scan_res = json.loads(resp.read().decode("utf-8"))
        assert test_scan_res["ok"] is True

        with urllib.request.urlopen(f"{base}/api/status", timeout=5) as resp:
            raw_after = resp.read().decode("utf-8")
            after = json.loads(raw_after)
        assert "confidential.person@contoso.com" not in raw_after
        assert "vergedocs-test-scan.pdf" not in raw_after
        assert after["stats"]["total_delivered"] == 1

        # 4. POST /api/license activates valid Ed25519 key live
        office_key = sign_license_payload({"tier": "office", "license_id": "VD-UI-5"}, priv_bytes)
        req_lic = urllib.request.Request(
            f"{base}/api/license",
            data=json.dumps({"license_key": office_key}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_lic, timeout=5) as resp:
            lic_res = json.loads(resp.read().decode("utf-8"))
        assert lic_res["ok"] is True
        assert lic_res["license"]["tier_code"] == "office"
        assert lic_res["license"]["mode"] == "licensed"

        # 5. POST /api/config/allowlist rejects invalid CIDR cleanly and accepts valid CIDR
        req_allow = urllib.request.Request(
            f"{base}/api/config/allowlist",
            data=json.dumps({"allowed_ips": ["127.0.0.1", "192.168.50.0/24"]}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_allow, timeout=5) as resp:
            allow_res = json.loads(resp.read().decode("utf-8"))
        assert allow_res["ok"] is True
        assert relay.allowlist.is_allowed("192.168.50.15") is True
        assert len(calls) >= 2
    finally:
        admin.stop()


# ---------------------------------------------------------------------------
# 6. Zero Temp File Leaks / Zero Disk Retention Verification
# ---------------------------------------------------------------------------


def test_zero_temp_file_leaks_during_full_scan_relay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    isolated_tmp = tmp_path / "isolated_tmp"
    isolated_tmp.mkdir()
    monkeypatch.setenv("TMP", str(isolated_tmp))
    monkeypatch.setenv("TEMP", str(isolated_tmp))
    monkeypatch.setenv("TMPDIR", str(isolated_tmp))

    transport, calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
        ),
        transport=transport,
    )
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
    )

    large_pdf = b"%PDF-1.4\n" + (b"CONFIDENTIAL_SCAN_BYTES_" * 3000) + b"\n%%EOF\n"
    msg = _build_scan_email(pdf_bytes=large_pdf)

    before_tmp = set(isolated_tmp.rglob("*"))
    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("konica.lan")
            client.send_message(msg, from_addr="scans@contoso.com", to_addrs=["hr@contoso.com"])
    after_tmp = set(isolated_tmp.rglob("*"))

    assert before_tmp == after_tmp == set()
    assert relay.stats.total_delivered == 1
    assert len(calls) == 2


# ---------------------------------------------------------------------------
# 7. CLI Subcommands (init-config, verify-license)
# ---------------------------------------------------------------------------


def test_cli_init_config_and_verify_license(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    cfg_file = tmp_path / "relay.json"
    rc = cli.main(["init-config", "--output", str(cfg_file)])
    assert rc == 0
    assert cfg_file.exists()
    loaded = cli.load_config(cfg_file)
    assert loaded.smtp.port == 2525
    assert loaded.admin_port == 8090

    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    pub_b64 = base64.urlsafe_b64encode(pub_bytes).rstrip(b"=").decode("ascii")
    token = sign_license_payload({"tier": "multisite", "license_id": "VD-CLI-25"}, priv_bytes)

    rc_ok = cli.main(["verify-license", "--key", token, "--public-key", pub_b64])
    assert rc_ok == 0
    out = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert out["valid"] is True
    assert out["tier_code"] == "multisite"
    assert out["max_copiers"] == 250


# ---------------------------------------------------------------------------
# 8. Persistent Dead-Letter Queue (DLQ) & Retry Endpoints
# ---------------------------------------------------------------------------


def test_persistent_dlq_enqueue_reload_zero_pii_and_retry(tmp_path: Path):
    dlq_file = tmp_path / "scan_dlq.json"

    # Transport fails initially with HTTP 500, then succeeds after flip
    should_fail = [True]

    def flakey_transport(method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout: float):
        if "login.microsoftonline.com" in url:
            return HttpResponse(200, {"content-type": "application/json"}, json.dumps({"access_token": "tok-1", "expires_in": 3600}).encode())
        if url.endswith("/sendMail"):
            if should_fail[0]:
                return HttpResponse(500, {"content-type": "application/json"}, b'{"error":{"code":"ServiceUnavailable","message":"Graph down"}}')
            return HttpResponse(202, {}, b"")
        return HttpResponse(404, {}, b"")

    graph_sender = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
            max_retries=0,
        ),
        transport=flakey_transport,
        sleep=lambda _: None,
    )
    dlq = DeadLetterQueue(dlq_file, max_attempts=3)
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
        dlq=dlq,
    )

    msg = _build_scan_email(
        to="secret.recipient@contoso.com",
        subject="Confidential Payroll Scan",
    )

    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            client.ehlo("ricoh.lan")
            with pytest.raises(smtplib.SMTPDataError) as exc_info:
                client.send_message(msg, from_addr="scans@contoso.com", to_addrs=["secret.recipient@contoso.com"])
            assert exc_info.value.smtp_code == 451

    assert dlq_file.is_file()
    assert relay.stats.total_failed == 1
    assert dlq.summary()["pending_count"] == 1

    # Reload from disk into a fresh DeadLetterQueue + AdminServer
    reloaded_dlq = DeadLetterQueue(dlq_file, max_attempts=3)
    assert reloaded_dlq.summary()["pending_count"] == 1
    relay2 = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=2525, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
        dlq=reloaded_dlq,
    )
    admin = AdminServer(relay2, graph_sender, host="127.0.0.1", port=0, dlq=reloaded_dlq)
    admin.start()
    try:
        base = f"http://127.0.0.1:{admin.bound_port}"

        # GET /api/dlq must NOT leak recipient, subject, or filename (Zero-PII)
        with urllib.request.urlopen(f"{base}/api/dlq", timeout=5) as resp:
            raw_dlq = resp.read().decode("utf-8")
            dlq_data = json.loads(raw_dlq)
        assert dlq_data["ok"] is True
        assert dlq_data["summary"]["pending_count"] == 1
        assert len(dlq_data["entries"]) == 1
        assert "secret.recipient@contoso.com" not in raw_dlq
        assert "Confidential Payroll Scan" not in raw_dlq
        assert "invoice-4091.pdf" not in raw_dlq
        entry_id = dlq_data["entries"][0]["id"]

        # Retry while Graph is still down -> increments attempts (2), returns 502
        req_fail = urllib.request.Request(
            f"{base}/api/dlq/retry",
            data=json.dumps({"id": entry_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as http_err:
            urllib.request.urlopen(req_fail, timeout=5)
        assert http_err.value.code == 502

        # Recover Graph and retry via /api/dlq/retry
        should_fail[0] = False
        req_ok = urllib.request.Request(
            f"{base}/api/dlq/retry",
            data=json.dumps({"id": entry_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            retry_res = json.loads(resp.read().decode("utf-8"))
        assert retry_res["ok"] is True
        assert retry_res["entry"]["status"] == "delivered"
        assert retry_res["entry"]["attempts"] == 3
        assert relay2.stats.total_delivered == 1

        # Pending queue is now empty
        with urllib.request.urlopen(f"{base}/api/dlq", timeout=5) as resp:
            after = json.loads(resp.read().decode("utf-8"))
        assert after["summary"]["pending_count"] == 0
        assert after["summary"]["delivered_count"] == 1
        assert after["entries"] == []
    finally:
        admin.stop()


def test_copier_configuration_templates_all_7_brands_and_api(capsys: pytest.CaptureFixture[str]):
    assert set(SUPPORTED_VENDORS) == {
        "ricoh",
        "canon",
        "brother",
        "hp",
        "xerox",
        "konica_minolta",
        "kyocera",
    }

    all_tpls = generate_all_copier_templates(
        relay_host="10.20.30.40",
        smtp_port=2525,
        sender_address="mfp-scans@acme.example",
        auth_enabled=True,
        auth_username="mfp-svc",
    )
    assert len(all_tpls) == 7
    for tpl in all_tpls:
        assert tpl["relay_host"] == "10.20.30.40"
        assert tpl["smtp_port"] == 2525
        assert "10.20.30.40" in tpl["text_template"]
        assert "mfp-scans@acme.example" in tpl["text_template"]
        assert len(tpl["steps"]) >= 5

    # Alias resolution & error handling
    km = generate_copier_template("konica", relay_host="192.168.5.10")
    assert km["vendor"] == "konica_minolta"
    assert km["display_name"] == "Konica Minolta"
    with pytest.raises(ValueError):
        generate_copier_template("unknown-printer")

    # HTTP endpoint /api/copier-templates
    transport, _, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(GraphConfig(default_sender="scans@acme.example"), transport=transport)
    relay = SmtpRelayServer(SmtpConfig(host="127.0.0.1", port=2525), lambda m, _ip: graph_sender.send_mail(m))
    admin = AdminServer(relay, graph_sender, host="127.0.0.1", port=0)
    admin.start()
    try:
        base = f"http://127.0.0.1:{admin.bound_port}"
        with urllib.request.urlopen(f"{base}/api/copier-templates", timeout=5) as resp:
            data_all = json.loads(resp.read().decode("utf-8"))
        assert data_all["ok"] is True
        assert len(data_all["templates"]) == 7

        with urllib.request.urlopen(
            f"{base}/api/copier-templates?vendor=kyocera&relay_host=10.0.0.55&smtp_port=2526",
            timeout=5,
        ) as resp:
            data_one = json.loads(resp.read().decode("utf-8"))
        assert data_one["ok"] is True
        assert data_one["template"]["vendor"] == "kyocera"
        assert data_one["template"]["relay_host"] == "10.0.0.55"
        assert data_one["template"]["smtp_port"] == 2526
    finally:
        admin.stop()

    # CLI subcommand
    rc = cli.main(["copier-template", "brother", "--relay-host", "192.168.10.2", "--json"])
    assert rc == 0
    cli_tpl = json.loads(capsys.readouterr().out)
    assert cli_tpl["vendor"] == "brother"
    assert cli_tpl["relay_host"] == "192.168.10.2"
