# VergeDocs Scan Relay — Clean-Room Production Linux Container
# Non-root (10001:10001), read-only root filesystem friendly, zero external pip bloat.
# Copyright (c) 2026 VergeDocs. All rights reserved.

FROM python:3.12-slim

LABEL org.opencontainers.image.title="VergeDocs Scan Relay" \
      org.opencontainers.image.description="On-premises LAN SMTP-to-Microsoft 365 Graph OAuth 2.0 copier relay (zero cloud hop, up to 150 MB)" \
      org.opencontainers.image.vendor="VergeDocs" \
      org.opencontainers.image.url="https://vergedocs.com/tools/scan-relay/"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    VERGEDOCS_CONFIG_PATH=/data/relay.json

WORKDIR /app

# Create dedicated non-root user and group (10001:10001) and writable /data mount point
RUN groupadd --gid 10001 --system vergedocs \
    && useradd --uid 10001 --gid 10001 --system --no-create-home --shell /usr/sbin/nologin vergedocs \
    && mkdir -p /data \
    && chown 10001:10001 /data

# Copy strictly the zero-dependency Python stdlib runtime modules
COPY --chown=10001:10001 \
    config.py \
    graph_sender.py \
    smtp_relay.py \
    license_gate.py \
    dlq.py \
    copier_templates.py \
    admin_ui.py \
    cli.py \
    /app/

RUN chmod 0555 /app && chmod 0444 /app/*.py

EXPOSE 2525 8090
VOLUME ["/data"]

USER 10001:10001

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8090/api/health', timeout=3); sys.exit(0 if r.status == 200 else 1)"]

ENTRYPOINT ["python", "/app/cli.py"]
CMD ["serve", "--config", "/data/relay.json", "--smtp-host", "0.0.0.0", "--admin-host", "127.0.0.1"]
