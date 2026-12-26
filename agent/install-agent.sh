#!/usr/bin/env bash
# NodeGuard agent installer (run on each server that hosts PasarGuard/Rebecca nodes).
#
# Usage:
#   curl -fsSL <PANEL_URL>/install.sh | bash -s -- --panel <PANEL_URL> --token <ENROLL_TOKEN> [--insecure]
#
# The panel serves this file at /install.sh and the agent source at /agent.py.
# Requirements on the target: Linux with systemd, Python >= 3.8, curl. Root access.

set -euo pipefail

PANEL_URL=""
TOKEN=""
INSECURE="0"

AGENT_DIR="/opt/nodeguard-agent"
CONFIG_DIR="/etc/nodeguard-agent"
CONFIG_FILE="${CONFIG_DIR}/config.json"
STATE_DIR="/var/lib/nodeguard-agent"
SERVICE_NAME="nodeguard-agent"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

usage() {
    cat <<'EOF'
NodeGuard agent installer

Options:
  --panel <url>     Panel base URL (e.g. https://panel.example.com)   [required]
  --token <token>   One-time enrollment token from the panel         [required]
  --insecure        Do not verify the panel's TLS certificate (self-signed panels)
  -h, --help        Show this help

Example:
  curl -fsSL http://1.2.3.4:8080/install.sh | bash -s -- --panel http://1.2.3.4:8080 --token TOKEN
EOF
}

log() { echo "[nodeguard-install] $*"; }
fail() { echo "[nodeguard-install] ERROR: $*" >&2; exit 1; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --panel)
            [[ $# -ge 2 ]] || fail "--panel needs a value"
            PANEL_URL="$2"; shift 2 ;;
        --panel=*)
            PANEL_URL="${1#*=}"; shift ;;
        --token)
            [[ $# -ge 2 ]] || fail "--token needs a value"
            TOKEN="$2"; shift 2 ;;
        --token=*)
            TOKEN="${1#*=}"; shift ;;
        --insecure)
            INSECURE="1"; shift ;;
        -h|--help)
            usage; exit 0 ;;
        *)
            fail "unknown option: $1 (use --help)" ;;
    esac
done

[[ "$(id -u)" -eq 0 ]] || fail "must be run as root (use sudo or run as root)"
[[ -n "$PANEL_URL" ]] || fail "--panel is required"
[[ -n "$TOKEN" ]] || fail "--token is required"
PANEL_URL="${PANEL_URL%/}"
case "$PANEL_URL" in
    http://*|https://*) ;;
    *) fail "--panel must start with http:// or https://" ;;
esac

for bin in curl systemctl; do
    command -v "$bin" >/dev/null 2>&1 || fail "'$bin' is required but not installed"
done

# --- Python 3.8+ ----------------------------------------------------------- #
PY="$(command -v python3 || true)"
py_ok() {
    [[ -n "$PY" ]] || return 1
    "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1
}
if ! py_ok; then
    log "python3 >= 3.8 not found; trying to install it via apt-get..."
    if command -v apt-get >/dev/null 2>&1; then
        DEBIAN_FRONTEND=noninteractive apt-get update -y >/dev/null 2>&1 || true
        DEBIAN_FRONTEND=noninteractive apt-get install -y python3 >/dev/null 2>&1 || true
        PY="$(command -v python3 || true)"
    fi
    py_ok || fail "python3 >= 3.8 is required; install it (apt-get install -y python3) and run again"
fi
log "using Python: $PY ($("$PY" -c 'import platform; print(platform.python_version())'))"

# --- download agent.py ----------------------------------------------------- #
CURL_OPTS=(-fsSL --connect-timeout 15 --max-time 60 --retry 2)
if [[ "$INSECURE" == "1" ]]; then
    CURL_OPTS+=(-k)
    log "TLS certificate verification is disabled (--insecure)"
fi

install -d -m 755 "$AGENT_DIR"
install -d -m 700 "$CONFIG_DIR"
install -d -m 700 "$STATE_DIR"

TMP_FILE="${AGENT_DIR}/agent.py.new"
log "downloading agent source from ${PANEL_URL}/agent.py ..."
curl "${CURL_OPTS[@]}" "${PANEL_URL}/agent.py" -o "$TMP_FILE" \
    || fail "could not download ${PANEL_URL}/agent.py (check the panel URL / firewall / --insecure)"
if ! grep -q 'AGENT_VERSION' "$TMP_FILE" || ! grep -q 'class Agent' "$TMP_FILE"; then
    rm -f "$TMP_FILE"
    fail "downloaded agent.py is invalid; is --panel pointing to a NodeGuard panel?"
fi
if ! "$PY" -m py_compile "$TMP_FILE" >/dev/null 2>&1; then
    rm -f "$TMP_FILE"
    fail "downloaded agent.py failed the syntax check (Python version too old?)"
fi
rm -rf "${AGENT_DIR}/__pycache__"
chmod 755 "$TMP_FILE"
mv -f "$TMP_FILE" "${AGENT_DIR}/agent.py"
AGENT_VERSION="$(grep -m1 '^AGENT_VERSION' "${AGENT_DIR}/agent.py" | cut -d'"' -f2 || true)"
log "agent ${AGENT_VERSION:-?} installed at ${AGENT_DIR}/agent.py"

# --- write config.json (0600) ---------------------------------------------- #
# Keep existing agent_token when re-running with the same enrollment token;
# otherwise start fresh so the new token is exchanged on first start.
"$PY" - "$CONFIG_FILE" "$PANEL_URL" "$TOKEN" "$INSECURE" <<'PYEOF'
import json
import os
import sys

path, panel, token, insecure = sys.argv[1], sys.argv[2].rstrip("/"), sys.argv[3], sys.argv[4] == "1"
data = {}
if os.path.exists(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)
        if isinstance(loaded, dict):
            data = loaded
    except Exception:
        data = {}

same_enrollment = data.get("token") == token and bool(data.get("agent_token"))
if not same_enrollment:
    data.pop("agent_token", None)
    data.pop("server_id", None)
data["panel_url"] = panel
data["token"] = token
data["insecure"] = insecure
data.setdefault("push_interval", 5)

fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=2)
    fh.write("\n")
os.chmod(path, 0o600)
PYEOF
log "configuration written to ${CONFIG_FILE}"

# --- register with the panel ----------------------------------------------- #
log "registering this server with the panel ..."
REGISTERED=0
for attempt in 1 2 3; do
    if "$PY" "${AGENT_DIR}/agent.py" --config "$CONFIG_FILE" --state-dir "$STATE_DIR" --register-only; then
        REGISTERED=1
        break
    fi
    log "registration attempt ${attempt} failed; retrying in 4s ..."
    sleep 4
done
if [[ "$REGISTERED" != "1" ]]; then
    fail "could not register with the panel. The enrollment token may be expired/used or the panel is unreachable. Generate a new token in the panel and run the command again."
fi

# --- systemd service ------------------------------------------------------- #
cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=NodeGuard Agent
Documentation=${PANEL_URL}
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
User=root
Environment=PYTHONUNBUFFERED=1
ExecStart=${PY} -u ${AGENT_DIR}/agent.py --config ${CONFIG_FILE} --state-dir ${STATE_DIR}
Restart=always
RestartSec=5
TimeoutStopSec=15
KillSignal=SIGTERM

[Install]
WantedBy=multi-user.target
EOF
chmod 644 "$SERVICE_FILE"

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}.service" >/dev/null 2>&1 || true
systemctl restart "${SERVICE_NAME}.service"

# --- verify ---------------------------------------------------------------- #
ACTIVE="0"
for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 1
    if systemctl is-active --quiet "${SERVICE_NAME}.service"; then
        ACTIVE="1"
        break
    fi
done

if [[ "$ACTIVE" != "1" ]]; then
    echo "----- journalctl -u ${SERVICE_NAME} (last 40 lines) -----" >&2
    journalctl -u "${SERVICE_NAME}.service" -n 40 --no-pager >&2 || true
    fail "service ${SERVICE_NAME} did not become active"
fi

log "service ${SERVICE_NAME} is active."
log "Done. Refresh the panel: this server should now be online and its nodes discovered within a few seconds."
log "Logs: journalctl -u ${SERVICE_NAME} -f"
