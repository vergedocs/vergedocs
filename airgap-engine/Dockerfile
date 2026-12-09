# syntax=docker/dockerfile:1.7
# VergeDocs Airgap — Self-Hosted Zero-Egress VPC Extraction Engine
# Operated by Taurus Silver LLC (DBA VergeDocs) — https://vergedocs.com

# ---------------------------------------------------------------------------
# Stage 1: Dependency Builder
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt

# ---------------------------------------------------------------------------
# Stage 2: Hardened Non-Root Airgap Runtime
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ARG WITH_ADAPTERS=0

LABEL org.opencontainers.image.title="VergeDocs Airgap" \
      org.opencontainers.image.description="Self-hosted zero-egress deterministic document extraction engine for legacy enterprise formats." \
      org.opencontainers.image.vendor="Taurus Silver LLC" \
      org.opencontainers.image.url="https://vergedocs.com" \
      org.opencontainers.image.version="1.0.0"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VERGEDOCS_HOST="0.0.0.0" \
    VERGEDOCS_PORT="8080" \
    VERGEDOCS_TELEMETRY="0" \
    DO_NOT_TRACK="1" \
    HOME="/tmp"

# Optional external CLI adapters (.pub, .wpd, .mdb, .accdb, .pst)
RUN if [ "$WITH_ADAPTERS" = "1" ]; then \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            libreoffice-writer \
            mdbtools \
            pst-utils && \
        apt-get clean && \
        rm -rf /var/lib/apt/lists/*; \
    fi

# Create unprivileged service account (UID 10001)
RUN groupadd --gid 10001 vergedocs && \
    useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --no-create-home vergedocs

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY license_manager.py keygen_cli.py extractors.py server.py /app/

RUN chown -R vergedocs:vergedocs /app

USER 10001:10001

EXPOSE 8080

# Zero-dependency stdlib healthcheck (no curl/wget required inside container)
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8080/v1/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"

ENTRYPOINT ["python", "/app/server.py"]
