#!/usr/bin/env bash
# VergeDocs Airgap — Offline Zero-Egress Verification Script
# Verifies:
#   1. Container runs in --network none isolation
#   2. Loopback GET /v1/health reports airgap=true, outbound_egress=disabled, zero_retention=true
#   3. Loopback POST /v1/extract extracts an inline synthetic document cleanly
#   4. Outbound DNS resolution and external TCP connections fail inside the container
#
# © 2026 VergeDocs — https://vergedocs.com/airgap/ — support@vergedocs.com

set -euo pipefail

CONTAINER_NAME="${1:-${VERGEDOCS_CONTAINER_NAME:-vergedocs-airgap}}"

if ! docker inspect "${CONTAINER_NAME}" >/dev/null 2>&1; then
  echo "ERROR: Container '${CONTAINER_NAME}' not found." >&2
  exit 1
fi

NET_MODE="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "${CONTAINER_NAME}")"
if [[ "${NET_MODE}" != "none" ]]; then
  echo "ERROR: Expected NetworkMode=none, got '${NET_MODE}'." >&2
  exit 1
fi
echo "[PASS] Container NetworkMode verified as 'none'."

echo "[1/3] Verifying loopback GET /v1/health..."
docker exec -i "${CONTAINER_NAME}" python - <<'PY'
import json, urllib.request
resp = urllib.request.urlopen("http://127.0.0.1:8080/v1/health", timeout=3)
assert resp.status == 200, f"Unexpected status: {resp.status}"
data = json.loads(resp.read().decode("utf-8"))
assert data.get("status") == "ok", data
assert data.get("airgap") is True, data
assert data.get("outbound_egress") == "disabled", data
assert data.get("zero_retention") is True, data
print("[PASS] /v1/health:", json.dumps(data))
PY

echo "[2/3] Verifying loopback POST /v1/extract with synthetic CSV payload..."
docker exec -i "${CONTAINER_NAME}" python - <<'PY'
import json, urllib.error, urllib.request
payload = b"item,amount\nalpha,100\nbeta,200\n"
req = urllib.request.Request(
    "http://127.0.0.1:8080/v1/extract",
    data=payload,
    headers={
        "Content-Type": "text/csv",
        "X-Filename": "synthetic-check.csv",
        "X-Format": "csv",
        "Content-Length": str(len(payload)),
    },
    method="POST",
)
try:
    resp = urllib.request.urlopen(req, timeout=5)
    body = json.loads(resp.read().decode("utf-8"))
    assert resp.status == 200, resp.status
    assert body.get("status") == "ok", body
    print("[PASS] /v1/extract succeeded:", body.get("format"), "chunks=", len(body.get("chunks", [])))
except urllib.error.HTTPError as exc:
    detail = json.loads(exc.read().decode("utf-8"))
    if exc.code == 403 and detail.get("error", {}).get("code") == "license_required":
        print("ERROR: Container is unlicensed; set VERGEDOCS_LICENSE_KEY or VERGEDOCS_EVAL_MODE=1 to verify /v1/extract.", detail)
        raise SystemExit(1)
    raise
PY

echo "[3/3] Proving outbound DNS and external TCP egress are blocked inside --network none..."
docker exec -i "${CONTAINER_NAME}" python - <<'PY'
import socket

# Outbound DNS lookup must fail
try:
    socket.getaddrinfo("example.com", 443)
    raise AssertionError("SECURITY FAIL: Outbound DNS resolution succeeded!")
except OSError as exc:
    print(f"[PASS] Outbound DNS blocked as expected: {exc}")

# External TCP egress must fail
try:
    with socket.create_connection(("1.1.1.1", 443), timeout=2):
        raise AssertionError("SECURITY FAIL: External TCP egress succeeded!")
except OSError as exc:
    print(f"[PASS] External TCP egress blocked as expected: {exc}")

# Cloud IMDS TCP egress must fail
try:
    with socket.create_connection(("169.254.169.254", 80), timeout=2):
        raise AssertionError("SECURITY FAIL: Metadata endpoint reachable!")
except OSError as exc:
    print(f"[PASS] Metadata IMDS egress blocked as expected: {exc}")
PY

echo "ALL AIRGAP ZERO-EGRESS VERIFICATION CHECKS PASSED."
