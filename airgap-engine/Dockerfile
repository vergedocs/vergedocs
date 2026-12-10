# syntax=docker/dockerfile:1.7
# VergeDocs Airgap — Self-Hosted Zero-Egress VPC Extraction Engine
# Copyright (c) 2026 VergeDocs — https://vergedocs.com

# ---------------------------------------------------------------------------
# Stage 1: Dependency Builder
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS builder

ARG WITH_AWS_METERING=0

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt && \
    if [ "$WITH_AWS_METERING" = "1" ]; then \
        pip install --no-cache-dir boto3; \
    fi

# ---------------------------------------------------------------------------
# Stage 2: Hardened Non-Root Airgap Runtime
#   WITH_ADAPTERS=0     : Fast smoke/minimal runtime (all 19 formats via native
#                         pure-Python parsers, zero system binary bloat)
#   WITH_ADAPTERS=1     : Full enterprise stage with LibreOffice Writer/Draw,
#                         mdbtools, pst-utils, default-jre-headless, and /opt/mpxj
#                         optional MPXJ CLI jar hook
#   WITH_AWS_METERING=0 : Zero-egress default (no boto3 installed in image)
#   WITH_AWS_METERING=1 : Opt-in AWS Marketplace container build (installs boto3
#                         for RegisterUsage when AWS_MARKETPLACE_METERING=1)
# ---------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

ARG WITH_ADAPTERS=0
ARG WITH_AWS_METERING=0

LABEL org.opencontainers.image.title="VergeDocs Airgap" \
      org.opencontainers.image.description="Self-hosted zero-egress deterministic document extraction engine for legacy enterprise formats." \
      org.opencontainers.image.vendor="VergeDocs" \
      org.opencontainers.image.url="https://vergedocs.com" \
      org.opencontainers.image.version="1.0.0"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VERGEDOCS_HOST="0.0.0.0" \
    VERGEDOCS_PORT="8080" \
    VERGEDOCS_TELEMETRY="0" \
    VERGEDOCS_PUBLIC_KEY="J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM" \
    VERGEDOCS_MPXJ_JAR="/opt/mpxj/mpxj-cli.jar" \
    DO_NOT_TRACK="1" \
    HOME="/tmp"

# Optional external CLI adapters (.pub, .wpd, .mdb, .accdb, .pst, .mpp Java/MPXJ hook)
RUN if [ "$WITH_ADAPTERS" = "1" ]; then \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            libreoffice-writer \
            libreoffice-draw \
            mdbtools \
            pst-utils \
            default-jre-headless && \
        apt-get clean && \
        rm -rf /var/lib/apt/lists/* && \
        mkdir -p /opt/mpxj; \
    fi

# Create unprivileged service account (UID 10001)
RUN groupadd --gid 10001 vergedocs && \
    useradd --uid 10001 --gid 10001 --shell /usr/sbin/nologin --no-create-home vergedocs

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY ole2_parser.py license_manager.py keygen_cli.py redactor.py chunker.py extractors.py server.py /app/

RUN chown -R vergedocs:vergedocs /app && \
    if [ -d /opt/mpxj ]; then chown -R vergedocs:vergedocs /opt/mpxj; fi

USER 10001:10001

EXPOSE 8080

# Zero-dependency stdlib healthcheck (no curl/wget required inside container)
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request, sys; r = urllib.request.urlopen('http://127.0.0.1:8080/v1/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"

ENTRYPOINT ["python", "/app/server.py"]
