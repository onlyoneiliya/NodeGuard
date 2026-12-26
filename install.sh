#!/usr/bin/env bash
# NodeGuard — interactive installer for Ubuntu/Debian servers with systemd.
#
# One-line install from GitHub (asks the questions below in your terminal):
#   curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/Node-Manager/main/install.sh | sudo bash
#
# Or from a local checkout / downloaded copy:
#   sudo bash install.sh
#
# What it does:
#   1. asks for the panel port (default 8080)
#   2. asks for a secret URL path for the panel (e.g. /ng-a1b2c3d4e5f6) so that
#      everything outside that path returns 404 (default: generated randomly)
#   3. asks between plain HTTP (server IP + port + path) or a domain with
#      automatic HTTPS (Caddy + Let's Encrypt); the path is kept in both modes
#   4. installs the panel with a single-use first-run setup token valid for
#      15 minutes; the admin password is chosen in the browser (login uses only the password)
#   5. in domain mode, verifies DNS, installs Caddy and waits for the certificate
#
# Options:
#   --port PORT          Panel port, 1..65535 (default 8080)
#   --panel-path PATH    Secret URL path for the panel, e.g. /my-secret-panel
#                        (default: existing path on re-install, otherwise random;
#                        use "/" to serve the panel at the root)
#   --http              Plain HTTP mode: panel on http://SERVER-IP:PORT/PATH (no domain)
#   --domain DOMAIN      Domain mode: HTTPS via Caddy; DOMAIN must point to this server
#   --email EMAIL        Optional contact email for the Let's Encrypt account
#   --ttl SECONDS        Setup token lifetime, 60..3600 (default 900 = 15 minutes)
#   --public-url URL     Override the stored public URL of the panel
#   --skip-dns-check     Continue even if DOMAIN does not resolve to this server
#   --repo-slug OWNER/REPO  GitHub repository to download (default onlyoneiliya/Node-Manager)
#   --ref REF            GitHub branch or tag to download (default main)
#   --source-dir DIR     Install from an existing local nodeguard source directory
#   --archive FILE       Install from a local .tar.gz source archive
#   --non-interactive    Never prompt; use flags/defaults (port 8080, HTTP if no --domain)
#   --dry-run            Run checks and print the plan only; change nothing
#   -h, --help           Show this help

set -euo pipefail

DEFAULT_PORT="8080"
DEFAULT_TTL="900"
DEFAULT_REPO_SLUG="onlyoneiliya/Node-Manager"
DEFAULT_REPO_REF="main"

PORT=""
PANEL_PATH=""           # canonical "" (root) or "/seg(/seg)*"; secret prefix for the panel
PANEL_PATH_SET="0"
MODE=""                 # http | domain
DOMAIN=""
EMAIL=""
SETUP_TTL="$DEFAULT_TTL"
PUBLIC_URL_OVERRIDE=""
SKIP_DNS_CHECK="0"
REPO_SLUG="${NODEGUARD_REPO:-$DEFAULT_REPO_SLUG}"
REPO_REF="${NODEGUARD_REF:-$DEFAULT_REPO_REF}"
SOURCE_DIR=""
ARCHIVE=""
INTERACTIVE="1"
DRY_RUN="0"

TMP_DIR=""
PANEL_INSTALLED="0"
SCRIPT_DIR=""
CADDYFILE="/etc/caddy/Caddyfile"
CADDY_BEGIN="# BEGIN NODEGUARD MANAGED BLOCK"
CADDY_END="# END NODEGUARD MANAGED BLOCK"
TOKEN_FILE="/root/nodeguard-setup-token.txt"

DOMAIN_RE='^[a-z0-9]([a-z0-9-]{0,60}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,60}[a-z0-9])?)+$'
EMAIL_RE='^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$'
IPV4_RE='^[0-9]{1,3}(\.[0-9]{1,3}){3}$'

usage() {
    cat <<'EOF'
NodeGuard installer (Ubuntu/Debian, systemd)

Usage:
  curl -fsSL https://raw.githubusercontent.com/onlyoneiliya/Node-Manager/main/install.sh | sudo bash
  sudo bash install.sh [options]

Options:
  --port PORT             Panel port, 1..65535 (default 8080)
  --panel-path PATH       Secret URL path, e.g. /my-secret-panel (default: existing
                          path on re-install, otherwise a random path; "/" = root)
  --http                  Plain HTTP mode on http://SERVER-IP:PORT/PATH (no domain)
  --domain DOMAIN         Domain + automatic HTTPS via Caddy/Let's Encrypt
  --email EMAIL           Optional Let's Encrypt contact email (domain mode)
  --ttl SECONDS           Setup token lifetime 60..3600 (default 900 = 15 min)
  --public-url URL        Override the panel's stored public URL
  --skip-dns-check        Continue even if the domain does not resolve here
  --repo-slug OWNER/REPO  GitHub repo to download (default onlyoneiliya/Node-Manager)
  --ref REF               Branch or tag to download (default main)
  --source-dir DIR        Use a local nodeguard source directory
  --archive FILE          Use a local .tar.gz source archive
  --non-interactive       No prompts; defaults: port 8080, HTTP, 15-min token,
                          random secret path (or the existing path on re-install)
  --dry-run               Check and print the plan only; change nothing
  -h, --help              Show this help

Interactive questions: panel port, secret panel path, HTTP or domain (+SSL), and
the domain name when domain mode is selected. Every URL outside the secret path
returns 404. In domain mode ports 80/443 must be free (or served by Caddy) and
the domain's DNS A record must point to this server.
EOF
}

log()  { echo "[nodeguard] $*"; }
step() { echo; echo "==> $*"; }
fail() { echo "[nodeguard] خطا: $*" >&2; exit 1; }

cleanup_and_report() {
    local rc=$?
    if [[ -n "${TMP_DIR:-}" && -d "${TMP_DIR}" ]]; then
        rm -rf -- "${TMP_DIR}" || true
    fi
    if [[ "$rc" -ne 0 && "${PANEL_INSTALLED:-0}" == "1" ]]; then
        echo >&2
        echo "[nodeguard] پنل نصب شده و سرویس nodeguard-panel در حال اجراست، اما مراحل تکمیلی" >&2
        echo "[nodeguard] (Caddy/SSL یا تنظیمات شبکه) کامل نشد؛ جزئیات خطا بالاتر آمده است." >&2
        if [[ -f "$TOKEN_FILE" ]]; then
            echo "[nodeguard] توکن راه‌اندازی صادرشده تا پایان اعتبار (${SETUP_TTL} ثانیه از زمان صدور) معتبر است:" >&2
            sed -n 's/^Token: /  Token: /p' "$TOKEN_FILE" >&2 || true
            echo "[nodeguard] برای گرفتن توکن تازه: sudo nodeguard-setup-token" >&2
        fi
    fi
}
trap cleanup_and_report EXIT

# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #

while [[ $# -gt 0 ]]; do
    case "$1" in
        --port) [[ $# -ge 2 ]] || fail "--port needs a value"; PORT="$2"; shift 2 ;;
        --port=*) PORT="${1#*=}"; shift ;;
        --panel-path) [[ $# -ge 2 ]] || fail "--panel-path needs a value"; PANEL_PATH="$2"; PANEL_PATH_SET="1"; shift 2 ;;
        --panel-path=*) PANEL_PATH="${1#*=}"; PANEL_PATH_SET="1"; shift ;;
        --http) [[ -z "$MODE" || "$MODE" == "http" ]] || fail "--http cannot be combined with --domain"; MODE="http"; shift ;;
        --domain) [[ $# -ge 2 ]] || fail "--domain needs a value"; [[ -z "$MODE" || "$MODE" == "domain" ]] || fail "--domain cannot be combined with --http"; MODE="domain"; DOMAIN="$2"; shift 2 ;;
        --domain=*) [[ -z "$MODE" || "$MODE" == "domain" ]] || fail "--domain cannot be combined with --http"; MODE="domain"; DOMAIN="${1#*=}"; shift ;;
        --email) [[ $# -ge 2 ]] || fail "--email needs a value"; EMAIL="$2"; shift 2 ;;
        --email=*) EMAIL="${1#*=}"; shift ;;
        --ttl) [[ $# -ge 2 ]] || fail "--ttl needs a value"; SETUP_TTL="$2"; shift 2 ;;
        --ttl=*) SETUP_TTL="${1#*=}"; shift ;;
        --public-url) [[ $# -ge 2 ]] || fail "--public-url needs a value"; PUBLIC_URL_OVERRIDE="$2"; shift 2 ;;
        --public-url=*) PUBLIC_URL_OVERRIDE="${1#*=}"; shift ;;
        --skip-dns-check) SKIP_DNS_CHECK="1"; shift ;;
        --repo-slug) [[ $# -ge 2 ]] || fail "--repo-slug needs a value"; REPO_SLUG="$2"; shift 2 ;;
        --repo-slug=*) REPO_SLUG="${1#*=}"; shift ;;
        --ref) [[ $# -ge 2 ]] || fail "--ref needs a value"; REPO_REF="$2"; shift 2 ;;
        --ref=*) REPO_REF="${1#*=}"; shift ;;
        --source-dir) [[ $# -ge 2 ]] || fail "--source-dir needs a value"; SOURCE_DIR="$2"; shift 2 ;;
        --source-dir=*) SOURCE_DIR="${1#*=}"; shift ;;
        --archive) [[ $# -ge 2 ]] || fail "--archive needs a value"; ARCHIVE="$2"; shift 2 ;;
        --archive=*) ARCHIVE="${1#*=}"; shift ;;
        --non-interactive) INTERACTIVE="0"; shift ;;
        --dry-run) DRY_RUN="1"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) fail "گزینه ناشناخته: $1 (برای راهنما --help را اجرا کنید)" ;;
    esac
done

if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

# --------------------------------------------------------------------------- #
# Panel path helpers (secret URL prefix, mirroring panel/app/basepath.py)
# --------------------------------------------------------------------------- #

normalize_panel_path() {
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

new_random_panel_path() {
    local raw=""
    if [[ -r /dev/urandom ]]; then
        raw="$(head -c 8 /dev/urandom 2>/dev/null | od -An -tx1 | tr -d ' \n' || true)"
    fi
    if [[ ! "$raw" =~ ^[0-9a-f]{16}$ ]]; then
        raw="$(printf '%s-%s' "$(date +%s)" "$$" | sha256sum 2>/dev/null | cut -c1-16 || true)"
    fi
    if [[ ! "$raw" =~ ^[0-9a-f]{16}$ ]]; then
        raw="$(date +%s%N 2>/dev/null | tr -cd '0-9' | cut -c1-16 || true)"
    fi
    printf '/ng-%s' "$raw"
}

existing_panel_path() {
    local envf="/etc/nodeguard/panel.env"
    if [[ -r "$envf" ]]; then
        sed -n 's/^NODEGUARD_BASE_PATH=//p' "$envf" | head -n1
    fi
}

join_public_url() {
    local base="$1" p="$2"
    base="${base%/}"
    if [[ -n "$p" ]]; then
        case "$base" in
            *"$p") ;;
            *) base="${base}${p}" ;;
        esac
    fi
    printf '%s' "$base"
}

if [[ "$PANEL_PATH_SET" == "1" ]]; then
    if ! NORMALIZED_PANEL_PATH="$(normalize_panel_path "$PANEL_PATH")"; then
        fail "مسیر پنل نامعتبر است: ${PANEL_PATH} (فقط حروف انگلیسی، عدد و . _ ~ - و جداکننده /؛ مثال: /my-secret-panel)"
    fi
    PANEL_PATH="$NORMALIZED_PANEL_PATH"
fi

# Default secret path: keep the existing installation's path on re-install,
# otherwise generate a random one (unless the user passed --panel-path).
DEFAULT_PANEL_PATH=""
if [[ -f /etc/nodeguard/panel.env ]] && grep -q '^NODEGUARD_BASE_PATH=' /etc/nodeguard/panel.env; then
    # Re-install: keep the existing secret path (even if it was explicitly "/").
    DEFAULT_PANEL_PATH="$(normalize_panel_path "$(existing_panel_path)" 2>/dev/null || true)"
else
    # Fresh install (or an older install without a path key): random secret path.
    DEFAULT_PANEL_PATH="$(new_random_panel_path)"
fi

if [[ -n "$PORT" ]]; then
    [[ "$PORT" =~ ^[0-9]+$ ]] && (( PORT >= 1 && PORT <= 65535 )) || fail "شماره پورت نامعتبر است: ${PORT} (باید بین 1 تا 65535 باشد)"
fi
[[ "$SETUP_TTL" =~ ^[0-9]+$ ]] && (( SETUP_TTL >= 60 && SETUP_TTL <= 3600 )) || fail "مدت اعتبار توکن (--ttl) باید بین 60 تا 3600 ثانیه باشد"
if [[ -n "$EMAIL" && ! "$EMAIL" =~ $EMAIL_RE ]]; then
    fail "ایمیل نامعتبر است: ${EMAIL}"
fi
if [[ -n "$PUBLIC_URL_OVERRIDE" ]]; then
    PUBLIC_URL_OVERRIDE="${PUBLIC_URL_OVERRIDE%/}"
    case "$PUBLIC_URL_OVERRIDE" in
        http://*|https://*) ;;
        *) fail "--public-url باید با http:// یا https:// شروع شود" ;;
    esac
fi
if [[ -n "$DOMAIN" ]]; then
    DOMAIN="${DOMAIN#http://}"; DOMAIN="${DOMAIN#https://}"; DOMAIN="${DOMAIN%%/*}"; DOMAIN="${DOMAIN%.}"
    DOMAIN="$(printf '%s' "$DOMAIN" | tr '[:upper:]' '[:lower:]')"
    [[ "$DOMAIN" =~ $DOMAIN_RE && ${#DOMAIN} -le 253 ]] || fail "دامنه نامعتبر است: ${DOMAIN} (مثال: panel.example.com)"
fi
if [[ -n "$SOURCE_DIR" && -n "$ARCHIVE" ]]; then
    fail "--source-dir و --archive را نمی‌توان هم‌زمان استفاده کرد"
fi

# --------------------------------------------------------------------------- #
# Small helpers: listeners, prompts, DNS
# --------------------------------------------------------------------------- #

listeners_on_port() {
    local port="$1"
    if command -v ss >/dev/null 2>&1; then
        ss -H -ltnp 2>/dev/null | awk -v p="$port" '{ n = split($4, a, ":"); if (a[n] == p) print $0 }' || true
    elif command -v netstat >/dev/null 2>&1; then
        netstat -ltnp 2>/dev/null | awk -v p="$port" '{ n = split($4, a, ":"); if (a[n] == p) print $0 }' || true
    fi
}

listener_desc() {
    local lines="$1"
    printf '%s\n' "$lines" | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -n1
}

panel_service_port() {
    local envf="/etc/nodeguard/panel.env"
    if [[ -r "$envf" ]]; then
        sed -n 's/^NODEGUARD_PORT=//p' "$envf" | head -n1
    fi
}

# Returns 0 (and prints nothing) when the port is usable, 1 with the process
# name on stdout when another service occupies it. The panel's own currently
# installed service is allowed (install-panel.sh restarts it on that port).
port_conflict_reason() {
    local port="$1" lines desc own_port
    lines="$(listeners_on_port "$port")"
    [[ -n "$lines" ]] || return 0
    own_port="$(panel_service_port || true)"
    if [[ -n "$own_port" && "$own_port" == "$port" ]] && systemctl is-active --quiet nodeguard-panel.service 2>/dev/null; then
        return 0
    fi
    desc="$(listener_desc "$lines")"
    printf '%s' "${desc:-unknown process}"
    return 1
}

ask() {
    local prompt="$1" default="${2:-}" answer=""
    printf '%s' "$prompt" > /dev/tty
    if ! IFS= read -r answer < /dev/tty; then
        echo > /dev/tty || true
        return 1
    fi
    if [[ -z "$answer" && -n "$default" ]]; then
        answer="$default"
    fi
    printf '%s' "$answer"
}

prompt_port() {
    local answer reason try
    for try in 1 2 3 4 5 6 7 8 9 10; do
        answer="$(ask "۱) پورت پنل را وارد کنید (1 تا 65535) [پیش‌فرض ${DEFAULT_PORT}]: " "$DEFAULT_PORT")" || fail "ورودی لغو شد."
        if ! [[ "$answer" =~ ^[0-9]+$ ]] || (( answer < 1 || answer > 65535 )); then
            echo "   پورت نامعتبر است؛ عددی بین 1 تا 65535 وارد کنید."
            continue
        fi
        if ! reason="$(port_conflict_reason "$answer")"; then
            echo "   پورت ${answer} در حال حاضر اشغال است (${reason}). پورت دیگری انتخاب کنید."
            continue
        fi
        PORT="$answer"
        return 0
    done
    fail "پورت معتبری انتخاب نشد."
}

prompt_panel_path() {
    local answer shown try
    shown="${DEFAULT_PANEL_PATH:-/}"
    for try in 1 2 3 4 5; do
        answer="$(ask "۲) مسیر مخفی پنل را وارد کنید (مثلاً /my-secret-panel؛ همه آدرس‌های بیرون آن 404 می‌شوند) [پیش‌فرض ${shown}]: " "$DEFAULT_PANEL_PATH")" || fail "ورودی لغو شد."
        if NORMALIZED_PANEL_PATH="$(normalize_panel_path "$answer")"; then
            PANEL_PATH="$NORMALIZED_PANEL_PATH"
            return 0
        fi
        echo "   مسیر «${answer}» نامعتبر است؛ فقط حروف انگلیسی، عدد و . _ ~ - و جداکننده / (حداکثر ۱۶۰ کاراکتر). برای ریشه / را وارد کنید."
    done
    fail "مسیر معتبری وارد نشد."
}

prompt_mode() {
    local answer try
    for try in 1 2 3 4 5; do
        cat > /dev/tty <<'EOF'

۳) پنل را چگونه در دسترس قرار دهم؟
   1) HTTP مستقیم روی IP سرور (بدون دامنه و بدون SSL)
   2) دامنه + HTTPS خودکار (Caddy + Let's Encrypt)
EOF
        answer="$(ask "انتخاب شما [1/2، پیش‌فرض 1]: " "1")" || fail "ورودی لغو شد."
        case "$answer" in
            1|http|HTTP|h|H) MODE="http"; return 0 ;;
            2|https|HTTPS|ssl|SSL|domain|DOMAIN|d|D) MODE="domain"; return 0 ;;
            *) echo "   لطفاً 1 (HTTP) یا 2 (دامنه + HTTPS) وارد کنید." ;;
        esac
    done
    fail "حالت انتخاب‌شده نامعتبر است."
}

normalize_domain() {
    local d="$1"
    d="${d#http://}"; d="${d#https://}"; d="${d%%/*}"; d="${d%.}"
    printf '%s' "$d" | tr '[:upper:]' '[:lower:]'
}

prompt_domain() {
    local answer try
    for try in 1 2 3 4 5; do
        answer="$(ask "دامنه پنل را وارد کنید (مثلاً panel.example.com): " "")" || fail "ورودی لغو شد."
        answer="$(normalize_domain "$answer")"
        if [[ "$answer" =~ $DOMAIN_RE && ${#answer} -le 253 ]]; then
            DOMAIN="$answer"
            return 0
        fi
        echo "   دامنه «${answer}» معتبر نیست؛ یک دامنه کامل مثل panel.example.com وارد کنید (بدون http:// و بدون مسیر)."
    done
    fail "دامنه معتبری وارد نشد."
}

prompt_email() {
    local answer
    answer="$(ask "ایمیل برای Let's Encrypt (اختیاری، Enter = بدون ایمیل): " "")" || fail "ورودی لغو شد."
    if [[ -z "$answer" ]]; then
        EMAIL=""
    elif [[ "$answer" =~ $EMAIL_RE ]]; then
        EMAIL="$answer"
    else
        echo "   ایمیل نامعتبر بود؛ بدون ایمیل ادامه داده می‌شود."
        EMAIL=""
    fi
}

detect_public_ip() {
    local ip url
    for url in https://api.ipify.org https://ifconfig.me/ip https://icanhazip.com; do
        ip="$(curl -fsS --max-time 6 "$url" 2>/dev/null | tr -d '[:space:]' || true)"
        if [[ "$ip" =~ $IPV4_RE ]]; then
            printf '%s' "$ip"
            return 0
        fi
    done
    return 1
}

resolve_a() {
    local domain="$1" out=""
    if command -v getent >/dev/null 2>&1; then
        out="$(getent ahostsv4 "$domain" 2>/dev/null | awk '{print $1}' | sort -u || true)"
    fi
    if [[ -z "$out" ]] && command -v python3 >/dev/null 2>&1; then
        out="$(python3 - "$domain" <<'PY' 2>/dev/null || true
import socket, sys
try:
    infos = socket.getaddrinfo(sys.argv[1], None, socket.AF_INET)
except OSError:
    raise SystemExit(0)
for ip in sorted({i[4][0] for i in infos}):
    print(ip)
PY
)"
    fi
    printf '%s' "$out"
}

# --------------------------------------------------------------------------- #
# Interactive questions (port -> secret path -> HTTP/domain -> domain + email)
# --------------------------------------------------------------------------- #

echo "============================================================"
echo " نصب NodeGuard | پنل مدیریت نودهای PasarGuard / Rebecca"
echo "============================================================"

NEED_PROMPTS="0"
if [[ -z "$PORT" || "$PANEL_PATH_SET" != "1" || -z "$MODE" ]]; then
    NEED_PROMPTS="1"
fi
if [[ "$INTERACTIVE" == "1" && "$NEED_PROMPTS" == "1" ]]; then
    if ! ( : < /dev/tty && : > /dev/tty ) 2>/dev/null; then
        fail "ترمینال تعاملی (tty) در دسترس نیست. گزینه‌ها را مستقیم بدهید؛ مثلاً: --port 8080 --http (یا --domain panel.example.com) --non-interactive"
    fi
fi

if [[ "$INTERACTIVE" == "1" ]]; then
    if [[ -z "$PORT" ]]; then
        prompt_port
    fi
    if [[ "$PANEL_PATH_SET" != "1" ]]; then
        prompt_panel_path
    fi
    if [[ -z "$MODE" ]]; then
        prompt_mode
        if [[ "$MODE" == "domain" ]]; then
            prompt_domain
            prompt_email
        fi
    fi
else
    [[ -n "$PORT" ]] || PORT="$DEFAULT_PORT"
    if [[ "$PANEL_PATH_SET" != "1" ]]; then
        PANEL_PATH="$DEFAULT_PANEL_PATH"
    fi
    [[ -n "$MODE" ]] || MODE="http"
fi

if [[ "$MODE" == "domain" && -z "$DOMAIN" ]]; then
    if [[ "$INTERACTIVE" == "1" ]]; then
        prompt_domain
    else
        fail "برای حالت دامنه باید دامنه را بدهید: --domain panel.example.com"
    fi
fi

# --------------------------------------------------------------------------- #
# Derive settings
# --------------------------------------------------------------------------- #

SERVER_PUBLIC_IP="$(detect_public_ip || true)"
if [[ -z "$SERVER_PUBLIC_IP" ]]; then
    SERVER_PUBLIC_IP="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
fi

if [[ "$MODE" == "domain" ]]; then
    PANEL_BIND="127.0.0.1"
    PANEL_PUBLIC_URL="$(join_public_url "${PUBLIC_URL_OVERRIDE:-https://${DOMAIN}}" "$PANEL_PATH")"
    DISPLAY_URL="${PANEL_PUBLIC_URL}"
else
    PANEL_BIND="0.0.0.0"
    if [[ -n "$PUBLIC_URL_OVERRIDE" ]]; then
        PANEL_PUBLIC_URL="$(join_public_url "$PUBLIC_URL_OVERRIDE" "$PANEL_PATH")"
        DISPLAY_URL="$PANEL_PUBLIC_URL"
    else
        [[ -n "$SERVER_PUBLIC_IP" ]] || fail "IP عمومی سرور تشخیص داده نشد؛ آدرس عمومی پنل را دستی بدهید: --public-url http://IP:${PORT}${PANEL_PATH}"
        PANEL_PUBLIC_URL="http://${SERVER_PUBLIC_IP}:${PORT}${PANEL_PATH}"
        DISPLAY_URL="$PANEL_PUBLIC_URL"
    fi
fi

echo
log "پورت پنل: ${PORT}"
log "مسیر مخفی پنل: ${PANEL_PATH:-/ (root)}"
if [[ "$MODE" == "domain" ]]; then
    log "حالت دسترسی: دامنه + HTTPS خودکار (${DOMAIN})"
else
    log "حالت دسترسی: HTTP مستقیم (${DISPLAY_URL})"
fi

# --------------------------------------------------------------------------- #
# Preflight checks (read-only, before any change to the system)
# --------------------------------------------------------------------------- #

step "بررسی‌های پیش از نصب ..."

PORT_REASON=""
if ! PORT_REASON="$(port_conflict_reason "$PORT")"; then
    fail "پورت ${PORT} در حال حاضر توسط سرویس دیگری اشغال شده است (${PORT_REASON}). پورت آزاد دیگری با --port انتخاب کنید یا حالت HTTP/دامنه را بررسی کنید. هیچ تغییری روی سیستم انجام نشد."
fi
log "بررسی پورت ${PORT}: آزاد است یا متعلق به پنل فعلی NodeGuard است."

check_domain_ports() {
    local p lines desc
    for p in 80 443; do
        lines="$(listeners_on_port "$p")"
        if [[ -n "$lines" ]]; then
            if printf '%s\n' "$lines" | grep -q '"caddy"'; then
                log "پورت ${p} در اختیار Caddy است (پیکربندی Caddy به‌روزرسانی می‌شود)."
            else
                desc="$(listener_desc "$lines")"
                fail "پورت ${p} در حال حاضر توسط سرویس دیگری اشغال شده است${desc:+ (${desc})}. برای حالت دامنه + HTTPS، پورت‌های 80 و 443 باید آزاد باشند یا در اختیار Caddy باشند. هیچ سرویس موجودی تغییر داده نشد؛ یا پورت اشغال‌شده را آزاد/جابه‌جا کنید یا نصب را در حالت HTTP انجام دهید."
            fi
        else
            log "بررسی پورت ${p}: آزاد است."
        fi
    done
}

check_dns() {
    local domain="$1" ips ip match=0 local_ips
    ips="$(resolve_a "$domain")"
    if [[ -z "$ips" ]]; then
        if [[ "$SKIP_DNS_CHECK" == "1" ]]; then
            log "هشدار: دامنه ${domain} در DNS پیدا نشد (با --skip-dns-check ادامه داده می‌شود)."
            return 0
        fi
        fail "دامنه ${domain} در DNS پیدا نشد. یک رکورد A از دامنه به IP این سرور (${SERVER_PUBLIC_IP:-IP سرور}) بسازید، تا انتشار DNS صبر کنید و دوباره اجرا کنید (یا با --skip-dns-check ادامه دهید). هیچ تغییری روی سیستم انجام نشد."
    fi
    local_ips="$(printf '%s\n%s\n' "$SERVER_PUBLIC_IP" "$(hostname -I 2>/dev/null || true)" | tr ' ' '\n' | sed '/^$/d' | sort -u)"
    while IFS= read -r ip; do
        [[ -z "$ip" ]] && continue
        if printf '%s\n' "$local_ips" | grep -qxF "$ip"; then
            match=1
            break
        fi
    done <<< "$ips"
    if [[ "$match" != "1" ]]; then
        local found
        found="$(printf '%s' "$ips" | tr '\n' ' ')"
        if [[ "$SKIP_DNS_CHECK" == "1" ]]; then
            log "هشدار: دامنه ${domain} به این سرور اشاره نمی‌کند (DNS: ${found})؛ با --skip-dns-check ادامه داده می‌شود."
            return 0
        fi
        fail "دامنه ${domain} به این سرور اشاره نمی‌کند. IP این سرور: ${SERVER_PUBLIC_IP:-نامشخص} | رکوردهای DNS دامنه: ${found}. رکورد A دامنه را به IP این سرور تنظیم کنید (اگر پشت Cloudflare است پروکسی نارنجی را خاموش کنید تا Let's Encrypt بتواند دامنه را تأیید کند) و دوباره اجرا کنید؛ یا با --skip-dns-check ادامه دهید. هیچ تغییری روی سیستم انجام نشد."
    fi
    log "DNS تأیید شد: ${domain} -> $(printf '%s' "$ips" | tr '\n' ' ')"
}

if [[ "$MODE" == "domain" ]]; then
    check_domain_ports
    check_dns "$DOMAIN"
fi

if [[ -n "$ARCHIVE" && ! -f "$ARCHIVE" ]]; then
    fail "فایل آرشیو پیدا نشد: ${ARCHIVE}"
fi
if [[ -n "$SOURCE_DIR" && ! -f "${SOURCE_DIR}/panel/app/main.py" ]]; then
    fail "سورس NodeGuard در ${SOURCE_DIR} پیدا نشد (panel/app/main.py موجود نیست)."
fi

describe_source() {
    if [[ -n "$ARCHIVE" ]]; then
        printf 'آرشیو محلی: %s' "$ARCHIVE"
    elif [[ -n "$SOURCE_DIR" ]]; then
        printf 'پوشه محلی: %s' "$SOURCE_DIR"
    elif [[ -n "$SCRIPT_DIR" && -f "${SCRIPT_DIR}/panel/app/main.py" && -f "${SCRIPT_DIR}/install-panel.sh" ]]; then
        printf 'پوشه محلی: %s' "$SCRIPT_DIR"
    else
        printf 'GitHub %s@%s (https://codeload.github.com/%s/tar.gz/%s)' "$REPO_SLUG" "$REPO_REF" "$REPO_SLUG" "$REPO_REF"
    fi
}

if [[ "$DRY_RUN" == "1" ]]; then
    echo
    echo "============================================================"
    echo " NodeGuard install plan (dry-run — هیچ تغییری اعمال نشد)"
    echo "============================================================"
    echo " Port:        ${PORT}"
    echo " Panel path:  ${PANEL_PATH:-/ (root; all other paths return 404)}"
    if [[ "$MODE" == "domain" ]]; then
        echo " Mode:        domain + automatic HTTPS (Caddy + Let's Encrypt)"
        echo " Domain:      ${DOMAIN}"
        echo " Panel bind:  127.0.0.1:${PORT} behind Caddy on ports 80/443"
    else
        echo " Mode:        plain HTTP (no domain, no SSL)"
        echo " Panel bind:  0.0.0.0:${PORT}"
    fi
    echo " Public URL:  ${DISPLAY_URL}"
    echo " Setup token: single use, valid ${SETUP_TTL} seconds ($(awk -v t="$SETUP_TTL" 'BEGIN { printf "%g", t / 60 }') min)"
    echo " Source:      $(describe_source)"
    echo " Steps:"
    echo "   1) install panel to /opt/nodeguard + systemd service nodeguard-panel"
    echo "   2) issue a one-time setup token (saved to ${TOKEN_FILE}, root only)"
    if [[ "$MODE" == "domain" ]]; then
        echo "   3) install Caddy if needed; manage the ${DOMAIN} site block in ${CADDYFILE} (only ${PANEL_PATH:-/} is proxied, everything else returns 404)"
        echo "   4) obtain the HTTPS certificate and verify https://${DOMAIN}${PANEL_PATH}/"
    else
        echo "   3) remove any previous NodeGuard Caddy domain block (if present)"
        echo "   4) allow TCP ${PORT} in ufw if ufw is active"
    fi
    echo "============================================================"
    exit 0
fi

[[ "$(id -u)" -eq 0 ]] || fail "برای نصب واقعی باید اسکریپت را با sudo یا کاربر root اجرا کنید (برای نمایش برنامه: --dry-run)."

# --------------------------------------------------------------------------- #
# Source acquisition
# --------------------------------------------------------------------------- #

if ! command -v curl >/dev/null 2>&1 || ! command -v tar >/dev/null 2>&1; then
    if command -v apt-get >/dev/null 2>&1; then
        log "نصب پیش‌نیازهای پایه (curl, tar, ca-certificates) ..."
        apt-get update -qq >/dev/null 2>&1 || true
        apt-get install -y -qq curl tar ca-certificates >/dev/null 2>&1 || true
    fi
fi
command -v curl >/dev/null 2>&1 || fail "ابزار curl نصب نیست (apt-get install -y curl)"
command -v tar >/dev/null 2>&1 || fail "ابزار tar نصب نیست (apt-get install -y tar)"

step "آماده‌سازی سورس NodeGuard ..."
if [[ -n "$ARCHIVE" ]]; then
    TMP_DIR="$(mktemp -d /tmp/nodeguard-install.XXXXXX)"
    mkdir -p "${TMP_DIR}/src"
    tar -xzf "$ARCHIVE" -C "${TMP_DIR}/src" --strip-components=1 || fail "استخراج آرشیو ناموفق بود: ${ARCHIVE}"
    SRC_DIR="${TMP_DIR}/src"
elif [[ -n "$SOURCE_DIR" ]]; then
    SRC_DIR="$(cd "$SOURCE_DIR" && pwd)"
elif [[ -n "$SCRIPT_DIR" && -f "${SCRIPT_DIR}/panel/app/main.py" && -f "${SCRIPT_DIR}/install-panel.sh" ]]; then
    SRC_DIR="$SCRIPT_DIR"
else
    if [[ "$REPO_SLUG" != */* || -z "${REPO_SLUG%%/*}" || -z "${REPO_SLUG#*/}" ]]; then
        fail "نام مخزن GitHub نامعتبر است: ${REPO_SLUG} (قالب درست: OWNER/REPO). با --repo-slug OWNER/REPO مخزن واقعی را بدهید یا از --source-dir استفاده کنید."
    fi
    TMP_DIR="$(mktemp -d /tmp/nodeguard-install.XXXXXX)"
    mkdir -p "${TMP_DIR}/src"
    DOWNLOAD_OK="0"
    for url in \
        "https://codeload.github.com/${REPO_SLUG}/tar.gz/${REPO_REF}" \
        "https://github.com/${REPO_SLUG}/archive/refs/heads/${REPO_REF}.tar.gz" \
        "https://github.com/${REPO_SLUG}/archive/refs/tags/${REPO_REF}.tar.gz"; do
        log "دریافت سورس از ${url} ..."
        if curl -fsSL --retry 2 --connect-timeout 15 --max-time 180 -o "${TMP_DIR}/src.tar.gz" "$url" 2>/dev/null; then
            DOWNLOAD_OK="1"
            break
        fi
    done
    [[ "$DOWNLOAD_OK" == "1" ]] || fail "دریافت سورس از GitHub ناموفق بود (${REPO_SLUG}@${REPO_REF}). اتصال شبکه و آدرس مخزن را بررسی کنید."
    tar -xzf "${TMP_DIR}/src.tar.gz" -C "${TMP_DIR}/src" --strip-components=1 || fail "استخراج سورس دانلودشده ناموفق بود."
    SRC_DIR="${TMP_DIR}/src"
fi
[[ -f "${SRC_DIR}/panel/app/main.py" && -f "${SRC_DIR}/install-panel.sh" ]] || fail "سورس کامل NodeGuard در ${SRC_DIR} پیدا نشد."
log "سورس آماده است: ${SRC_DIR}"

# --------------------------------------------------------------------------- #
# Install the panel (issues the one-time setup token)
# --------------------------------------------------------------------------- #

step "نصب پنل NodeGuard (پورت ${PORT}) ..."
PANEL_ARGS=(--host "$PANEL_BIND" --port "$PORT" --public-url "$PANEL_PUBLIC_URL" --base-path "$PANEL_PATH" --setup-token --setup-ttl "$SETUP_TTL")
if ! bash "${SRC_DIR}/install-panel.sh" "${PANEL_ARGS[@]}"; then
    fail "نصب پنل ناموفق بود (خروجی بالا را ببینید)."
fi
PANEL_INSTALLED="1"

# --------------------------------------------------------------------------- #
# Caddy (domain mode) or cleanup of previous managed block (HTTP mode)
# --------------------------------------------------------------------------- #

caddy_validate_and_reload() {
    if ! caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1; then
        caddy validate --config "$CADDYFILE" --adapter caddyfile || true
        return 1
    fi
    systemctl enable caddy >/dev/null 2>&1 || true
    if systemctl is-active --quiet caddy; then
        systemctl reload caddy || return 1
    else
        systemctl start caddy || return 1
    fi
    return 0
}

ensure_caddy() {
    if command -v caddy >/dev/null 2>&1; then
        log "Caddy از قبل نصب است: $(caddy version 2>/dev/null | head -n1 || true)"
        return 0
    fi
    command -v apt-get >/dev/null 2>&1 || fail "برای حالت دامنه، apt-get لازم است (Ubuntu/Debian)."
    step "نصب Caddy از مخزن رسمی ..."
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq || fail "apt-get update ناموفق بود."
    apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https curl gnupg ca-certificates \
        || fail "نصب پیش‌نیازهای مخزن Caddy ناموفق بود."
    install -d -m 755 /usr/share/keyrings
    curl -fsSL 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg \
        || fail "دریافت کلید GPG مخزن Caddy ناموفق بود."
    chmod 644 /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -fsSL 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        -o /etc/apt/sources.list.d/caddy-stable.list \
        || fail "دریافت آدرس مخزن Caddy ناموفق بود."
    chmod 644 /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq || fail "به‌روزرسانی فهرست بسته‌های مخزن Caddy ناموفق بود."
    apt-get install -y -qq caddy || fail "نصب بسته Caddy ناموفق بود."
    command -v caddy >/dev/null 2>&1 || fail "Caddy نصب شد اما دستور caddy پیدا نشد."
    log "Caddy نصب شد: $(caddy version 2>/dev/null | head -n1 || true)"
}

# The Ubuntu/Debian Caddy package ships a default `:80 { root * /usr/share/caddy;
# file_server }` site that serves Caddy's welcome page on direct IP requests.
# Drop it only when the Caddyfile holds nothing but that stock block; any custom
# site configuration is preserved untouched.
strip_stock_caddy_default() {
    awk '
        { raw[NR] = $0; line = $0; sub(/#.*/, "", line); gsub(/^[[:space:]]+|[[:space:]]+$/, "", line) }
        line != "" { n++; content[n] = line }
        END {
            if (n == 4 && content[1] == ":80 {" && content[2] == "root * /usr/share/caddy" && content[3] == "file_server" && content[4] == "}") exit 0
            for (i = 1; i <= NR; i++) print raw[i]
        }
    ' "$1"
}

write_caddy_block() {
    local domain="$1" email="$2" upstream="$3" panel_path="${4:-}" tmp
    install -d -m 755 /etc/caddy
    [[ -f "$CADDYFILE" ]] || : > "$CADDYFILE"
    if [[ ! -f /var/backups/nodeguard-caddyfile.orig ]]; then
        install -d -m 700 /var/backups
        cp -a "$CADDYFILE" /var/backups/nodeguard-caddyfile.orig
    fi
    tmp="$(mktemp /tmp/nodeguard-caddyfile.XXXXXX)"
    awk -v b="$CADDY_BEGIN" -v e="$CADDY_END" '
        $0 == b { skip = 1; next }
        $0 == e { skip = 0; next }
        !skip { print }
    ' "$CADDYFILE" > "$tmp"
    local stripped other_sites=0
    stripped="$(mktemp /tmp/nodeguard-caddyfile.XXXXXX)"
    strip_stock_caddy_default "$tmp" > "$stripped"
    mv "$stripped" "$tmp"
    if grep -qE '^[[:space:]]*[^#[:space:]]' "$tmp"; then
        other_sites=1
    fi
    {
        printf '\n%s\n' "$CADDY_BEGIN"
        printf '%s {\n' "$domain"
        printf '\tencode zstd gzip\n'
        if [[ -n "$email" ]]; then
            printf '\ttls %s\n' "$email"
        fi
        if [[ -n "$panel_path" ]]; then
            # Only the secret panel path reaches NodeGuard; every other URL on
            # the domain gets a plain 404 straight from Caddy.
            printf '\thandle %s* {\n' "$panel_path"
            printf '\t\treverse_proxy %s\n' "$upstream"
            printf '\t}\n'
            printf '\thandle {\n'
            printf '\t\trespond "Not Found" 404\n'
            printf '\t}\n'
        else
            printf '\treverse_proxy %s\n' "$upstream"
        fi
        printf '}\n'
        if [[ "$other_sites" == "0" ]]; then
            # No user-defined sites: also answer plain HTTP requests for the IP
            # address or unknown hosts with a bare 404 (instead of Caddy's
            # welcome page or an HTTPS redirect that cannot present a cert).
            printf ':80 {\n\trespond "Not Found" 404\n}\n'
        fi
        printf '%s\n' "$CADDY_END"
    } >> "$tmp"
    cp -a "$CADDYFILE" "${CADDYFILE}.nodeguard-prev" 2>/dev/null || true
    cat "$tmp" > "$CADDYFILE"
    rm -f "$tmp"
    if ! caddy_validate_and_reload; then
        cp -a "${CADDYFILE}.nodeguard-prev" "$CADDYFILE" 2>/dev/null || true
        caddy_validate_and_reload >/dev/null 2>&1 || true
        rm -f "${CADDYFILE}.nodeguard-prev"
        fail "پیکربندی Caddy نامعتبر بود؛ فایل قبلی Caddyfile بازگردانی شد."
    fi
    rm -f "${CADDYFILE}.nodeguard-prev"
    log "پیکربندی Caddy برای ${domain} نوشته و بارگذاری شد (پورت 80/443)."
}

remove_caddy_block_if_present() {
    [[ -f "$CADDYFILE" ]] || return 0
    grep -qF "$CADDY_BEGIN" "$CADDYFILE" || return 0
    if ! command -v caddy >/dev/null 2>&1; then
        log "هشدار: بلوک قبلی NodeGuard در ${CADDYFILE} هست اما Caddy نصب نیست؛ دستی حذف کنید."
        return 0
    fi
    local tmp
    tmp="$(mktemp /tmp/nodeguard-caddyfile.XXXXXX)"
    awk -v b="$CADDY_BEGIN" -v e="$CADDY_END" '
        $0 == b { skip = 1; next }
        $0 == e { skip = 0; next }
        !skip { print }
    ' "$CADDYFILE" > "$tmp"
    if ! grep -vqE '^[[:space:]]*(#.*)?$' "$tmp"; then
        printf '# NodeGuard managed block removed (HTTP mode).\n' > "$tmp"
    fi
    cp -a "$CADDYFILE" "${CADDYFILE}.nodeguard-prev" 2>/dev/null || true
    cat "$tmp" > "$CADDYFILE"
    rm -f "$tmp"
    if ! caddy_validate_and_reload; then
        cp -a "${CADDYFILE}.nodeguard-prev" "$CADDYFILE" 2>/dev/null || true
        caddy_validate_and_reload >/dev/null 2>&1 || true
        rm -f "${CADDYFILE}.nodeguard-prev"
        fail "حذف بلوک قبلی NodeGuard از Caddyfile ناموفق بود؛ فایل قبلی بازگردانی شد."
    fi
    rm -f "${CADDYFILE}.nodeguard-prev"
    log "بلوک دامنه قبلی NodeGuard از Caddyfile حذف شد (حالت HTTP)."
}

wait_for_https() {
    local domain="$1" panel_path="${2:-}" code i
    for i in $(seq 1 60); do
        code="$(curl -sS -o /dev/null -w '%{http_code}' --max-time 8 --resolve "${domain}:443:127.0.0.1" "https://${domain}${panel_path}/" 2>/dev/null || true)"
        if [[ "$code" == "200" ]]; then
            log "HTTPS فعال است: https://${domain}${panel_path}/ (گواهی SSL معتبر)"
            return 0
        fi
        sleep 2
    done
    return 1
}

open_firewall_ports() {
    command -v ufw >/dev/null 2>&1 || return 0
    local st p
    st="$(ufw status 2>/dev/null | head -n1 || true)"
    [[ "$st" == *active* ]] || return 0
    for p in "$@"; do
        if ufw allow "${p}/tcp" >/dev/null 2>&1; then
            log "پورت ${p}/tcp در ufw باز شد."
        else
            log "هشدار: باز کردن پورت ${p}/tcp در ufw ناموفق بود."
        fi
    done
}

if [[ "$MODE" == "domain" ]]; then
    step "پیکربندی Caddy و SSL برای ${DOMAIN} ..."
    ensure_caddy
    write_caddy_block "$DOMAIN" "$EMAIL" "127.0.0.1:${PORT}" "$PANEL_PATH"
    step "دریافت گواهی SSL و بررسی HTTPS برای ${DOMAIN} (تا 120 ثانیه) ..."
    if ! wait_for_https "$DOMAIN" "$PANEL_PATH"; then
        echo "----- journalctl -u caddy (last 40 lines) -----" >&2
        journalctl -u caddy -n 40 --no-pager >&2 || true
        fail "HTTPS برای ${DOMAIN}${PANEL_PATH}/ ظرف 120 ثانیه آماده نشد. پنل روی http://127.0.0.1:${PORT}${PANEL_PATH}/ نصب و در حال اجراست. موارد زیر را بررسی کنید: DNS دامنه به ${SERVER_PUBLIC_IP:-IP سرور} اشاره کند، پورت‌های 80/443 از اینترنت باز باشند، پروکسی Cloudflare خاموش باشد؛ سپس دوباره اجرا کنید (توکن راه‌اندازی فعلی تا پایان اعتبار معتبر است)."
    fi
    open_firewall_ports 80 443
else
    step "حذف بلوک دامنه قبلی Caddy (در صورت وجود) ..."
    remove_caddy_block_if_present
    open_firewall_ports "$PORT"
fi

# --------------------------------------------------------------------------- #
# Final summary
# --------------------------------------------------------------------------- #

print_final_summary() {
    local token expires_epoch expires_human remaining_min
    echo
    echo "============================================================"
    echo " NodeGuard با موفقیت نصب شد"
    echo "============================================================"
    echo " آدرس پنل:        ${DISPLAY_URL}"
    echo " مسیر مخفی پنل:   ${PANEL_PATH:-/ (root)}"
    echo "                  همه آدرس‌های بیرون این مسیر 404 برمی‌گردانند."
    if [[ "$MODE" == "domain" ]]; then
        echo " اتصال محلی:      http://127.0.0.1:${PORT} (فقط روی سرور، پشت Caddy)"
    fi
    token="$(sed -n 's/^Token: //p' "$TOKEN_FILE" 2>/dev/null | head -n1 || true)"
    if [[ -n "$token" ]]; then
        expires_epoch="$(sed -n 's/^Expires-At: //p' "$TOKEN_FILE" 2>/dev/null | head -n1 || true)"
        if [[ "$expires_epoch" =~ ^[0-9]+$ ]]; then
            expires_human="$(date -d "@${expires_epoch}" '+%Y-%m-%d %H:%M:%S %Z' 2>/dev/null || echo "$expires_epoch")"
            remaining_min="$(awk -v e="$expires_epoch" -v n="$(date +%s)" 'BEGIN { d = e - n; if (d < 0) d = 0; printf "%g", d / 60 }')"
        else
            expires_human="$(date -d "+${SETUP_TTL} seconds" '+%Y-%m-%d %H:%M:%S %Z' 2>/dev/null || echo '')"
            remaining_min="$(awk -v t="$SETUP_TTL" 'BEGIN { printf "%g", t / 60 }')"
        fi
        echo " توکن راه‌اندازی:  ${token}"
        echo "                   (یک‌بارمصرف؛ ${SETUP_TTL} ثانیه = ${remaining_min} دقیقه اعتبار از زمان صدور)"
        [[ -n "$expires_human" ]] && echo " اعتبار تا:       ${expires_human}"
        echo " ذخیره‌شده در:    ${TOKEN_FILE} (فقط root)"
        echo
        echo " گام بعدی: آدرس پنل را در مرورگر باز کنید، توکن بالا را وارد کنید و"
        echo " رمز عبور مدیر را تعریف کنید. با ساخت حساب، توکن باطل می‌شود و ورود بعدی فقط با رمز عبور است."
        echo " اگر توکن منقضی شد:  sudo nodeguard-setup-token"
    else
        echo " وضعیت:           حساب مدیر از قبل وجود داشت؛ رمز عبور فعلی حفظ شد و توکن جدیدی صادر نشد."
        echo "                  با همان رمز عبور وارد شوید (نام کاربری لازم نیست)."
    fi
    echo
    echo " سرویس پنل:       systemctl status nodeguard-panel"
    echo " لاگ پنل:         journalctl -u nodeguard-panel -f"
    if [[ "$MODE" == "domain" ]]; then
        echo " سرویس وب/SSL:    systemctl status caddy   |   journalctl -u caddy -f"
    fi
    echo " نصب ایجنت:      در پنل به بخش «سرورها» بروید و دستور نصب یک‌خطی ایجنت را روی سرور نود اجرا کنید."
    echo "============================================================"
}

print_final_summary
