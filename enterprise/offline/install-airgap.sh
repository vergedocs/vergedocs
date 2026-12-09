#!/usr/bin/env bash
# VergeDocs Airgap — Offline Air-Gapped Container Installer
# Verifies SHA-256 of the offline OCI tarball, loads it via docker load,
# and starts the container with strict zero-egress & restricted hardening.
#
# © 2026 VergeDocs — https://vergedocs.com/airgap/ — support@vergedocs.com

set -euo pipefail

TARBALL_PATH="${1:-vergedocs-airgap-1.0.0.tar}"
CHECKSUM_PATH="${2:-${TARBALL_PATH}.sha256}"
IMAGE_REF="${VERGEDOCS_IMAGE:-vergedocs/airgap:1.0.0}"
CONTAINER_NAME="${VERGEDOCS_CONTAINER_NAME:-vergedocs-airgap}"
EVAL_MODE="${VERGEDOCS_EVAL_MODE:-0}"
MAX_BYTES="${VERGEDOCS_MAX_BYTES:-104857600}"

if [[ ! -f "${TARBALL_PATH}" ]]; then
  echo "ERROR: Offline container tarball not found: ${TARBALL_PATH}" >&2
  exit 1
fi

if [[ ! -f "${CHECKSUM_PATH}" ]]; then
  echo "ERROR: SHA-256 checksum file not found: ${CHECKSUM_PATH}" >&2
  exit 1
fi

echo "[1/4] Verifying SHA-256 integrity of ${TARBALL_PATH}..."
if command -v sha256sum >/dev/null 2>&1; then
  sha256sum -c "${CHECKSUM_PATH}"
elif command -v shasum >/dev/null 2>&1; then
  shasum -a 256 -c "${CHECKSUM_PATH}"
else
  echo "ERROR: Neither sha256sum nor shasum is installed." >&2
  exit 1
fi

echo "[2/4] Loading offline OCI image into local Docker engine..."
docker load -i "${TARBALL_PATH}"

if docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  echo "[3/4] Replacing existing container ${CONTAINER_NAME}..."
  docker rm -f "${CONTAINER_NAME}" >/dev/null
else
  echo "[3/4] Preparing fresh container ${CONTAINER_NAME}..."
fi

DOCKER_ENV_ARGS=(
  -e "VERGEDOCS_HOST=0.0.0.0"
  -e "VERGEDOCS_PORT=8080"
  -e "VERGEDOCS_MAX_BYTES=${MAX_BYTES}"
  -e "VERGEDOCS_TELEMETRY=0"
  -e "DO_NOT_TRACK=1"
  -e "VERGEDOCS_EVAL_MODE=${EVAL_MODE}"
)

if [[ -n "${VERGEDOCS_LICENSE_KEY:-}" ]]; then
  DOCKER_ENV_ARGS+=(-e "VERGEDOCS_LICENSE_KEY=${VERGEDOCS_LICENSE_KEY}")
fi
if [[ -n "${VERGEDOCS_PUBLIC_KEY:-}" ]]; then
  DOCKER_ENV_ARGS+=(-e "VERGEDOCS_PUBLIC_KEY=${VERGEDOCS_PUBLIC_KEY}")
fi

echo "[4/4] Starting hardened zero-egress container (--network none)..."
docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  --network none \
  --read-only \
  --user 10001:10001 \
  --cap-drop ALL \
  --security-opt no-new-privileges:true \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m \
  "${DOCKER_ENV_ARGS[@]}" \
  "${IMAGE_REF}"

echo "Waiting for loopback /v1/health inside ${CONTAINER_NAME}..."
for _ in $(seq 1 15); do
  if docker exec "${CONTAINER_NAME}" python -c \
    "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8080/v1/health', timeout=2); sys.exit(0 if r.status == 200 else 1)"; then
    echo "VergeDocs Airgap installed and healthy in strict --network none isolation."
    exit 0
  fi
  sleep 1
done

echo "ERROR: Container failed loopback /v1/health check." >&2
docker logs "${CONTAINER_NAME}" >&2 || true
exit 1
