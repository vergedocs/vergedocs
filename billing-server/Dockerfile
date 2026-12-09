FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VERGEDOCS_BILLING_HOST=0.0.0.0 \
    VERGEDOCS_BILLING_PORT=8088 \
    VERGEDOCS_FULFILLMENTS_DB=/data/fulfillments.db

WORKDIR /app

# Create non-root runtime user and persistent data directory
RUN groupadd -r vergedocs && useradd -r -g vergedocs vergedocs \
    && mkdir -p /data && chown -R vergedocs:vergedocs /data

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir cryptography>=42.0.0

COPY catalog.py license_issuer.py store.py mailer.py webhook_server.py setup_stripe_catalog.py /app/

USER vergedocs

EXPOSE 8088

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8088/health', timeout=3)" || exit 1

ENTRYPOINT ["python", "/app/webhook_server.py"]
