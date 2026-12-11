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
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": admin.csrf_token}
        req = urllib.request.Request(
            f"{base}/api/test-scan",
            data=json.dumps({"recipient": "confidential.person@contoso.com"}).encode(),
            headers=csrf_hdr,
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
            headers=csrf_hdr,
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
            headers=csrf_hdr,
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
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": admin.csrf_token}
        req_fail = urllib.request.Request(
            f"{base}/api/dlq/retry",
            data=json.dumps({"id": entry_id}).encode("utf-8"),
            headers=csrf_hdr,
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
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            retry_res = json.loads(resp.read().decode("utf-8"))
        assert retry_res["ok"] is True
        assert retry_res["entry"]["status"] == "delivered"
        assert retry_res["entry"]["attempts"] == 3
        assert relay2.stats.total_delivered == 1

        # Pending queue is now empty, delivered item still present until purged
        with urllib.request.urlopen(f"{base}/api/dlq", timeout=5) as resp:
            after = json.loads(resp.read().decode("utf-8"))
        assert after["summary"]["pending_count"] == 0
        assert after["summary"]["delivered_count"] == 1
        assert after["entries"] == []

        # POST /api/dlq/purge removes delivered DLQ items immediately
        req_purge = urllib.request.Request(
            f"{base}/api/dlq/purge",
            data=json.dumps({}).encode("utf-8"),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_purge, timeout=5) as resp:
            purge_res = json.loads(resp.read().decode("utf-8"))
        assert purge_res["ok"] is True
        assert purge_res["purged"] == 1
        assert purge_res["summary"]["delivered_count"] == 0
        assert purge_res["summary"]["total_count"] == 0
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


# ---------------------------------------------------------------------------
# 9. Pass 2B Regression Tests (C5/H5 Security, H3/M3 License, CLI Placeholders, M4 Graph)
# ---------------------------------------------------------------------------


def test_admin_ui_csrf_host_origin_csp_and_xss_hardening():
    import http.client

    transport, _, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=transport,
    )
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=2525, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
    )
    admin = AdminServer(relay, graph_sender, host="127.0.0.1", port=0)
    admin.start()
    try:
        port = admin.bound_port

        def _raw_req(method: str, path: str, headers: dict[str, str], body: bytes = b"") -> tuple[int, dict[str, str], bytes]:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.putrequest(method, path, skip_host=True)
                for k, v in headers.items():
                    conn.putheader(k, v)
                if body:
                    conn.putheader("Content-Length", str(len(body)))
                conn.endheaders(body)
                resp = conn.getresponse()
                return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp.read()
            finally:
                conn.close()

        # 1. Security headers + CSRF token injection + XSS escaping on GET /
        st, hdrs, raw_html = _raw_req("GET", "/", {"Host": f"127.0.0.1:{port}"})
        assert st == 200
        assert hdrs["x-frame-options"] == "DENY"
        assert hdrs["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in hdrs["content-security-policy"]
        assert "script-src 'nonce-" in hdrs["content-security-policy"]
        html = raw_html.decode("utf-8")
        assert admin.csrf_token in html
        assert "function esc(" in html
        assert 'onclick="' not in html
        assert "data-dlq-id" in html
        assert "btn-purge-dlq" in html

        # 2. DNS rebinding Host rejected with 403
        st_host, _, _ = _raw_req("GET", "/api/status", {"Host": f"evil.example:{port}"})
        assert st_host == 403

        # 3. Missing Host rejected with 403
        st_no_host, _, _ = _raw_req("GET", "/api/status", {})
        assert st_no_host == 403

        # 4. Cross-origin and Origin: null rejected with 403
        st_evil_org, _, _ = _raw_req(
            "POST",
            "/api/test-token",
            {
                "Host": f"127.0.0.1:{port}",
                "Origin": "https://evil.example",
                "X-VergeDocs-CSRF": admin.csrf_token,
                "Content-Type": "application/json",
            },
            b"{}",
        )
        assert st_evil_org == 403

        st_null_org, _, _ = _raw_req(
            "POST",
            "/api/test-token",
            {
                "Host": f"127.0.0.1:{port}",
                "Origin": "null",
                "X-VergeDocs-CSRF": admin.csrf_token,
                "Content-Type": "application/json",
            },
            b"{}",
        )
        assert st_null_org == 403

        # 5. Missing or wrong X-VergeDocs-CSRF rejected with 403 on POST
        st_no_csrf, _, _ = _raw_req(
            "POST",
            "/api/config/allowlist",
            {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json"},
            b'{"allowed_ips":["127.0.0.1"]}',
        )
        assert st_no_csrf == 403

        st_bad_csrf, _, _ = _raw_req(
            "POST",
            "/api/config/allowlist",
            {
                "Host": f"127.0.0.1:{port}",
                "Content-Type": "application/json",
                "X-VergeDocs-CSRF": "wrong-token",
            },
            b'{"allowed_ips":["127.0.0.1"]}',
        )
        assert st_bad_csrf == 403
    finally:
        admin.stop()


def test_license_gate_trial_copier_cap_product_future_date_and_bool_guard():
    priv_bytes, pub_bytes = _generate_ed25519_keypair()

    # H3: Free Trial enforces TRIAL_MAX_COPIERS = 1
    gate_trial = LicenseGate("", public_key=pub_bytes)
    assert gate_trial.check_and_record_scan("192.168.1.10").allowed is True
    assert gate_trial.check_and_record_scan("192.168.1.10").allowed is True
    second_copier = gate_trial.check_and_record_scan("192.168.1.11")
    assert second_copier.allowed is False
    assert "1/1" in second_copier.reason
    assert "vergedocs.com/tools/scan-relay" in second_copier.reason

    # M3: Wrong product rejected
    wrong_prod = sign_license_payload({"product": "publisher-rescue", "tier": "office"}, priv_bytes)
    info_wp = verify_license_key(wrong_prod, public_key=pub_bytes)
    assert info_wp.valid is False
    assert "scan-relay" in info_wp.reason

    # M3: Future issued_at (>24h) rejected
    future_tok = sign_license_payload(
        {"tier": "office", "issued_at": "2030-01-01"},
        priv_bytes,
    )
    info_fut = verify_license_key(future_tok, public_key=pub_bytes, today=_dt.date(2026, 12, 10))
    assert info_fut.valid is False
    assert "future" in info_fut.reason.lower()

    # M3: Boolean max_copiers override rejected
    bool_tok = sign_license_payload({"tier": "office", "max_copiers": True}, priv_bytes)
    info_bool = verify_license_key(bool_tok, public_key=pub_bytes)
    assert info_bool.valid is False
    assert "max_copiers" in info_bool.reason


def test_cli_placeholder_strings_yield_to_env_vars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cfg_file = tmp_path / "relay.json"
    cfg_file.write_text(
        json.dumps(
            {
                "graph": {
                    "tenant_id": "<YOUR-ENTRA-TENANT-ID>",
                    "client_id": "<YOUR-APP-CLIENT-ID>",
                    "client_secret": "<SET-VIA-VERGEDOCS_CLIENT_SECRET-ENV-VAR>",
                    "default_sender": "<SCANS-MAILBOX>",
                },
                "license_key": "<OPTIONAL-LICENSE-KEY>",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("VERGEDOCS_TENANT_ID", "real-tenant-uuid")
    monkeypatch.setenv("VERGEDOCS_CLIENT_ID", "real-client-uuid")
    monkeypatch.setenv("VERGEDOCS_CLIENT_SECRET", "real-secret-xyz")
    monkeypatch.setenv("VERGEDOCS_DEFAULT_SENDER", "scans@realorg.com")
    monkeypatch.setenv("VERGEDOCS_LICENSE_KEY", "vd_relay_v1.env.sig")

    loaded = cli.load_config(cfg_file)
    assert loaded.graph.tenant_id == "real-tenant-uuid"
    assert loaded.graph.client_id == "real-client-uuid"
    assert loaded.graph.client_secret == "real-secret-xyz"
    assert loaded.graph.default_sender == "scans@realorg.com"
    assert loaded.license_key == "vd_relay_v1.env.sig"


def test_graph_upload_session_handles_zero_byte_attachment_cleanly():
    transport, calls, _ = _make_mock_graph_transport()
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
    msg = RelayMessage(
        mail_from="scans@contoso.com",
        rcpt_to=["legal@contoso.com"],
        subject="Large Scan + Empty Marker",
        attachments=[
            ScanAttachment("empty-marker.txt", "text/plain", b""),
            ScanAttachment("big.pdf", "application/pdf", b"%PDF-1.4\n" + (b"B" * 4096)),
        ],
    )
    res = sender.send_mail(msg)
    assert res.ok is True
    assert res.upload_mode == "upload_session"
    assert res.attachment_count == 2
    # createUploadSession called ONLY once (for big.pdf, never for 0-byte empty-marker.txt)
    sess_calls = [c for c in calls if c["url"].endswith("/attachments/createUploadSession")]
    assert len(sess_calls) == 1
    assert json.loads(sess_calls[0]["body"].decode("utf-8"))["AttachmentItem"]["name"] == "big.pdf"
    # Zero-byte attachment was included inline in the draft /messages creation payload
    draft_calls = [c for c in calls if c["url"].endswith("/messages") and c["method"] == "POST"]
    assert len(draft_calls) == 1
    draft_payload = json.loads(draft_calls[0]["body"].decode("utf-8"))
    assert len(draft_payload["attachments"]) == 1
    assert draft_payload["attachments"][0]["name"] == "empty-marker.txt"
    assert draft_payload["attachments"][0]["contentBytes"] == ""


# ---------------------------------------------------------------------------
# 10. Pass 3B Regression Tests (H4 Test-Scan Slot, M3 Mandatory Claims/ISO8601, L1 DLQ Idempotency)
# ---------------------------------------------------------------------------


def test_test_scan_never_burns_trial_or_paid_copier_slots():
    """Pass 3B H4 regression: POST /api/test-scan must not consume a copier slot in trial or licensed modes."""
    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    transport, _calls, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(
            tenant_id="t",
            client_id="c",
            client_secret="s",
            default_sender="scans@contoso.com",
            force_default_sender=True,
        ),
        transport=transport,
    )

    # 1. Free Trial: test scan via Admin UI uses 1 trial scan but 0 copier slots,
    #    so the user's real copier (192.168.1.50) is still allowed!
    trial_gate = LicenseGate("", public_key=pub_bytes)
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=2525, allowed_ips=["127.0.0.1", "192.168.1.0/24"]),
        lambda m, _ip: graph_sender.send_mail(m),
        license_gate=trial_gate,
    )
    admin = AdminServer(relay, graph_sender, host="127.0.0.1", port=0)
    admin.start()
    try:
        base = f"http://127.0.0.1:{admin.bound_port}"
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": admin.csrf_token}
        req = urllib.request.Request(
            f"{base}/api/test-scan",
            data=json.dumps({"recipient": "ops@contoso.com"}).encode(),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert json.loads(resp.read().decode("utf-8"))["ok"] is True

        status = trial_gate.status_dict()
        assert status["trial_scans_used"] == 1
        assert status["active_copiers"] == 0

        # Real office copier still gets the sole Free Trial slot
        real_scan = trial_gate.check_and_record_scan("192.168.1.50")
        assert real_scan.allowed is True
        assert real_scan.active_copiers == 1
        assert real_scan.trial_scans_used == 2

        # Second distinct real copier is still blocked at 1/1
        second_copier = trial_gate.check_and_record_scan("192.168.1.51")
        assert second_copier.allowed is False
        assert "1/1" in second_copier.reason

        # Trial scan limit (10/10) still blocks test scans once exhausted
        for _ in range(8):
            assert trial_gate.check_and_record_scan("127.0.0.1", is_test_scan=True).allowed is True
        exhausted = trial_gate.check_and_record_scan("127.0.0.1", is_test_scan=True)
        assert exhausted.allowed is False
        assert exhausted.trial_scans_remaining == 0
    finally:
        admin.stop()

    # 2. Paid Single-Site (3 copiers): test scan does not burn any of the 3 copier slots
    single_key = sign_license_payload({"tier": "single", "license_id": "VD-SINGLE-3"}, priv_bytes)
    paid_gate = LicenseGate(single_key, public_key=pub_bytes)
    assert paid_gate.check_and_record_scan("127.0.0.1", is_test_scan=True).allowed is True
    assert paid_gate.status_dict()["active_copiers"] == 0
    for ip in ("10.0.0.1", "10.0.0.2", "10.0.0.3"):
        assert paid_gate.check_and_record_scan(ip).allowed is True
    assert paid_gate.check_and_record_scan("10.0.0.4").allowed is False
    # Test scan still works even when all 3 copier slots are full
    assert paid_gate.check_and_record_scan("127.0.0.1", is_test_scan=True).allowed is True


def test_license_gate_mandatory_product_issued_at_and_iso8601_expires_at():
    """Pass 3B M3 regression: require product=='scan-relay' & issued_at; accept ISO-8601 expires_at."""
    priv_bytes, pub_bytes = _generate_ed25519_keypair()
    priv = Ed25519PrivateKey.from_private_bytes(priv_bytes)

    def _raw_sign(payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        p_b64 = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
        sig = priv.sign(f"vd_relay_v1.{p_b64}".encode("ascii"))
        s_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode("ascii")
        return f"vd_relay_v1.{p_b64}.{s_b64}"

    # Missing product -> rejected
    tok_no_prod = _raw_sign({"tier": "office", "issued_at": "2026-12-01T00:00:00Z"})
    res_no_prod = verify_license_key(tok_no_prod, public_key=pub_bytes, today=_dt.date(2026, 12, 10))
    assert res_no_prod.valid is False
    assert "scan-relay" in res_no_prod.reason

    # Empty product -> rejected
    tok_empty_prod = _raw_sign({"product": "", "tier": "office", "issued_at": "2026-12-01T00:00:00Z"})
    assert verify_license_key(tok_empty_prod, public_key=pub_bytes, today=_dt.date(2026, 12, 10)).valid is False

    # Missing issued_at -> rejected
    tok_no_issued = _raw_sign({"product": "scan-relay", "tier": "office"})
    res_no_issued = verify_license_key(tok_no_issued, public_key=pub_bytes, today=_dt.date(2026, 12, 10))
    assert res_no_issued.valid is False
    assert "issued_at" in res_no_issued.reason

    # Full ISO-8601 expires_at in future -> accepted
    tok_iso_valid = _raw_sign(
        {
            "product": "scan-relay",
            "tier": "office",
            "issued_at": "2026-12-01T00:00:00Z",
            "expires_at": "2027-12-31T00:00:00Z",
        }
    )
    res_iso_ok = verify_license_key(tok_iso_valid, public_key=pub_bytes, today=_dt.date(2026, 12, 10))
    assert res_iso_ok.valid is True
    assert res_iso_ok.expires_at == "2027-12-31T00:00:00Z"

    # Full ISO-8601 expires_at in past -> rejected as expired
    tok_iso_exp = _raw_sign(
        {
            "product": "scan-relay",
            "tier": "office",
            "issued_at": "2025-01-01T00:00:00Z",
            "expires_at": "2026-06-01T12:00:00Z",
        }
    )
    res_iso_exp = verify_license_key(tok_iso_exp, public_key=pub_bytes, today=_dt.date(2026, 12, 10))
    assert res_iso_exp.valid is False
    assert "expired" in res_iso_exp.reason.lower()


def test_dlq_retry_entry_refuses_already_delivered_without_second_send(tmp_path: Path):
    """Pass 3B L1 regression: retry_entry() must refuse already-delivered entries with zero duplicate sends."""
    from graph_sender import GraphSendResult

    dlq = DeadLetterQueue(tmp_path / "dlq_idem.json")
    msg = RelayMessage(
        mail_from="scans@contoso.com",
        rcpt_to=["ap@contoso.com"],
        subject="Invoice #99",
        attachments=[ScanAttachment("inv.pdf", "application/pdf", b"%PDF-1.4\n%%EOF\n")],
    )
    entry = dlq.enqueue(msg, "192.168.1.25", "Transient 503")

    send_count = [0]

    def _sender(_m: RelayMessage) -> GraphSendResult:
        send_count[0] += 1
        return GraphSendResult(
            ok=True,
            status_code=202,
            sender="scans@contoso.com",
            recipient_count=1,
            attachment_count=1,
            upload_mode="inline",
        )

    first = dlq.retry_entry(entry.id, _sender)
    assert first["ok"] is True
    assert first["entry"]["status"] == "delivered"
    assert send_count[0] == 1

    # Second retry of the delivered entry must return early with already_delivered and NOT call sender again
    second = dlq.retry_entry(entry.id, _sender)
    assert second["ok"] is False
    assert second["already_delivered"] is True
    assert send_count[0] == 1


# ---------------------------------------------------------------------------
# 11. P0 Kill Session 2 Regression Tests (>3 MB 403, 150 MB, Multi-Tenant, 30-Day Expiry, Docker/PS1)
# ---------------------------------------------------------------------------


def test_graph_upload_session_403_returns_actionable_mail_readwrite_guidance():
    """HTTP 403 on >3 MB draft/upload-session must instruct admin to grant RBAC-scoped Mail.ReadWrite."""
    from graph_sender import GraphSenderError

    for fail_stage in ("messages", "createUploadSession"):
        def _transport_403(
            method: str,
            url: str,
            headers: dict[str, str],
            body: Optional[bytes],
            timeout: float,
            _stage: str = fail_stage,
        ) -> HttpResponse:
            if "login.microsoftonline.com" in url:
                return HttpResponse(
                    200,
                    {"content-type": "application/json"},
                    json.dumps({"access_token": "tok-403", "expires_in": 3600}).encode(),
                )
            if url.endswith("/messages") and method == "POST":
                if _stage == "messages":
                    return HttpResponse(
                        403,
                        {"content-type": "application/json"},
                        b'{"error":{"code":"ErrorAccessDenied","message":"Access is denied."}}',
                    )
                return HttpResponse(
                    201,
                    {"content-type": "application/json"},
                    json.dumps({"id": "draft-403"}).encode(),
                )
            if url.endswith("/attachments/createUploadSession") and method == "POST":
                return HttpResponse(
                    403,
                    {"content-type": "application/json"},
                    b'{"error":{"code":"ErrorAccessDenied","message":"Access is denied."}}',
                )
            return HttpResponse(404, {}, b"")

        sender = GraphMailSender(
            GraphConfig(
                tenant_id="t-403",
                client_id="c-403",
                client_secret="s-403",
                default_sender="scans@contoso.com",
                inline_attachment_limit_bytes=1024,
            ),
            transport=_transport_403,
            sleep=lambda _: None,
        )
        big_msg = RelayMessage(
            mail_from="scans@contoso.com",
            rcpt_to=["legal@contoso.com"],
            subject="6 MB Color Scan",
            attachments=[ScanAttachment("scan.pdf", "application/pdf", b"%PDF-1.4\n" + (b"P" * 4096))],
        )
        with pytest.raises(GraphSenderError) as exc_info:
            sender.send_mail(big_msg)
        assert exc_info.value.status_code == 403
        err_text = str(exc_info.value)
        assert "ErrorAccessDenied" in err_text
        assert "Mail.ReadWrite" in err_text
        assert "Mail.Send" in err_text
        assert "RBAC" in err_text
        assert ">3 MB" in err_text

    # Also verify HTTP 413 / ErrorMessageSizeExceeded gives Set-Mailbox -MaxSendSize 150MB hint
    def _transport_413(method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout: float) -> HttpResponse:
        if "login.microsoftonline.com" in url:
            return HttpResponse(
                200,
                {"content-type": "application/json"},
                json.dumps({"access_token": "tok-413", "expires_in": 3600}).encode(),
            )
        return HttpResponse(
            413,
            {"content-type": "application/json"},
            b'{"error":{"code":"ErrorMessageSizeExceeded","message":"The message exceeds the maximum supported size."}}',
        )

    sender_413 = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=_transport_413,
        sleep=lambda _: None,
    )
    with pytest.raises(GraphSenderError) as exc_413:
        sender_413.send_mail(RelayMessage(mail_from="scans@contoso.com", rcpt_to=["a@contoso.com"]))
    assert exc_413.value.status_code == 413
    assert "MaxSendSize 150MB" in str(exc_413.value)


def test_default_max_message_bytes_is_150mb_and_configurable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Default SMTP max_message_bytes must be 150 MB (157,286,400 bytes) and configurable."""
    import config as cfg_mod

    expected_150mb = 150 * 1024 * 1024
    assert SmtpConfig().max_message_bytes == expected_150mb
    assert cfg_mod.RelayAppConfig().smtp.max_message_bytes == expected_150mb

    # Verify relay.example.json ships with 150 MB default
    example_path = Path(__file__).resolve().parents[1] / "relay.example.json"
    example_cfg = cfg_mod.load_config(example_path)
    assert example_cfg.smtp.max_message_bytes == expected_150mb

    # Verify EHLO SIZE advertises 150 MB by default
    transport, _, _ = _make_mock_graph_transport()
    graph_sender = GraphMailSender(
        GraphConfig(tenant_id="t", client_id="c", client_secret="s", default_sender="scans@contoso.com"),
        transport=transport,
    )
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=0, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
    )
    with _RunningSmtpHarness(relay) as srv:
        with smtplib.SMTP("127.0.0.1", srv.bound_port, timeout=5) as client:
            code, ehlo_resp = client.ehlo("ricoh.lan")
            assert code == 250
            assert f"SIZE {expected_150mb}".encode("ascii") in ehlo_resp

    # Verify env var override VERGEDOCS_MAX_MESSAGE_BYTES works when config omits it
    monkeypatch.setenv("VERGEDOCS_MAX_MESSAGE_BYTES", str(80 * 1024 * 1024))
    env_loaded = cfg_mod.RelayAppConfig.from_dict({})
    assert env_loaded.smtp.max_message_bytes == 80 * 1024 * 1024

    # Verify explicit JSON value wins over env var
    custom_file = tmp_path / "custom.json"
    custom_file.write_text(json.dumps({"smtp": {"max_message_bytes": 50 * 1024 * 1024}}), encoding="utf-8")
    assert cfg_mod.load_config(custom_file).smtp.max_message_bytes == 50 * 1024 * 1024


def test_multi_tenant_sender_domain_routing_and_isolated_token_caches(tmp_path: Path):
    """One MSP host must route sender domains to isolated M365 tenants with isolated OAuth token caches."""
    import config as cfg_mod
    from graph_sender import TenantRoute

    calls: list[dict[str, Any]] = []
    token_counts: dict[str, int] = {}

    def multi_transport(method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout: float) -> HttpResponse:
        calls.append({"method": method, "url": url, "headers": dict(headers), "body": body})
        if "login.microsoftonline.com" in url and url.endswith("/oauth2/v2.0/token"):
            tenant_seg = url.split("login.microsoftonline.com/")[1].split("/")[0]
            token_counts[tenant_seg] = token_counts.get(tenant_seg, 0) + 1
            return HttpResponse(
                200,
                {"content-type": "application/json"},
                json.dumps({"access_token": f"tok-{tenant_seg}-{token_counts[tenant_seg]}", "expires_in": 3600}).encode(),
            )
        if url.endswith("/sendMail"):
            return HttpResponse(202, {}, b"")
        return HttpResponse(404, {}, b"")

    app_cfg = cfg_mod.RelayAppConfig(
        graph=GraphConfig(
            tenant_id="tenant-default",
            client_id="client-default",
            client_secret="secret-default",
            default_sender="scans@msp-default.com",
            force_default_sender=True,
            tenant_routes={
                "clinic-a.com": TenantRoute(
                    sender_domain="clinic-a.com",
                    tenant_id="tenant-a",
                    client_id="client-a",
                    client_secret="secret-a",
                    default_sender="scans@clinic-a.com",
                    force_default_sender=True,
                    secret_expires_at="2027-08-01",
                ),
                "lawfirm-b.com": TenantRoute(
                    sender_domain="lawfirm-b.com",
                    tenant_id="tenant-b",
                    client_id="client-b",
                    client_secret="secret-b",
                    default_sender="intake@lawfirm-b.com",
                    force_default_sender=True,
                    secret_expires_at="2027-01-05",
                ),
            },
        )
    )

    # Persist and reload via config.py to confirm round-trip serialization
    cfg_file = tmp_path / "msp_relay.json"
    cfg_mod.save_config(cfg_file, app_cfg)
    reloaded = cfg_mod.load_config(cfg_file)
    assert set(reloaded.graph.tenant_routes.keys()) == {"clinic-a.com", "lawfirm-b.com"}

    sender = GraphMailSender(reloaded.graph, transport=multi_transport, sleep=lambda _: None)

    # 1. Client A scan -> tenant-a token + scans@clinic-a.com
    res_a1 = sender.send_mail(RelayMessage(mail_from="mfp1@clinic-a.com", rcpt_to=["dr@clinic-a.com"]))
    assert res_a1.ok is True
    assert res_a1.tenant_domain == "clinic-a.com"
    assert res_a1.sender == "scans@clinic-a.com"

    # 2. Client B scan (mixed case) -> tenant-b token + intake@lawfirm-b.com
    res_b1 = sender.send_mail(RelayMessage(mail_from="Xerox@LAWFIRM-B.COM", rcpt_to=["partner@lawfirm-b.com"]))
    assert res_b1.ok is True
    assert res_b1.tenant_domain == "lawfirm-b.com"
    assert res_b1.sender == "intake@lawfirm-b.com"

    # 3. Second Client A scan hits cached tenant-a token without re-authenticating
    res_a2 = sender.send_mail(RelayMessage(mail_from="mfp2@clinic-a.com", rcpt_to=["billing@clinic-a.com"]))
    assert res_a2.ok is True
    assert token_counts == {"tenant-a": 1, "tenant-b": 1}

    # 4. Unmapped domain falls back cleanly to default tenant
    res_def = sender.send_mail(RelayMessage(mail_from="copier@unknown.local", rcpt_to=["ops@msp-default.com"]))
    assert res_def.ok is True
    assert res_def.tenant_domain == "default"
    assert res_def.sender == "scans@msp-default.com"
    assert token_counts == {"tenant-a": 1, "tenant-b": 1, "tenant-default": 1}

    # Verify each /sendMail received strictly its own tenant's Bearer token
    send_calls = [c for c in calls if c["url"].endswith("/sendMail")]
    assert send_calls[0]["headers"]["Authorization"] == "Bearer tok-tenant-a-1"
    assert "scans%40clinic-a.com" in send_calls[0]["url"]
    assert send_calls[1]["headers"]["Authorization"] == "Bearer tok-tenant-b-1"
    assert "intake%40lawfirm-b.com" in send_calls[1]["url"]
    assert send_calls[2]["headers"]["Authorization"] == "Bearer tok-tenant-a-1"
    assert send_calls[3]["headers"]["Authorization"] == "Bearer tok-tenant-default-1"


def test_30_day_secret_expiry_health_banner_and_webhook_alerts():
    """30-day secret-expiry checker must surface on /api/health, Admin UI, and HTTPS alert webhooks."""
    import config as cfg_mod
    from graph_sender import TenantRoute, dispatch_expiry_webhook

    fixed_now = _dt.datetime(2026, 12, 11, 12, 0, 0, tzinfo=_dt.timezone.utc)

    # Boundary checks: 45 days (ok), 30 days (expiring_soon), 10 days (expiring_soon), -2 days (expired), invalid
    assert cfg_mod.check_secret_expiry("", now=fixed_now)["status"] == "untracked"
    assert cfg_mod.check_secret_expiry("2027-01-25", warn_days=30, now=fixed_now)["status"] == "ok"
    res_30 = cfg_mod.check_secret_expiry("2027-01-10", warn_days=30, now=fixed_now)
    assert res_30["status"] == "expiring_soon" and res_30["warning"] is True and res_30["days_remaining"] == 30
    res_exp = cfg_mod.check_secret_expiry("2026-12-09", warn_days=30, now=fixed_now)
    assert res_exp["status"] == "expired" and res_exp["expired"] is True and res_exp["days_remaining"] == -2
    assert cfg_mod.check_secret_expiry("not-a-date", warn_days=30, now=fixed_now)["status"] == "invalid"

    # Non-HTTPS webhook URL must be rejected
    bad_wh = dispatch_expiry_webhook("http://insecure.example/hook", {"warning": True, "alerts": []})
    assert bad_wh["ok"] is False and bad_wh["sent"] is False

    # End-to-end AdminServer /api/health + /api/status + /api/alerts/check-expiry + /api/config/tenants
    webhook_calls: list[dict[str, Any]] = []

    def mock_webhook(method: str, url: str, headers: dict[str, str], body: Optional[bytes], timeout: float) -> HttpResponse:
        webhook_calls.append({"method": method, "url": url, "body": body})
        return HttpResponse(200, {"content-type": "application/json"}, b'{"ok":true}')

    transport, _, _ = _make_mock_graph_transport()
    graph_cfg = GraphConfig(
        tenant_id="t-main",
        client_id="c-main",
        client_secret="SUPER-SECRET-MAIN-999",
        default_sender="scans@main.example",
        secret_expires_at="2027-06-01",
        secret_expiry_warn_days=30,
        alert_webhook_url="https://hooks.example.com/vergedocs-expiry",
        tenant_routes={
            "clinic-soon.com": TenantRoute(
                sender_domain="clinic-soon.com",
                tenant_id="t-clinic",
                client_id="c-clinic",
                client_secret="SUPER-SECRET-CLINIC-888",
                default_sender="scans@clinic-soon.com",
                secret_expires_at="2026-12-25",  # 14 days from fixed_now -> warning!
            )
        },
    )
    graph_sender = GraphMailSender(graph_cfg, transport=transport)
    relay = SmtpRelayServer(
        SmtpConfig(host="127.0.0.1", port=2525, allowed_ips=["127.0.0.1"]),
        lambda m, _ip: graph_sender.send_mail(m),
    )
    admin = AdminServer(
        relay,
        graph_sender,
        host="127.0.0.1",
        port=0,
        now_fn=lambda: fixed_now,
        webhook_transport=mock_webhook,
    )
    admin.start()
    try:
        base = f"http://127.0.0.1:{admin.bound_port}"
        csrf_hdr = {"Content-Type": "application/json", "X-VergeDocs-CSRF": admin.csrf_token}

        # 1. GET /api/health surfaces expiring secret warning and leaks zero secrets
        with urllib.request.urlopen(f"{base}/api/health", timeout=5) as resp:
            assert resp.status == 200
            raw_health = resp.read().decode("utf-8")
            health = json.loads(raw_health)
        assert health["ok"] is True
        assert health["status"] == "warning"
        assert health["tenant_route_count"] == 1
        assert health["smtp"]["max_message_bytes"] == 150 * 1024 * 1024
        assert health["secret_expiry"]["status"] == "expiring_soon"
        assert health["secret_expiry"]["warning"] is True
        assert health["secret_expiry"]["alerts"][0]["scope"] == "clinic-soon.com"
        assert health["secret_expiry"]["alerts"][0]["days_remaining"] == 14
        assert "SUPER-SECRET-MAIN-999" not in raw_health
        assert "SUPER-SECRET-CLINIC-888" not in raw_health

        # 2. Dashboard HTML includes warning banner & Mail.ReadWrite instructions
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        assert "secret-expiry-banner" in html
        assert "Mail.ReadWrite" in html
        assert "entra-secret-expires" in html
        assert "tenants-tbody" in html

        # 3. POST /api/alerts/check-expiry dispatches HTTPS webhook with zero secret leakage
        req_wh = urllib.request.Request(
            f"{base}/api/alerts/check-expiry",
            data=json.dumps({"send_webhook": True}).encode(),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_wh, timeout=5) as resp:
            wh_res = json.loads(resp.read().decode("utf-8"))
        assert wh_res["ok"] is True
        assert wh_res["webhook"]["sent"] is True
        assert len(webhook_calls) == 1
        wh_body = webhook_calls[0]["body"].decode("utf-8")
        assert "clinic-soon.com" in wh_body
        assert "SUPER-SECRET" not in wh_body

        # 4. POST /api/config/tenants upsert & delete + secret redaction on /api/status
        req_add = urllib.request.Request(
            f"{base}/api/config/tenants",
            data=json.dumps(
                {
                    "sender_domain": "cpa-firm.com",
                    "tenant_id": "t-cpa",
                    "client_id": "c-cpa",
                    "client_secret": "SUPER-SECRET-CPA-777",
                    "default_sender": "scans@cpa-firm.com",
                    "secret_expires_at": "2027-09-01",
                }
            ).encode(),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_add, timeout=5) as resp:
            add_res = json.loads(resp.read().decode("utf-8"))
        assert add_res["ok"] is True
        assert add_res["tenant_route_count"] == 2

        with urllib.request.urlopen(f"{base}/api/status", timeout=5) as resp:
            raw_status = resp.read().decode("utf-8")
        assert "SUPER-SECRET-CPA-777" not in raw_status
        assert "cpa-firm.com" in raw_status

        req_del = urllib.request.Request(
            f"{base}/api/config/tenants",
            data=json.dumps({"action": "delete", "sender_domain": "clinic-soon.com"}).encode(),
            headers=csrf_hdr,
            method="POST",
        )
        with urllib.request.urlopen(req_del, timeout=5) as resp:
            del_res = json.loads(resp.read().decode("utf-8"))
        assert del_res["ok"] is True
        assert del_res["tenant_route_count"] == 1
        assert del_res["secret_expiry"]["status"] == "ok"
    finally:
        admin.stop()


def test_dockerfile_install_service_ps1_and_entra_guide_validation():
    """Validate production Dockerfile (non-root 10001), zero-NSSM install-service.ps1 syntax, and Entra RBAC guide."""
    import shutil
    import subprocess

    pkg_root = Path(__file__).resolve().parents[1]
    dockerfile = (pkg_root / "Dockerfile").read_text(encoding="utf-8")
    ps1_path = pkg_root / "install-service.ps1"
    ps1_text = ps1_path.read_text(encoding="utf-8")
    entra_guide = (pkg_root / "ENTRA-SETUP-GUIDE.md").read_text(encoding="utf-8")

    # 1. Dockerfile: non-root 10001:10001, read-only friendly, zero pip bloat, /api/health HEALTHCHECK
    assert "USER 10001:10001" in dockerfile
    assert "--uid 10001" in dockerfile and "--gid 10001" in dockerfile
    assert "PYTHONDONTWRITEBYTECODE=1" in dockerfile
    assert "HEALTHCHECK" in dockerfile and "/api/health" in dockerfile
    assert "pip install" not in dockerfile.lower()
    assert "config.py" in dockerfile

    # 2. install-service.ps1: native sc.exe / WinSW, zero NSSM execution, least-privilege LocalService, ACLs & Firewall
    assert "nssm.exe" not in ps1_text.lower()
    assert "sc.exe" in ps1_text
    assert "icacls.exe" in ps1_text
    assert "New-NetFirewallRule" in ps1_text
    assert "LocalService" in ps1_text

    # Parse PowerShell AST on Windows to verify 0 syntax errors
    pwsh = shutil.which("powershell") or shutil.which("pwsh")
    if pwsh:
        check_cmd = (
            f"$errors = $null; "
            f"[void][System.Management.Automation.Language.Parser]::ParseFile('{ps1_path}', [ref]$null, [ref]$errors); "
            f"if ($errors.Count -gt 0) {{ $errors | ForEach-Object {{ Write-Error $_.Message }}; exit 1 }}"
        )
        proc = subprocess.run([pwsh, "-NoProfile", "-Command", check_cmd], capture_output=True, text=True)
        assert proc.returncode == 0, f"PowerShell syntax error in install-service.ps1: {proc.stderr}"

    # 3. ENTRA-SETUP-GUIDE.md documents RBAC-scoped Mail.Send + Mail.ReadWrite + 150 MB mailbox ceiling
    assert "Mail.Send" in entra_guide
    assert "Mail.ReadWrite" in entra_guide
    assert "New-ManagementScope" in entra_guide
    assert "New-ServicePrincipal" in entra_guide
    assert 'Role "Application Mail.Send"' in entra_guide
    assert 'Role "Application Mail.ReadWrite"' in entra_guide
    assert "Set-Mailbox" in entra_guide and "150MB" in entra_guide

