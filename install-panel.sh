#!/usr/bin/env bash
# NodeGuard panel installer for Ubuntu/Debian servers with systemd.
#
# Run from a checkout/copy of the nodeguard project directory:
#   sudo bash install-panel.sh [options]
#
# Options:
#   --public-url URL    Public base URL of the panel (e.g. https://panel.example.com).
#                       Used when generating agent install commands. When using a
#                       reverse proxy (Caddy/Nginx) with HTTPS, pass that URL here.
#   --host ADDRESS      Bind address for uvicorn (default 0.0.0.0; use 127.0.0.1 behind a proxy)
#   --port PORT         Bind port for uvicorn (default 8080)
#   --username NAME     Admin username (default admin)
#   --password PASS     Admin password (default: generated and printed once)
#   --reset-password    Reset the admin password even if the user already exists
#   --setup-token       Fresh install only: create no admin; issue a 15-minute setup token
#   --setup-ttl SEC     Validity of the setup token in seconds (60..3600, default 900)
#   --base-path PATH    Serve the panel only under this URL path (e.g. /my-secret-panel)
#                       for extra obscurity; every other path returns 404. Defaults to
#                       the existing value on re-install, or / (root) for a fresh install.
#   -h, --help          Show help

set -euo pipefail

PUBLIC_URL=""
BIND_HOST="0.0.0.0"
BIND_PORT="8080"
ADMIN_USER="admin"
ADMIN_PASS=""
RESET_PASSWORD="0"
SETUP_MODE="0"
SETUP_TTL="900"
BASE_PATH=""
BASE_PATH_SET="0"

APP_ROOT="/opt/nodeguard"
DATA_DIR="/var/lib/nodeguard"
CONFIG_DIR="/etc/nodeguard"
ENV_FILE="${CONFIG_DIR}/panel.env"
SERVICE_NAME="nodeguard-panel"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
RUN_USER="nodeguard"

usage() {
    sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
}

log() { echo "[nodeguard-install] $*"; }
fail() { echo "[nodeguard-install] ERROR: $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --public-url) [[ $# -ge 2 ]] || fail "--public-url needs a value"; PUBLIC_URL="$2"; shift 2 ;;
        --public-url=*) PUBLIC_URL="${1#*=}"; shift ;;
        --host) [[ $# -ge 2 ]] || fail "--host needs a value"; BIND_HOST="$2"; shift 2 ;;
        --host=*) BIND_HOST="${1#*=}"; shift ;;
        --port) [[ $# -ge 2 ]] || fail "--port needs a value"; BIND_PORT="$2"; shift 2 ;;
        --port=*) BIND_PORT="${1#*=}"; shift ;;
        --username) [[ $# -ge 2 ]] || fail "--username needs a value"; ADMIN_USER="$2"; shift 2 ;;
        --username=*) ADMIN_USER="${1#*=}"; shift ;;
        --password) [[ $# -ge 2 ]] || fail "--password needs a value"; ADMIN_PASS="$2"; shift 2 ;;
        --password=*) ADMIN_PASS="${1#*=}"; shift ;;
        --reset-password) RESET_PASSWORD="1"; shift ;;
        --setup-token) SETUP_MODE="1"; shift ;;
        --setup-ttl) [[ $# -ge 2 ]] || fail "--setup-ttl needs a value"; SETUP_TTL="$2"; shift 2 ;;
        --setup-ttl=*) SETUP_TTL="${1#*=}"; shift ;;
        --base-path) [[ $# -ge 2 ]] || fail "--base-path needs a value"; BASE_PATH="$2"; BASE_PATH_SET="1"; shift 2 ;;
        --base-path=*) BASE_PATH="${1#*=}"; BASE_PATH_SET="1"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) fail "unknown option: $1 (use --help)" ;;
    esac
done

normalize_base_path() {
    local raw="$1" out="" seg
    raw="${raw#"${raw%%[![:space:]]*}"}"
    raw="${raw%"${raw##*[![:space:]]}"}"
    [[ -z "$raw" || "$raw" == "/" ]] && return 0
    local -a parts=() clean=()
    local IFS='/'
    read -r -a parts <<< "$raw"
    for seg in "${parts[@]}"; do
        [[ -z "$seg" ]] && continue
        [[ "$seg" =~ ^[A-Za-z0-9][A-Za-z0-9._~-]{0,63}$ ]] || return 1
        clean+=("$seg")
    done
    ((${#clean[@]})) || return 0
    for seg in "${clean[@]}"; do out+="/${seg}"; done
    (( ${#out} <= 160 )) || return 1
    printf '%s' "$out"
}

[[ "$(id -u)" -eq 0 ]] || fail "must be run as root (sudo bash install-panel.sh ...)"
[[ "$BIND_PORT" =~ ^[0-9]+$ ]] && [[ "$BIND_PORT" -ge 1 && "$BIND_PORT" -le 65535 ]] || fail "invalid --port"
[[ "$SETUP_TTL" =~ ^[0-9]+$ ]] && [[ "$SETUP_TTL" -ge 60 && "$SETUP_TTL" -le 3600 ]] || fail "--setup-ttl must be between 60 and 3600 seconds"

# Keep the existing secret path on re-install unless --base-path was given.
if [[ "$BASE_PATH_SET" != "1" && -r "$ENV_FILE" ]]; then
    BASE_PATH="$(sed -n 's/^NODEGUARD_BASE_PATH=//p' "$ENV_FILE" | head -n1)"
fi
if ! NORMALIZED_BASE_PATH="$(normalize_base_path "$BASE_PATH")"; then
    fail "invalid --base-path: use URL-safe segments separated by / (letters, digits, . _ ~ -), e.g. /my-secret-panel"
fi
BASE_PATH="$NORMALIZED_BASE_PATH"
if [[ "$SETUP_MODE" == "1" && ( -n "$ADMIN_PASS" || "$RESET_PASSWORD" == "1" ) ]]; then
    fail "--setup-token cannot be combined with --password or --reset-password"
fi
if [[ -n "$PUBLIC_URL" ]]; then
    PUBLIC_URL="${PUBLIC_URL%/}"
    case "$PUBLIC_URL" in
        http://*|https://*) ;;
        *) fail "--public-url must start with http:// or https://" ;;
    esac
    if [[ -n "$BASE_PATH" ]]; then
        case "$PUBLIC_URL" in
            *"$BASE_PATH") ;;
            *) PUBLIC_URL="${PUBLIC_URL}${BASE_PATH}" ;;
        esac
    fi
fi
if [[ -n "$ADMIN_PASS" && ${#ADMIN_PASS} -lt 8 ]]; then
    fail "--password must be at least 8 characters"
fi

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[[ -f "${SRC_DIR}/panel/app/main.py" ]] || fail "panel source not found next to this script (${SRC_DIR}/panel/app/main.py). Run install-panel.sh from the nodeguard project directory."
[[ -f "${SRC_DIR}/agent/agent.py" ]] || fail "agent source not found (${SRC_DIR}/agent/agent.py)"
[[ -f "${SRC_DIR}/nodeguard" ]] || fail "nodeguard CLI source not found (${SRC_DIR}/nodeguard)"
for bin in curl systemctl; do
    command -v "$bin" >/dev/null 2>&1 || fail "'$bin' is required but not installed"
done

# --- Python 3.9+ and venv -------------------------------------------------- #
PY="$(command -v python3 || true)"
[[ -n "$PY" ]] || fail "python3 not found; install Python 3.9+ (Ubuntu 22.04+/Debian 12 recommended)"
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
    || fail "Python 3.9+ is required (found $("$PY" -c 'import platform; print(platform.python_version())')). On Ubuntu 20.04 install a newer Python or upgrade to Ubuntu 22.04+."

ensure_venv() {
    "$PY" -m venv --help >/dev/null 2>&1 || return 1
    rm -rf /tmp/nodeguard-venv-probe
    "$PY" -m venv /tmp/nodeguard-venv-probe >/dev/null 2>&1 || return 1
    rm -rf /tmp/nodeguard-venv-probe
    return 0
}
if ! ensure_venv; then
    log "python3-venv is missing; trying to install it via apt-get ..."
    if command -v apt-get >/dev/null 2>&1; then
        DEBIAN_FRONTEND=noninteractive apt-get update -y >/dev/null 2>&1 || true
        DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv python3-pip >/dev/null 2>&1 || true
    fi
    ensure_venv || fail "python3 venv support is required (apt-get install -y python3-venv)"
fi
log "using Python $("$PY" -c 'import platform; print(platform.python_version())') (${PY})"

# --- service user ---------------------------------------------------------- #
if ! id -u "$RUN_USER" >/dev/null 2>&1; then
    NOLOGIN="$(command -v nologin || echo /usr/sbin/nologin)"
    useradd --system --home-dir "$DATA_DIR" --shell "$NOLOGIN" "$RUN_USER" >/dev/null 2>&1 \
        || fail "could not create system user ${RUN_USER}"
    log "created system user ${RUN_USER}"
fi

# --- copy application files ------------------------------------------------ #
log "installing application files to ${APP_ROOT} ..."
install -d -m 755 "$APP_ROOT" "$APP_ROOT/agent"
rm -rf "${APP_ROOT}/panel/app" "${APP_ROOT}/panel/static"
install -d -m 755 "$APP_ROOT/panel"
cp -R "${SRC_DIR}/panel/app" "${APP_ROOT}/panel/app"
cp -R "${SRC_DIR}/panel/static" "${APP_ROOT}/panel/static"
cp -f "${SRC_DIR}/panel/requirements.txt" "${APP_ROOT}/panel/requirements.txt"
cp -f "${SRC_DIR}/agent/agent.py" "${APP_ROOT}/agent/agent.py"
cp -f "${SRC_DIR}/agent/install-agent.sh" "${APP_ROOT}/agent/install-agent.sh"
chmod 755 "${APP_ROOT}/agent/agent.py" "${APP_ROOT}/agent/install-agent.sh"
find "${APP_ROOT}/panel/app" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true

# --- virtualenv + dependencies -------------------------------------------- #
VENV="${APP_ROOT}/venv"
if [[ ! -x "${VENV}/bin/python" ]]; then
    log "creating virtualenv at ${VENV} ..."
    "$PY" -m venv "$VENV" || fail "could not create virtualenv"
fi
log "installing Python dependencies (fastapi, uvicorn) ..."
if ! "${VENV}/bin/python" -m pip install --disable-pip-version-check --no-input -q -r "${APP_ROOT}/panel/requirements.txt"; then
    fail "pip install failed (check network/package index; you can set PIP_INDEX_URL and re-run)"
fi

# --- data directory + environment file ------------------------------------ #
install -d -m 750 -o "$RUN_USER" -g "$RUN_USER" "$DATA_DIR"
install -d -m 755 "$CONFIG_DIR"
cat > "$ENV_FILE" <<EOF
NODEGUARD_DATA_DIR=${DATA_DIR}
NODEGUARD_HOST=${BIND_HOST}
NODEGUARD_PORT=${BIND_PORT}
NODEGUARD_BASE_PATH=${BASE_PATH}
PYTHONUNBUFFERED=1
PYTHONDONTWRITEBYTECODE=1
EOF
chmod 640 "$ENV_FILE"

# --- public URL (stored before setup so the issued token can print it) ---- #
if [[ -n "$PUBLIC_URL" ]]; then
    (cd "${APP_ROOT}/panel" && "${VENV}/bin/python" - "$DATA_DIR" "$PUBLIC_URL" <<'PYEOF'
import sys
from app import db, store
db.set_data_dir(sys.argv[1])
db.init_db()
store.set_setting("public_url", sys.argv[2])
PYEOF
    ) || log "warning: could not store public_url setting"
fi

# --- admin account: password bootstrap or one-time setup token ------------ #
SETUP_TOKEN=""
SETUP_EXPIRES_AT=""
SETUP_TOKEN_URL=""
GENERATED_PASSWORD=""
BOOT_STATE=""
if [[ "$SETUP_MODE" == "1" ]]; then
    log "initialising database and issuing a one-time setup token ..."
    BOOT_OUT="$(cd "${APP_ROOT}/panel" && "${VENV}/bin/python" -m app.bootstrap --data-dir "$DATA_DIR" --issue-setup-token --setup-ttl "$SETUP_TTL")" \
        || fail "database bootstrap failed"
    BOOT_FIRST="$(printf '%s\n' "$BOOT_OUT" | head -n1)"
    if [[ "$BOOT_FIRST" == "USERS_EXIST" ]]; then
        BOOT_STATE="USERS_EXIST"
        rm -f /root/nodeguard-setup-token.txt
        log "an admin user already exists; setup token is not needed (existing credentials kept)"
    elif [[ "$BOOT_FIRST" == SETUP_TOKEN\ * ]]; then
        BOOT_STATE="SETUP_ISSUED"
        SETUP_TOKEN="$(printf '%s\n' "$BOOT_OUT" | sed -n 's/^SETUP_TOKEN //p' | head -n1)"
        SETUP_EXPIRES_AT="$(printf '%s\n' "$BOOT_OUT" | sed -n 's/^SETUP_EXPIRES_AT //p' | head -n1)"
        SETUP_TOKEN_URL="$(printf '%s\n' "$BOOT_OUT" | sed -n 's/^SETUP_URL //p' | head -n1)"
        [[ -n "$SETUP_TOKEN" && "$SETUP_EXPIRES_AT" =~ ^[0-9]+$ ]] || fail "could not parse the issued setup token"
        SETUP_EXPIRES_HUMAN="$(date -u -d "@${SETUP_EXPIRES_AT}" '+%Y-%m-%d %H:%M:%S UTC' 2>/dev/null || echo "$SETUP_EXPIRES_AT")"
        ( umask 077; {
            echo "NodeGuard first-run setup token (single use, expires ${SETUP_EXPIRES_HUMAN})"
            echo "URL: ${SETUP_TOKEN_URL:-${PUBLIC_URL:-not set}}"
            echo "Token: ${SETUP_TOKEN}"
            echo "Expires-At: ${SETUP_EXPIRES_AT}"
            echo "Open the panel URL, enter this token and choose the admin password (password-only login)."
            echo "If it expires, run on the server: sudo nodeguard-setup-token"
        } > /root/nodeguard-setup-token.txt )
        chmod 600 /root/nodeguard-setup-token.txt
    else
        fail "unexpected bootstrap output: ${BOOT_FIRST}"
    fi
else
    log "initialising database and admin user ..."
    BOOT_ARGS=(--data-dir "$DATA_DIR" --username "$ADMIN_USER")
    [[ -n "$ADMIN_PASS" ]] && BOOT_ARGS+=(--password "$ADMIN_PASS")
    [[ "$RESET_PASSWORD" == "1" ]] && BOOT_ARGS+=(--reset-password)
    BOOT_OUT="$(cd "${APP_ROOT}/panel" && "${VENV}/bin/python" -m app.bootstrap "${BOOT_ARGS[@]}")" \
        || fail "database bootstrap failed"
    GENERATED_PASSWORD="$(printf '%s\n' "$BOOT_OUT" | sed -n 's/^PASSWORD //p' | head -n1)"
    BOOT_STATE="$(printf '%s\n' "$BOOT_OUT" | head -n1)"
    # A password admin means first-run setup is not needed; drop any stale token file.
    rm -f /root/nodeguard-setup-token.txt
fi
chown -R "${RUN_USER}:${RUN_USER}" "$DATA_DIR"
chmod 750 "$DATA_DIR"

if [[ -n "$GENERATED_PASSWORD" ]]; then
    ( umask 077; printf '%s\n' "$GENERATED_PASSWORD" > /root/nodeguard-admin-password.txt )
    chmod 600 /root/nodeguard-admin-password.txt
fi

# --- helper: issue a fresh 15-minute setup token on demand ---------------- #
install -d -m 755 /usr/local/bin
cat > /usr/local/bin/nodeguard-setup-token <<'TOKENEOF'
#!/usr/bin/env bash
# Issue a fresh single-use NodeGuard first-run setup token (default 15 minutes).
# Usage: sudo nodeguard-setup-token [--ttl SECONDS]     (SECONDS: 60..3600)
set -euo pipefail

APP_ROOT="/opt/nodeguard"
DATA_DIR="/var/lib/nodeguard"
VENV="${APP_ROOT}/venv"
ENV_FILE="/etc/nodeguard/panel.env"
SERVICE_FILE="/etc/systemd/system/nodeguard-panel.service"
TOKEN_FILE="/root/nodeguard-setup-token.txt"
TTL="900"

usage() { echo "Usage: sudo nodeguard-setup-token [--ttl SECONDS]   (60..3600, default 900)"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --ttl) [[ $# -ge 2 ]] || { echo "--ttl needs a value" >&2; exit 2; }; TTL="$2"; shift 2 ;;
        --ttl=*) TTL="${1#*=}"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

[[ "$TTL" =~ ^[0-9]+$ ]] && [[ "$TTL" -ge 60 && "$TTL" -le 3600 ]] \
    || { echo "--ttl must be between 60 and 3600 seconds" >&2; exit 2; }
[[ "$(id -u)" -eq 0 ]] || { echo "run as root: sudo nodeguard-setup-token" >&2; exit 1; }
[[ -x "${VENV}/bin/python" ]] || { echo "NodeGuard panel is not installed at ${APP_ROOT}" >&2; exit 1; }

if [[ -f "$ENV_FILE" ]]; then
    ENV_DATA_DIR="$(sed -n 's/^NODEGUARD_DATA_DIR=//p' "$ENV_FILE" | head -n1)"
    [[ -n "$ENV_DATA_DIR" ]] && DATA_DIR="$ENV_DATA_DIR"
fi

RUN_USER="$(sed -n 's/^User=//p' "$SERVICE_FILE" 2>/dev/null | head -n1 || true)"
RUN_USER="${RUN_USER:-nodeguard}"
BOOT=(python -m app.bootstrap --data-dir "$DATA_DIR" --issue-setup-token --setup-ttl "$TTL")
if [[ "$RUN_USER" != "root" ]] && id -u "$RUN_USER" >/dev/null 2>&1; then
    if command -v runuser >/dev/null 2>&1; then
        OUT="$(cd "${APP_ROOT}/panel" && runuser -u "$RUN_USER" -- env PYTHONDONTWRITEBYTECODE=1 "${VENV}/bin/python" "${BOOT[@]:1}")" \
            || { echo "could not issue setup token" >&2; exit 1; }
    else
        OUT="$(cd "${APP_ROOT}/panel" && su -s /bin/sh "$RUN_USER" -c "PYTHONDONTWRITEBYTECODE=1 '${VENV}/bin/python' -m app.bootstrap --data-dir '${DATA_DIR}' --issue-setup-token --setup-ttl '${TTL}'")" \
            || { echo "could not issue setup token" >&2; exit 1; }
    fi
else
    OUT="$(cd "${APP_ROOT}/panel" && env PYTHONDONTWRITEBYTECODE=1 "${VENV}/bin/python" -m app.bootstrap --data-dir "$DATA_DIR" --issue-setup-token --setup-ttl "$TTL")" \
        || { echo "could not issue setup token" >&2; exit 1; }
fi

FIRST="$(printf '%s\n' "$OUT" | head -n1)"
if [[ "$FIRST" == "USERS_EXIST" ]]; then
    echo "The panel already has an admin user; a setup token is not needed."
    echo "Log in at the panel URL with the existing password (username is not required)."
    echo "You can change the password after logging in (Settings -> Change password)."
    exit 0
fi
TOKEN="$(printf '%s\n' "$OUT" | sed -n 's/^SETUP_TOKEN //p' | head -n1)"
EXPIRES="$(printf '%s\n' "$OUT" | sed -n 's/^SETUP_EXPIRES_AT //p' | head -n1)"
URL="$(printf '%s\n' "$OUT" | sed -n 's/^SETUP_URL //p' | head -n1)"
[[ -n "$TOKEN" && "$EXPIRES" =~ ^[0-9]+$ ]] || { echo "unexpected bootstrap output: ${FIRST}" >&2; exit 1; }
EXPIRES_HUMAN="$(date -u -d "@${EXPIRES}" '+%Y-%m-%d %H:%M:%S UTC' 2>/dev/null || echo "$EXPIRES")"

( umask 077; {
    echo "NodeGuard first-run setup token (single use, expires ${EXPIRES_HUMAN})"
    echo "URL: ${URL:-not set}"
    echo "Token: ${TOKEN}"
    echo "Expires-At: ${EXPIRES}"
    echo "Open the panel URL, enter this token and choose the admin password (username is not required)."
    echo "If it expires, run again: sudo nodeguard-setup-token"
} > "$TOKEN_FILE" )
chmod 600 "$TOKEN_FILE"

echo "Setup token issued (single use, expires in ${TTL} seconds, at ${EXPIRES_HUMAN})."
echo "  URL:    ${URL:-not set}"
echo "  Token:  ${TOKEN}"
echo "  Saved:  ${TOKEN_FILE} (root only)"
echo "Open the panel URL, enter the token and choose the admin password (password-only login)."
echo "The token is invalidated automatically once the admin account is created."
TOKENEOF
chmod 755 /usr/local/bin/nodeguard-setup-token

# --- command-line updater: nodeguard update / status / version ------------ #
log "installing the nodeguard CLI to /usr/local/bin/nodeguard ..."
install -m 755 "${SRC_DIR}/nodeguard" /usr/local/bin/nodeguard

# --- systemd service ------------------------------------------------------- #
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=NodeGuard Panel
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${RUN_USER}
Group=${RUN_USER}
WorkingDirectory=${APP_ROOT}/panel
EnvironmentFile=${ENV_FILE}
ExecStart=${VENV}/bin/python -m uvicorn app.main:app --host \${NODEGUARD_HOST} --port \${NODEGUARD_PORT} --proxy-headers --forwarded-allow-ips=* --no-server-header
Restart=always
RestartSec=3
TimeoutStopSec=15
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
EOF
chmod 644 "$SERVICE_FILE"

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service" >/dev/null 2>&1 || true
systemctl restart "${SERVICE_NAME}.service"

# --- health check ---------------------------------------------------------- #
# Probe an address uvicorn actually listens on (a specific --host like a LAN
# IP would not answer on 127.0.0.1).
HEALTH_HOST="$BIND_HOST"
case "$HEALTH_HOST" in
    ""|"0.0.0.0"|"::"|"[::]") HEALTH_HOST="127.0.0.1" ;;
    "::1") HEALTH_HOST="[::1]" ;;
    *:*)
        [[ "$HEALTH_HOST" == \[* ]] || HEALTH_HOST="[${HEALTH_HOST}]" ;;
esac
HEALTH_URL="http://${HEALTH_HOST}:${BIND_PORT}${BASE_PATH}/"
HTTP_CODE=""
for _ in $(seq 1 30); do
    sleep 0.5
    HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "$HEALTH_URL" || true)"
    [[ "$HTTP_CODE" == "200" ]] && break
done
if [[ "$HTTP_CODE" != "200" ]]; then
    echo "----- journalctl -u ${SERVICE_NAME} (last 40 lines) -----" >&2
    journalctl -u "${SERVICE_NAME}.service" -n 40 --no-pager >&2 || true
    fail "panel did not become healthy on port ${BIND_PORT} (last HTTP status: ${HTTP_CODE:-none})"
fi

# --- summary --------------------------------------------------------------- #
if [[ -n "$PUBLIC_URL" ]]; then
    DISPLAY_URL="$PUBLIC_URL"
else
    HOST_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
    DISPLAY_URL="http://${HOST_IP:-<server-ip>}:${BIND_PORT}${BASE_PATH}"
fi
if [[ "$BIND_HOST" == "127.0.0.1" && -z "$PUBLIC_URL" ]]; then
    DISPLAY_URL="http://127.0.0.1:${BIND_PORT}${BASE_PATH} (bind address is 127.0.0.1; use a reverse proxy or re-run with --host 0.0.0.0)"
fi

echo
echo "============================================================"
echo " NodeGuard panel installed successfully"
echo "============================================================"
echo " URL:      ${DISPLAY_URL}"
echo " Base:     ${BASE_PATH:-/}"
if [[ -n "$GENERATED_PASSWORD" ]]; then
    echo " Username: ${ADMIN_USER}"
    echo " Password: ${GENERATED_PASSWORD}"
    echo "           (also saved to /root/nodeguard-admin-password.txt)"
elif [[ "$BOOT_STATE" == USER_EXISTS* ]]; then
    echo " Username: ${ADMIN_USER}"
    echo " Password: unchanged (admin user already existed; use --reset-password to change it)"
fi
if [[ -n "$SETUP_TOKEN" ]]; then
    SETUP_EXPIRES_HUMAN="$(date -u -d "@${SETUP_EXPIRES_AT}" '+%Y-%m-%d %H:%M:%S UTC' 2>/dev/null || echo "$SETUP_EXPIRES_AT")"
    echo " Setup:    first-run token required to create the admin account"
    echo " Token:    ${SETUP_TOKEN}"
    echo " Expires:  ${SETUP_EXPIRES_HUMAN} (${SETUP_TTL} seconds from now, single use)"
    echo " Saved:    /root/nodeguard-setup-token.txt (root only)"
    echo "           Open the URL, enter this token, then choose the admin password (no username needed)."
    echo "           The token is invalidated automatically once the admin account is created."
    echo " New token: sudo nodeguard-setup-token   (if it expires before you finish)"
elif [[ "$BOOT_STATE" == "USERS_EXIST" ]]; then
    echo " Setup:    an admin user already exists; no setup token was issued"
    echo "           Log in with the existing admin credentials (password unchanged)."
fi
echo " Bind:     ${BIND_HOST}:${BIND_PORT}"
echo " Service:  systemctl status ${SERVICE_NAME}  |  journalctl -u ${SERVICE_NAME} -f"
echo " Manage:   sudo nodeguard status  |  sudo nodeguard update"
echo " Data:     ${DATA_DIR}"
echo
echo " Next: open the panel, go to 'Servers' -> 'Add server', and run the"
echo " generated one-line install command on each node server (as root)."
if [[ "$BIND_HOST" == "0.0.0.0" ]]; then
    echo " If the panel is reachable from the internet, open TCP port ${BIND_PORT} in the"
    echo " firewall (e.g. 'ufw allow ${BIND_PORT}/tcp') or put it behind Caddy/Nginx with HTTPS."
fi
echo "============================================================"
