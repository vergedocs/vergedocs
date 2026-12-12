#!/usr/bin/env bash
# VergeDocs — Clean-Room Ubuntu 24.04 Billing & License Fulfillment VPS Provisioner
# Provisions:
#   1. UFW firewall (default deny incoming; allow 22/tcp, 80/tcp, 443/tcp)
#   2. fail2ban SSH intrusion protection
#   3. Official Docker Engine + Docker Compose v2 plugin
#   4. Isolated VergeDocs Billing Docker Compose stack (127.0.0.1:8088)
#   5. Caddy automatic TLS reverse proxy for billing-server/
#   6. Nightly AES-256-CBC (PBKDF2) encrypted SQLite license-store backup cron
#   7. Live /healthz verification
#
# © 2026 VergeDocs — https://vergedocs.com — billing@vergedocs.com

set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

BILLING_DOMAIN="${BILLING_DOMAIN:-billing.vergedocs.com}"
ACME_EMAIL="${ACME_EMAIL:-billing@vergedocs.com}"
INSTALL_ROOT="${INSTALL_ROOT:-/opt/vergedocs-billing}"
APP_SRC_DIR="${APP_SRC_DIR:-}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: Run this provisioning script as root (sudo -E bash provision-billing-vps.sh)." >&2
  exit 1
fi

if [[ -f /etc/os-release ]]; then
  # shellcheck disable=SC1091
  source /etc/os-release
  if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
    echo "WARN: Designed for Ubuntu 24.04 LTS; detected ${PRETTY_NAME:-unknown}." >&2
  fi
fi

echo "[1/7] Installing base security, firewall, and backup packages..."
apt-get update -y
apt-get install -y --no-install-recommends \
  ca-certificates \
  curl \
  gnupg \
  lsb-release \
  ufw \
  fail2ban \
  sqlite3 \
  openssl \
  cron \
  debian-keyring \
  debian-archive-keyring \
  apt-transport-https

echo "[2/7] Configuring UFW firewall (deny incoming except 22, 80, 443)..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment "SSH administration"
ufw allow 80/tcp comment "HTTP ACME challenge & redirect"
ufw allow 443/tcp comment "HTTPS Caddy TLS"
ufw --force enable
ufw status verbose

echo "[3/7] Configuring fail2ban for SSH..."
install -d -m 0755 /etc/fail2ban/jail.d
cat <<'EOF' >/etc/fail2ban/jail.d/vergedocs-sshd.conf
[sshd]
enabled = true
port = ssh
backend = systemd
maxretry = 5
findtime = 10m
bantime = 1h
EOF
systemctl enable fail2ban
systemctl restart fail2ban

echo "[4/7] Installing Docker Engine & Docker Compose plugin..."
install -d -m 0755 /etc/apt/keyrings
if [[ ! -f /etc/apt/keyrings/docker.asc ]]; then
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
fi

ARCH="$(dpkg --print-architecture)"
CODENAME="$(. /etc/os-release && echo "${VERSION_CODENAME:-noble}")"
cat <<EOF >/etc/apt/sources.list.d/docker.list
deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable
EOF

apt-get update -y
apt-get install -y --no-install-recommends \
  docker-ce \
  docker-ce-cli \
  containerd.io \
  docker-buildx-plugin \
  docker-compose-plugin

systemctl enable docker
systemctl start docker

echo "[5/7] Installing Caddy automatic TLS reverse proxy..."
if [[ ! -f /usr/share/keyrings/caddy-stable-archive-keyring.gpg ]]; then
  curl -1sLf "https://dl.cloudsmith.io/public/caddy/stable/gpg.key" \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
fi
curl -1sLf "https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt" \
  >/etc/apt/sources.list.d/caddy-stable.list
apt-get update -y
apt-get install -y --no-install-recommends caddy

cat <<EOF >/etc/caddy/Caddyfile
{
	email ${ACME_EMAIL}
}

${BILLING_DOMAIN} {
	encode gzip zstd

	header {
		Strict-Transport-Security "max-age=31536000; includeSubDomains; preload"
		X-Content-Type-Options "nosniff"
		X-Frame-Options "DENY"
		Referrer-Policy "no-referrer"
		-Server
	}

	reverse_proxy 127.0.0.1:8088 {
		health_uri /healthz
		health_interval 30s
		health_timeout 5s
	}
}
EOF

caddy validate --config /etc/caddy/Caddyfile
systemctl enable caddy
systemctl restart caddy

echo "[6/7] Preparing isolated billing service layout under ${INSTALL_ROOT}..."
install -d -m 0750 "${INSTALL_ROOT}" "${INSTALL_ROOT}/app" "${INSTALL_ROOT}/data" "${INSTALL_ROOT}/secrets" "${INSTALL_ROOT}/backups" "${INSTALL_ROOT}/bin"

if [[ -n "${APP_SRC_DIR}" && -d "${APP_SRC_DIR}" ]]; then
  cp -a "${APP_SRC_DIR}/." "${INSTALL_ROOT}/app/"
fi

ensure_env_var() {
  local env_file="$1"
  local key="$2"
  local value="$3"
  if ! grep -qE "^${key}=" "${env_file}"; then
    if [[ -s "${env_file}" && -n "$(tail -c 1 "${env_file}")" ]]; then
      printf '\n' >>"${env_file}"
    fi
    printf '%s=%s\n' "${key}" "${value}" >>"${env_file}"
  fi
}

if [[ ! -f "${INSTALL_ROOT}/.env" ]]; then
  cat <<'EOF' >"${INSTALL_ROOT}/.env"
# VergeDocs Billing Server Environment (replace REPLACE_WITH_* placeholders before live traffic)
VERGEDOCS_BILLING_ENV=production
VERGEDOCS_BILLING_HOST=0.0.0.0
VERGEDOCS_BILLING_PORT=8088
VERGEDOCS_FULFILLMENTS_DB=/data/fulfillments.db
# Single runtime flip for /health, receipts, and license emails (update to approved legal entity post-LLC)
VERGEDOCS_LEGAL_ENTITY=VergeDocs
# Canonical path to mounted Ed25519 PKCS#8 signing key (pre-baked pubkey: J4n2gAMnM4kPvvvxsZolXL630i9tHytzFlJz9rlEQQM)
VERGEDOCS_SIGNING_KEY_PEM_FILE=/secrets/ed25519_private.pem
# Required for authenticated GET /health diagnostics (>= 32-byte random URL-safe token)
VERGEDOCS_ADMIN_TOKEN=REPLACE_WITH_ADMIN_TOKEN
# Stripe live API + webhook signing credentials (STRIPE_SECRET_KEY required in prod for line-item verification)
STRIPE_SECRET_KEY=REPLACE_WITH_STRIPE_SECRET_KEY
STRIPE_WEBHOOK_SECRET=REPLACE_WITH_STRIPE_WHSEC
STRIPE_TOLERANCE_SECONDS=300
# Optional strict Stripe Price/Product ID -> canonical SKU JSON overrides
# VERGEDOCS_STRIPE_PRICE_MAP_JSON={}
# VERGEDOCS_STRIPE_PRODUCT_MAP_JSON={}
# Gumroad Ping verification credentials
GUMROAD_SELLER_ID=REPLACE_WITH_GUMROAD_SELLER_ID
GUMROAD_WEBHOOK_SECRET=REPLACE_WITH_GUMROAD_SECRET
# Transactional license delivery mailer (resend | postmark | smtp; dry_run forbidden in production)
VERGEDOCS_MAIL_PROVIDER=resend
RESEND_API_KEY=REPLACE_WITH_RESEND_API_KEY
VERGEDOCS_MAIL_FROM=VergeDocs Billing <billing@vergedocs.com>
VERGEDOCS_MAIL_REPLY_TO=support@vergedocs.com
# Optional alternative mailer transports (uncomment if switching VERGEDOCS_MAIL_PROVIDER)
# POSTMARK_SERVER_TOKEN=REPLACE_WITH_POSTMARK_SERVER_TOKEN
# SMTP_HOST=
# SMTP_PORT=587
# SMTP_USERNAME=
# SMTP_PASSWORD=
# SMTP_USE_STARTTLS=1
# SMTP_USE_SSL=0
# VERGEDOCS_MAIL_API_ENDPOINT=
# VERGEDOCS_MAIL_TIMEOUT=15
# Production fail-closed safety guards (MUST remain 0 / unset in production)
VERGEDOCS_ALLOW_DRY_RUN=0
VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY=0
VERGEDOCS_DEBUG_RETURN_TOKEN=0
VERGEDOCS_ALLOW_GUMROAD_TEST=0
# VERGEDOCS_ACCEPTED_PUBLIC_KEYS=
EOF
else
  # Idempotently backfill any newly required keys without overwriting existing values
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_BILLING_ENV" "production"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_BILLING_HOST" "0.0.0.0"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_BILLING_PORT" "8088"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_FULFILLMENTS_DB" "/data/fulfillments.db"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_LEGAL_ENTITY" "VergeDocs"
  if ! grep -qE '^VERGEDOCS_SIGNING_(KEY_PEM_FILE|PRIVATE_KEY_FILE|PRIVATE_KEY)=' "${INSTALL_ROOT}/.env"; then
    ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_SIGNING_KEY_PEM_FILE" "/secrets/ed25519_private.pem"
  fi
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_ADMIN_TOKEN" "REPLACE_WITH_ADMIN_TOKEN"
  ensure_env_var "${INSTALL_ROOT}/.env" "STRIPE_SECRET_KEY" "REPLACE_WITH_STRIPE_SECRET_KEY"
  ensure_env_var "${INSTALL_ROOT}/.env" "STRIPE_WEBHOOK_SECRET" "REPLACE_WITH_STRIPE_WHSEC"
  ensure_env_var "${INSTALL_ROOT}/.env" "STRIPE_TOLERANCE_SECONDS" "300"
  ensure_env_var "${INSTALL_ROOT}/.env" "GUMROAD_SELLER_ID" "REPLACE_WITH_GUMROAD_SELLER_ID"
  ensure_env_var "${INSTALL_ROOT}/.env" "GUMROAD_WEBHOOK_SECRET" "REPLACE_WITH_GUMROAD_SECRET"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_MAIL_PROVIDER" "resend"
  ensure_env_var "${INSTALL_ROOT}/.env" "RESEND_API_KEY" "REPLACE_WITH_RESEND_API_KEY"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_MAIL_FROM" "VergeDocs Billing <billing@vergedocs.com>"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_MAIL_REPLY_TO" "support@vergedocs.com"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_ALLOW_DRY_RUN" "0"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_ALLOW_UNVERIFIED_SIGNING_KEY" "0"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_DEBUG_RETURN_TOKEN" "0"
  ensure_env_var "${INSTALL_ROOT}/.env" "VERGEDOCS_ALLOW_GUMROAD_TEST" "0"
fi
chmod 0600 "${INSTALL_ROOT}/.env"

if [[ ! -f "${INSTALL_ROOT}/secrets/backup.passphrase" ]]; then
  openssl rand -base64 48 >"${INSTALL_ROOT}/secrets/backup.passphrase"
fi
chmod 0600 "${INSTALL_ROOT}/secrets/backup.passphrase"

cat <<'EOF' >"${INSTALL_ROOT}/docker-compose.yml"
services:
  vergedocs-billing:
    build:
      context: ./app
      dockerfile: Dockerfile
    container_name: vergedocs-billing
    restart: unless-stopped
    ports:
      - "127.0.0.1:8088:8088"
    env_file:
      - .env
    volumes:
      - ./data:/data
      - ./secrets/ed25519_private.pem:/secrets/ed25519_private.pem:ro
    read_only: true
    cap_drop:
      - ALL
    security_opt:
      - no-new-privileges:true
    tmpfs:
      - /tmp:rw,noexec,nosuid,nodev,size=64m
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8088/healthz', timeout=3)"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 5s
EOF

echo "[7/7] Installing nightly encrypted SQLite / license-store backup cron..."
cat <<EOF >"${INSTALL_ROOT}/bin/backup-billing-db.sh"
#!/usr/bin/env bash
set -euo pipefail

DATA_DB="${INSTALL_ROOT}/data/fulfillments.db"
BACKUP_DIR="${INSTALL_ROOT}/backups"
PASSPHRASE_FILE="${INSTALL_ROOT}/secrets/backup.passphrase"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS}"

if [[ ! -f "\${DATA_DB}" ]]; then
  exit 0
fi

STAMP="\$(date -u +%Y%m%dT%H%M%SZ)"
TMP_SQLITE="\${BACKUP_DIR}/fulfillments-\${STAMP}.db"
OUT_ENC="\${BACKUP_DIR}/fulfillments-\${STAMP}.db.gz.enc"

sqlite3 "\${DATA_DB}" ".backup '\${TMP_SQLITE}'"
gzip -9c "\${TMP_SQLITE}" \
  | openssl enc -aes-256-cbc -pbkdf2 -iter 210000 -salt \
    -pass "file:\${PASSPHRASE_FILE}" -out "\${OUT_ENC}"
shred -u "\${TMP_SQLITE}" 2>/dev/null || rm -f "\${TMP_SQLITE}"
chmod 0600 "\${OUT_ENC}"

find "\${BACKUP_DIR}" -type f -name 'fulfillments-*.db.gz.enc' -mtime "+\${RETENTION_DAYS}" -delete
EOF
chmod 0750 "${INSTALL_ROOT}/bin/backup-billing-db.sh"

cat <<EOF >/etc/cron.d/vergedocs-billing-backup
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/sbin:/bin:/usr/sbin:/usr/bin
15 2 * * * root ${INSTALL_ROOT}/bin/backup-billing-db.sh >> /var/log/vergedocs-billing-backup.log 2>&1
EOF
chmod 0644 /etc/cron.d/vergedocs-billing-backup

if [[ -f "${INSTALL_ROOT}/app/Dockerfile" && -f "${INSTALL_ROOT}/secrets/ed25519_private.pem" ]] \
  && ! grep -qE '^[^#]*REPLACE_WITH_' "${INSTALL_ROOT}/.env"; then
  echo "Building and starting vergedocs-billing container..."
  docker compose -f "${INSTALL_ROOT}/docker-compose.yml" up -d --build
  for _ in $(seq 1 15); do
    if curl -fsS "http://127.0.0.1:8088/healthz" >/dev/null; then
      echo "Verified local billing health endpoint: http://127.0.0.1:8088/healthz"
      curl -fsS "http://127.0.0.1:8088/healthz"
      echo ""
      break
    fi
    sleep 1
  done
  if ! curl -fsS "http://127.0.0.1:8088/healthz" >/dev/null; then
    echo "ERROR: billing-server failed /healthz check after startup." >&2
    docker compose -f "${INSTALL_ROOT}/docker-compose.yml" logs --tail=50 >&2 || true
    exit 1
  fi
else
  echo "NOTE: Place billing-server/ files in ${INSTALL_ROOT}/app, mount Ed25519 private key in ${INSTALL_ROOT}/secrets/ed25519_private.pem, and replace all REPLACE_WITH_* placeholders in ${INSTALL_ROOT}/.env, then run:"
  echo "  docker compose -f ${INSTALL_ROOT}/docker-compose.yml up -d --build"
  echo "  curl -fsS http://127.0.0.1:8088/healthz"
fi

echo "VergeDocs clean-room billing VPS provisioning complete for ${BILLING_DOMAIN}."
