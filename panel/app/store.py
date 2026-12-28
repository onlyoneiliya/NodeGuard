"""Domain logic and SQL for the NodeGuard panel.

Everything that reads or writes panel state lives here so the HTTP layer stays
thin and the quota/time-limit rules are defined in exactly one place.
"""

from __future__ import annotations

import hmac
import json
import math
import time
from typing import Any, Iterable, Optional

from . import db
from .security import new_token, token_hash

AGENT_TOKEN_TTL = 0  # agent tokens do not expire; re-enroll revokes them
ENROLL_TOKEN_TTL = 30 * 60
SETUP_TOKEN_TTL = 15 * 60
PENDING_COMMAND_TTL = 10 * 60
SENT_COMMAND_TTL = 90
DEFAULT_RETENTION_DAYS = 7
DEFAULT_PUSH_INTERVAL = 10
MIN_PUSH_INTERVAL = 2
MAX_PUSH_INTERVAL = 60
DEFAULT_SAMPLE_INTERVAL = 3.0
MIN_SAMPLE_INTERVAL = 1.0
MAX_SAMPLE_INTERVAL = 10.0

SERVER_COMMANDS = {
    "discover",
    "cmd.exec",
    "agent.update",
    "node.start",
    "node.stop",
    "node.restart",
    "node.logs",
    "node.delete",
}


def now() -> int:
    return int(time.time())


def _short(value: Any, limit: int = 400) -> str:
    return str(value if value is not None else "")[:limit]


def _int_or_none(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _non_negative_int(value: Any, default: Optional[int] = None) -> Optional[int]:
    parsed = _int_or_none(value)
    if parsed is None or parsed < 0:
        return default
    return parsed


# --------------------------------------------------------------------------- #
# Users, sessions and settings
# --------------------------------------------------------------------------- #


def count_users() -> int:
    with db.connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def create_user(username: str, password_hash: str) -> int:
    username = (username or "").strip()
    if not username:
        raise ValueError("username is empty")
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, now()),
        )
        return int(cur.lastrowid)


def get_user_by_username(username: str):
    with db.connection() as conn:
        return conn.execute(
            "SELECT * FROM users WHERE username = ?", ((username or "").strip(),)
        ).fetchone()


def get_user(user_id: int):
    with db.connection() as conn:
        return conn.execute("SELECT * FROM users WHERE id = ?", (int(user_id),)).fetchone()


def list_users():
    """All users ordered by id (used for password-only login)."""
    with db.connection() as conn:
        return conn.execute("SELECT * FROM users ORDER BY id").fetchall()


def update_user_password(user_id: int, password_hash: str) -> None:
    with db.transaction() as conn:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, int(user_id))
        )


def create_session(user_id: int, ttl_seconds: int, ip: str = "") -> str:
    raw = new_token(32)
    ts = now()
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, ip) VALUES (?, ?, ?, ?, ?)",
            (token_hash(raw), int(user_id), ts, ts + int(ttl_seconds), _short(ip, 64)),
        )
    return raw


def get_session(token: str):
    if not token:
        return None
    with db.connection() as conn:
        row = conn.execute(
            """
            SELECT s.token_hash, s.user_id, s.expires_at, u.username, u.id AS uid
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ?
            """,
            (token_hash(token),),
        ).fetchone()
    if row is None or int(row["expires_at"]) <= now():
        return None
    return row


def delete_session(token: str) -> None:
    if not token:
        return
    with db.transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


def purge_expired_sessions() -> None:
    with db.transaction() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now(),))


def get_setting(key: str, default: str = "") -> str:
    with db.connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row is not None else default


def set_setting(key: str, value: str) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


# --------------------------------------------------------------------------- #
# First-run setup (one-time, short-lived token that creates the admin user)
# --------------------------------------------------------------------------- #


class SetupError(Exception):
    """Raised when first-run setup cannot be completed."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


_SETUP_HASH_KEY = "setup_token_hash"
_SETUP_EXPIRES_KEY = "setup_token_expires_at"


def issue_setup_token(ttl_seconds: int = SETUP_TOKEN_TTL) -> tuple[str, int]:
    """Create (and store only the hash of) a single-use first-run setup token."""
    ttl = max(60, min(3600, int(ttl_seconds)))
    raw = new_token(32)
    expires_at = now() + ttl
    with db.transaction() as conn:
        if int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]) > 0:
            raise SetupError("already_setup", "پنل قبلاً راه‌اندازی شده است؛ لطفاً وارد شوید.")
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_SETUP_HASH_KEY, token_hash(raw)),
        )
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_SETUP_EXPIRES_KEY, str(expires_at)),
        )
    return raw, expires_at


def setup_status() -> dict[str, Any]:
    """Public first-run status: never exposes the token or its hash."""
    if count_users() > 0:
        return {"needs_setup": False, "token_active": False, "token_expires_in": 0}
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT key, value FROM settings WHERE key IN (?, ?)",
            (_SETUP_HASH_KEY, _SETUP_EXPIRES_KEY),
        ).fetchall()
    data = {str(r["key"]): str(r["value"]) for r in rows}
    has_hash = bool(data.get(_SETUP_HASH_KEY))
    try:
        expires_at = int(data.get(_SETUP_EXPIRES_KEY) or 0)
    except (TypeError, ValueError):
        expires_at = 0
    remaining = max(0, expires_at - now()) if has_hash else 0
    active = has_hash and remaining > 0
    return {
        "needs_setup": True,
        "token_active": active,
        "token_expires_in": remaining if active else 0,
    }


def create_admin_from_setup(token: str, username: str, password_hash: str) -> int:
    """Atomically validate the setup token, create the first admin and burn the token."""
    raw = (token or "").strip()
    with db.transaction() as conn:
        if int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]) > 0:
            raise SetupError("already_setup", "پنل قبلاً راه‌اندازی شده است؛ لطفاً وارد شوید.")
        rows = conn.execute(
            "SELECT key, value FROM settings WHERE key IN (?, ?)",
            (_SETUP_HASH_KEY, _SETUP_EXPIRES_KEY),
        ).fetchall()
        data = {str(r["key"]): str(r["value"]) for r in rows}
        stored_hash = data.get(_SETUP_HASH_KEY) or ""
        try:
            expires_at = int(data.get(_SETUP_EXPIRES_KEY) or 0)
        except (TypeError, ValueError):
            expires_at = 0
        if not raw or not stored_hash or not hmac.compare_digest(token_hash(raw), stored_hash):
            raise SetupError(
                "invalid_token",
                "توکن راه‌اندازی نامعتبر است؛ توکن را از خروجی اسکریپت نصب یا دستور nodeguard-setup-token کپی کنید.",
            )
        if expires_at <= now():
            raise SetupError(
                "expired_token",
                "توکن راه‌اندازی منقضی شده است؛ روی سرور دستور «sudo nodeguard-setup-token» را اجرا کنید تا توکن جدید (۱۵ دقیقه‌ای) بگیرید.",
            )
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
            (username, password_hash, now()),
        )
        user_id = int(cur.lastrowid)
        conn.execute(
            "DELETE FROM settings WHERE key IN (?, ?)",
            (_SETUP_HASH_KEY, _SETUP_EXPIRES_KEY),
        )
        return user_id


def push_interval() -> int:
    """Heartbeat interval in seconds (how often each agent contacts the panel)."""
    try:
        value = int(float(get_setting("push_interval", str(DEFAULT_PUSH_INTERVAL))))
    except (TypeError, ValueError):
        return DEFAULT_PUSH_INTERVAL
    return max(MIN_PUSH_INTERVAL, min(MAX_PUSH_INTERVAL, value))


def sample_interval() -> float:
    """How often each agent samples node traffic counters (seconds)."""
    try:
        value = float(get_setting("sample_interval", str(DEFAULT_SAMPLE_INTERVAL)))
    except (TypeError, ValueError):
        return DEFAULT_SAMPLE_INTERVAL
    if value != value:  # NaN
        return DEFAULT_SAMPLE_INTERVAL
    return max(MIN_SAMPLE_INTERVAL, min(MAX_SAMPLE_INTERVAL, value))


def retention_days() -> int:
    raw = get_setting("retention_days", str(DEFAULT_RETENTION_DAYS))
    try:
        return max(1, min(90, int(raw)))
    except ValueError:
        return DEFAULT_RETENTION_DAYS


def add_audit(action: str, detail: str = "", user=None) -> None:
    try:
        with db.transaction() as conn:
            conn.execute(
                "INSERT INTO audit_log (ts, user_id, username, action, detail) VALUES (?, ?, ?, ?, ?)",
                (
                    now(),
                    int(user["uid"]) if user is not None and "uid" in user.keys() else (int(user["id"]) if user is not None and "id" in user.keys() else None),
                    _short(user["username"], 64) if user is not None and "username" in user.keys() else "",
                    _short(action, 80),
                    _short(detail, 600),
                ),
            )
    except Exception:  # audit must never break the request
        pass


def list_audit(limit: int = 100) -> list[dict]:
    limit = max(1, min(500, int(limit)))
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# Servers
# --------------------------------------------------------------------------- #


def create_server(name: str, notes: str = "") -> int:
    name = (name or "").strip()
    if not name:
        raise ValueError("server name is empty")
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO servers (name, notes, created_at) VALUES (?, ?, ?)",
            (_short(name, 80), _short(notes, 400), now()),
        )
        return int(cur.lastrowid)


def issue_enroll_token(server_id: int, ttl: int = ENROLL_TOKEN_TTL) -> tuple[str, int]:
    """Create a one-time enrollment token; revokes any existing agent token."""
    raw = new_token(24)
    expires_at = now() + int(ttl)
    with db.transaction() as conn:
        conn.execute(
            "UPDATE servers SET enroll_token_hash = ?, enroll_expires_at = ?, agent_token_hash = NULL, last_seen = 0 WHERE id = ?",
            (token_hash(raw), expires_at, int(server_id)),
        )
    return raw, expires_at


def fetch_server(server_id: int):
    with db.connection() as conn:
        return conn.execute("SELECT * FROM servers WHERE id = ?", (int(server_id),)).fetchone()


def fetch_servers() -> list:
    with db.connection() as conn:
        return conn.execute("SELECT * FROM servers ORDER BY id").fetchall()


def fetch_nodes(server_id: Optional[int] = None) -> list:
    with db.connection() as conn:
        if server_id is None:
            return conn.execute(
                "SELECT n.*, s.name AS _server_name, s.agent_token_hash AS _agent_token_hash, "
                "s.last_seen AS _server_last_seen, s.push_interval AS _server_push_interval, "
                "s.cores AS _server_cores, s.mem_total AS _server_mem_total "
                "FROM nodes n JOIN servers s ON s.id = n.server_id ORDER BY n.server_id, n.kind, n.name"
            ).fetchall()
        return conn.execute(
            "SELECT * FROM nodes WHERE server_id = ? ORDER BY kind, name", (int(server_id),)
        ).fetchall()


def fetch_node(node_id: int):
    with db.connection() as conn:
        return conn.execute(
            "SELECT n.*, s.name AS _server_name, s.agent_token_hash AS _agent_token_hash, "
            "s.last_seen AS _server_last_seen, s.push_interval AS _server_push_interval, "
            "s.cores AS _server_cores, s.mem_total AS _server_mem_total "
            "FROM nodes n JOIN servers s ON s.id = n.server_id WHERE n.id = ?",
            (int(node_id),),
        ).fetchone()


def get_server_by_enroll_token(raw: str):
    if not raw:
        return None
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM servers WHERE enroll_token_hash = ?", (token_hash(raw),)
        ).fetchone()
    if row is None:
        return None
    if int(row["enroll_expires_at"] or 0) < now():
        return None
    return row


def enroll_server(server_id: int, info: dict) -> str:
    """Attach an agent to a pending server and return its long-lived token."""
    agent_token = new_token(32)
    ts = now()
    with db.transaction() as conn:
        cur = conn.execute(
            """
            UPDATE servers
            SET agent_token_hash = ?, enroll_token_hash = NULL, enroll_expires_at = 0,
                agent_version = ?, hostname = ?, os_name = ?, kernel = ?, arch = ?,
                local_ip = ?, last_seen = ?, agent_ip = COALESCE(NULLIF(?, ''), agent_ip)
            WHERE id = ? AND enroll_token_hash IS NOT NULL
            """,
            (
                token_hash(agent_token),
                _short(info.get("agent_version"), 40),
                _short(info.get("hostname"), 120),
                _short(info.get("os"), 120),
                _short(info.get("kernel"), 120),
                _short(info.get("arch"), 40),
                _short(info.get("local_ip"), 64),
                ts,
                _short(info.get("agent_ip"), 64),
                int(server_id),
            ),
        )
        if cur.rowcount != 1:
            raise LookupError("enrollment token is no longer valid")
    return agent_token


def get_server_by_agent_token(raw: str):
    if not raw:
        return None
    with db.connection() as conn:
        return conn.execute(
            "SELECT * FROM servers WHERE agent_token_hash = ?", (token_hash(raw),)
        ).fetchone()


def update_server(server_id: int, name: Optional[str] = None, notes: Optional[str] = None) -> None:
    fields: list[str] = []
    params: list[Any] = []
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("server name is empty")
        fields.append("name = ?")
        params.append(_short(name, 80))
    if notes is not None:
        fields.append("notes = ?")
        params.append(_short(notes, 400))
    if not fields:
        return
    params.append(int(server_id))
    with db.transaction() as conn:
        conn.execute(f"UPDATE servers SET {', '.join(fields)} WHERE id = ?", params)


def set_server_push_interval(server_id: int, interval: int) -> None:
    interval = max(2, min(60, int(interval)))
    with db.transaction() as conn:
        conn.execute("UPDATE servers SET push_interval = ? WHERE id = ?", (interval, int(server_id)))


def delete_server(server_id: int) -> bool:
    with db.transaction() as conn:
        cur = conn.execute("DELETE FROM servers WHERE id = ?", (int(server_id),))
        return cur.rowcount > 0


def _valid_node_key(value: Any) -> str:
    key = _short(value, 160).strip()
    return key


# --------------------------------------------------------------------------- #
# Heartbeat processing
# --------------------------------------------------------------------------- #


def apply_heartbeat(server_row: dict, payload: dict, ip: str = "") -> None:
    """Persist one agent heartbeat: server metrics, nodes and time samples."""
    ts = now()
    server_id = int(server_row["id"])
    sm = payload.get("server") or {}
    nodes = payload.get("nodes") or []
    discovery_ok = bool(payload.get("discovery_ok", True))

    with db.transaction() as conn:
        sets = [
            "last_seen = ?",
            "agent_version = ?",
            "hostname = ?",
            "os_name = ?",
            "kernel = ?",
            "arch = ?",
            "local_ip = ?",
            "cpu_pct = ?",
            "mem_used = ?",
            "mem_total = ?",
            "swap_used = ?",
            "swap_total = ?",
            "disk_used = ?",
            "disk_total = ?",
            "data_disk_used = ?",
            "data_disk_total = ?",
            "load1 = ?",
            "load5 = ?",
            "load15 = ?",
            "cores = ?",
            "uptime = ?",
            "net_rx_rate = ?",
            "net_tx_rate = ?",
            "net_rx_total = ?",
            "net_tx_total = ?",
        ]
        params: list[Any] = [
            ts,
            _short(payload.get("agent_version"), 40),
            _short(payload.get("hostname"), 120),
            _short(payload.get("os"), 120),
            _short(payload.get("kernel"), 120),
            _short(payload.get("arch"), 40),
            _short(payload.get("local_ip"), 64),
            _float_or_none(sm.get("cpu_pct")),
            _non_negative_int(sm.get("mem_used")),
            _non_negative_int(sm.get("mem_total")),
            _non_negative_int(sm.get("swap_used")),
            _non_negative_int(sm.get("swap_total")),
            _non_negative_int(sm.get("disk_used")),
            _non_negative_int(sm.get("disk_total")),
            _non_negative_int(sm.get("data_disk_used")),
            _non_negative_int(sm.get("data_disk_total")),
            _float_or_none(sm.get("load1")),
            _float_or_none(sm.get("load5")),
            _float_or_none(sm.get("load15")),
            _non_negative_int(sm.get("cores")),
            _non_negative_int(sm.get("uptime")),
            _float_or_none(sm.get("net_rx_rate")),
            _float_or_none(sm.get("net_tx_rate")),
            _non_negative_int(sm.get("net_rx_total")),
            _non_negative_int(sm.get("net_tx_total")),
        ]
        if ip and ip not in ("127.0.0.1", "::1", "testclient"):
            sets.append("agent_ip = ?")
            params.append(_short(ip, 64))
        params.append(server_id)
        conn.execute(f"UPDATE servers SET {', '.join(sets)} WHERE id = ?", params)

        existing_rows = conn.execute(
            "SELECT * FROM nodes WHERE server_id = ?", (server_id,)
        ).fetchall()
        existing = {r["node_key"]: r for r in existing_rows}
        seen: set[str] = set()

        for item in nodes:
            if not isinstance(item, dict):
                continue
            key = _valid_node_key(item.get("key"))
            kind = _short(item.get("kind"), 20)
            if not key or kind not in ("pasarguard", "rebecca"):
                continue
            seen.add(key)

            total_raw = item.get("traffic_total")
            traffic_ok = bool(item.get("traffic_ok")) and isinstance(total_raw, (int, float)) and not isinstance(total_raw, bool) and total_raw >= 0
            total = int(total_raw) if traffic_ok else None
            try:
                rate_val = max(0.0, float(item.get("traffic_rate") or 0.0)) if traffic_ok else 0.0
            except (TypeError, ValueError):
                rate_val = 0.0

            common = dict(
                kind=kind,
                name=_short(item.get("name") or key.split(":", 1)[-1], 120),
                mode=_short(item.get("mode"), 20),
                service_name=_short(item.get("service_name"), 160),
                container_name=_short(item.get("container_name"), 160),
                app_dir=_short(item.get("app_dir"), 255),
                data_dir=_short(item.get("data_dir"), 255),
                service_port=_non_negative_int(item.get("service_port"), 0) or 0,
                api_port=_non_negative_int(item.get("api_port"), 0) or 0,
                version=_short(item.get("version"), 120),
                xray_version=_short(item.get("xray_version"), 120),
                state=_short(item.get("state") or "unknown", 20),
                auto_stopped=1 if item.get("auto_stopped") else 0,
                stop_reason=_short(item.get("stop_reason"), 20),
                traffic_source=_short(item.get("traffic_source"), 20),
                traffic_ok=1 if traffic_ok else 0,
                traffic_rate=rate_val,
                cpu_pct=_float_or_none(item.get("cpu_pct")),
                mem_bytes=_non_negative_int(item.get("mem_bytes")),
                mem_limit_bytes=_non_negative_int(item.get("mem_limit_bytes")),
                pids=_non_negative_int(item.get("pids")),
                disk_bytes=_non_negative_int(item.get("disk_bytes")),
            )

            old = existing.get(key)
            if old is None:
                base = total if total is not None else 0
                conn.execute(
                    """
                    INSERT INTO nodes (
                        server_id, node_key, kind, name, mode, service_name, container_name,
                        app_dir, data_dir, service_port, api_port, version, xray_version,
                        present, state, auto_stopped, stop_reason,
                        traffic_total, traffic_base, traffic_last_at, traffic_source, traffic_ok, traffic_rate,
                        cpu_pct, mem_bytes, mem_limit_bytes, pids, disk_bytes,
                        limit_bytes, expires_at, enforce, first_seen, last_seen
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 1, ?, ?)
                    """,
                    (
                        server_id, key, common["kind"], common["name"], common["mode"],
                        common["service_name"], common["container_name"], common["app_dir"], common["data_dir"],
                        common["service_port"], common["api_port"], common["version"], common["xray_version"],
                        common["state"], common["auto_stopped"], common["stop_reason"],
                        total if total is not None else 0, base, ts if traffic_ok else 0,
                        common["traffic_source"], common["traffic_ok"], common["traffic_rate"],
                        common["cpu_pct"], common["mem_bytes"], common["mem_limit_bytes"], common["pids"], common["disk_bytes"],
                        ts, ts,
                    ),
                )
            else:
                traffic_total = int(old["traffic_total"])
                traffic_base = int(old["traffic_base"])
                if total is not None:
                    if total >= traffic_total:
                        traffic_total = total
                    else:
                        # The agent's counter restarted (reinstall / state loss):
                        # keep the traffic already consumed, continue from the new counter.
                        used_before = max(0, traffic_total - traffic_base)
                        traffic_total = total
                        traffic_base = total - used_before
                conn.execute(
                    """
                    UPDATE nodes SET
                        kind = ?, name = ?, mode = ?, service_name = ?, container_name = ?,
                        app_dir = ?, data_dir = ?, service_port = ?, api_port = ?, version = ?, xray_version = ?,
                        present = 1, state = ?, auto_stopped = ?, stop_reason = ?,
                        traffic_total = ?, traffic_base = ?, traffic_last_at = ?, traffic_source = ?,
                        traffic_ok = ?, traffic_rate = ?,
                        cpu_pct = ?, mem_bytes = ?, mem_limit_bytes = ?, pids = ?, disk_bytes = ?, last_seen = ?
                    WHERE id = ?
                    """,
                    (
                        common["kind"], common["name"], common["mode"], common["service_name"], common["container_name"],
                        common["app_dir"], common["data_dir"], common["service_port"], common["api_port"],
                        common["version"], common["xray_version"],
                        common["state"], common["auto_stopped"], common["stop_reason"],
                        traffic_total, traffic_base, ts if traffic_ok else int(old["traffic_last_at"]),
                        common["traffic_source"], common["traffic_ok"], common["traffic_rate"],
                        common["cpu_pct"], common["mem_bytes"], common["mem_limit_bytes"], common["pids"],
                        common["disk_bytes"], ts, int(old["id"]),
                    ),
                )

        if discovery_ok:
            for key, old in existing.items():
                if key not in seen:
                    conn.execute(
                        "UPDATE nodes SET present = 0, state = 'missing', auto_stopped = 0, stop_reason = '', "
                        "traffic_rate = 0, cpu_pct = NULL, mem_bytes = NULL, pids = NULL WHERE id = ?",
                        (int(old["id"]),),
                    )

        # History samples (charts + recent traffic shape).
        srv = conn.execute("SELECT * FROM servers WHERE id = ?", (server_id,)).fetchone()
        mem_pct = None
        if srv["mem_total"]:
            mem_pct = round(100.0 * (srv["mem_used"] or 0) / srv["mem_total"], 2)
        disk_pct = None
        if srv["disk_total"]:
            disk_pct = round(100.0 * (srv["disk_used"] or 0) / srv["disk_total"], 2)
        conn.execute(
            "INSERT INTO server_samples (server_id, ts, cpu, mem_pct, disk_pct, net_rx_rate, net_tx_rate, load1) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                server_id, ts, _float_or_none(sm.get("cpu_pct")), mem_pct, disk_pct,
                _float_or_none(sm.get("net_rx_rate")), _float_or_none(sm.get("net_tx_rate")),
                _float_or_none(sm.get("load1")),
            ),
        )
        sample_rows = conn.execute(
            "SELECT id, traffic_total, traffic_base, traffic_ok, traffic_rate, cpu_pct, mem_bytes "
            "FROM nodes WHERE server_id = ? AND node_key IN ({})".format(",".join("?" * len(seen)) if seen else "''"),
            (server_id, *seen) if seen else (server_id,),
        ).fetchall() if seen else []
        for row in sample_rows:
            conn.execute(
                "INSERT INTO node_samples (node_id, ts, cpu_pct, mem_bytes, traffic_rate, traffic_used, traffic_ok) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    int(row["id"]), ts, row["cpu_pct"], row["mem_bytes"], row["traffic_rate"],
                    max(0, int(row["traffic_total"]) - int(row["traffic_base"])), row["traffic_ok"],
                ),
            )


# --------------------------------------------------------------------------- #
# Node settings
# --------------------------------------------------------------------------- #


def update_node_settings(
    node_id: int,
    *,
    alias: Optional[str] = None,
    limit_bytes: Optional[int] = None,
    expires_at: Optional[int] = None,
    enforce: Optional[bool] = None,
) -> bool:
    fields: list[str] = []
    params: list[Any] = []
    if alias is not None:
        fields.append("alias = ?")
        params.append(_short(alias.strip(), 80))
    if limit_bytes is not None:
        if int(limit_bytes) < 0:
            raise ValueError("limit_bytes must be >= 0")
        fields.append("limit_bytes = ?")
        params.append(int(limit_bytes))
    if expires_at is not None:
        if int(expires_at) < 0:
            raise ValueError("expires_at must be >= 0")
        fields.append("expires_at = ?")
        params.append(int(expires_at))
    if enforce is not None:
        fields.append("enforce = ?")
        params.append(1 if enforce else 0)
    if not fields:
        return False
    params.append(int(node_id))
    with db.transaction() as conn:
        cur = conn.execute(f"UPDATE nodes SET {', '.join(fields)} WHERE id = ?", params)
        return cur.rowcount > 0


def reset_node_traffic(node_id: int) -> bool:
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE nodes SET traffic_base = traffic_total, traffic_rate = 0 WHERE id = ?", (int(node_id),)
        )
        return cur.rowcount > 0


def reset_node_traffic_all(server_id: int) -> int:
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE nodes SET traffic_base = traffic_total, traffic_rate = 0 WHERE server_id = ?",
            (int(server_id),),
        )
        return cur.rowcount


def policies_for_server(server_id: int) -> dict[str, dict]:
    """Policies sent to the agent in every heartbeat response.

    ``limit_at_total`` is an absolute value of the agent's monotonic traffic
    counter, so the agent can enforce the quota locally even while the panel is
    unreachable.
    """
    policies: dict[str, dict] = {}
    for row in fetch_nodes(server_id):
        enforce = bool(row["enforce"])
        limit_bytes = int(row["limit_bytes"] or 0)
        expires_at = int(row["expires_at"] or 0)
        limit_at = None
        expires = None
        if enforce:
            if limit_bytes > 0:
                limit_at = int(row["traffic_base"]) + limit_bytes
            if expires_at > 0:
                expires = expires_at
        policies[row["node_key"]] = {
            "limit_at_total": limit_at,
            "expires_at": expires,
            "enabled": enforce,
        }
    return policies


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


def create_command(server_id: int, kind: str, payload: dict, user_id: Optional[int] = None) -> int:
    if kind not in SERVER_COMMANDS:
        raise ValueError(f"unsupported command: {kind}")
    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO commands (server_id, kind, payload, status, created_by, created_at) "
            "VALUES (?, ?, ?, 'pending', ?, ?)",
            (int(server_id), kind, json.dumps(payload or {}, ensure_ascii=False), user_id, now()),
        )
        return int(cur.lastrowid)


def take_pending_commands(server_id: int, limit: int = 20) -> list[dict]:
    ts = now()
    with db.transaction() as conn:
        rows = conn.execute(
            "SELECT id, kind, payload FROM commands WHERE server_id = ? AND status = 'pending' "
            "ORDER BY id LIMIT ?",
            (int(server_id), int(limit)),
        ).fetchall()
        if rows:
            conn.execute(
                "UPDATE commands SET status = 'sent', sent_at = ? WHERE id IN ({})".format(",".join("?" * len(rows))),
                (ts, *[int(r["id"]) for r in rows]),
            )
    result = []
    for row in rows:
        try:
            payload = json.loads(row["payload"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        result.append({"id": int(row["id"]), "kind": row["kind"], "payload": payload})
    return result


def pending_node_delete(node_id: int) -> bool:
    """True while a node.delete command for this node is still pending/sent."""
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT payload FROM commands WHERE kind = 'node.delete' AND status IN ('pending', 'sent')"
        ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload"] or "{}")
        except (TypeError, ValueError):
            continue
        if _int_or_none(payload.get("node_id")) == int(node_id):
            return True
    return False


def finish_command(command_id: int, server_id: int, ok: bool, output: str = "", error: str = "") -> bool:
    output = _short(output, 60000)
    error = _short(error, 4000)
    ts = now()
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT id, kind, payload, created_by FROM commands WHERE id = ? AND server_id = ?",
            (int(command_id), int(server_id)),
        ).fetchone()
        if row is None:
            return False
        cur = conn.execute(
            "UPDATE commands SET status = ?, output = ?, error = ?, done_at = ? "
            "WHERE id = ? AND server_id = ?",
            ("done" if ok else "failed", output, error, ts, int(command_id), int(server_id)),
        )
        if cur.rowcount <= 0:
            return False
        if ok and row["kind"] == "node.delete":
            try:
                payload = json.loads(row["payload"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            node_id = _int_or_none(payload.get("node_id"))
            node_key = str(payload.get("key") or "")
            node_row = None
            if node_id is not None:
                node_row = conn.execute(
                    "SELECT id, node_key, name FROM nodes WHERE id = ? AND server_id = ?",
                    (int(node_id), int(server_id)),
                ).fetchone()
                if node_row is not None and node_key and node_row["node_key"] != node_key:
                    node_row = None
            if node_row is not None:
                conn.execute("DELETE FROM nodes WHERE id = ?", (int(node_row["id"]),))
                conn.execute("DELETE FROM node_samples WHERE node_id = ?", (int(node_row["id"]),))
                username = ""
                user_id = _int_or_none(row["created_by"])
                if user_id is not None:
                    user_row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
                    if user_row is not None:
                        username = user_row["username"]
                conn.execute(
                    "INSERT INTO audit_log (ts, user_id, username, action, detail) VALUES (?, ?, ?, ?, ?)",
                    (
                        ts,
                        user_id,
                        _short(username, 64),
                        "node.deleted",
                        _short(
                            f"node={node_row['node_key']} ({node_row['id']}) name={node_row['name']} command_id={command_id}",
                            600,
                        ),
                    ),
                )
        return True


def get_command(command_id: int) -> Optional[dict]:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT c.*, s.name AS server_name FROM commands c JOIN servers s ON s.id = c.server_id WHERE c.id = ?",
            (int(command_id),),
        ).fetchone()
    return serialize_command(row) if row is not None else None


def serialize_command(row) -> dict:
    data = dict(row)
    try:
        data["payload"] = json.loads(data.get("payload") or "{}")
    except (TypeError, ValueError):
        data["payload"] = {}
    return data


def expire_commands() -> None:
    ts = now()
    with db.transaction() as conn:
        conn.execute(
            "UPDATE commands SET status = 'timeout', error = COALESCE(NULLIF(error, ''), 'مهلت اجرای دستور تمام شد'), done_at = ? "
            "WHERE status = 'pending' AND created_at < ?",
            (ts, ts - PENDING_COMMAND_TTL),
        )
        conn.execute(
            "UPDATE commands SET status = 'timeout', error = COALESCE(NULLIF(error, ''), 'ایجنت پاسخی برنگرداند'), done_at = ? "
            "WHERE status = 'sent' AND sent_at < ?",
            (ts, ts - SENT_COMMAND_TTL),
        )


def prune_samples(retention_days_value: Optional[int] = None) -> None:
    days = retention_days_value or retention_days()
    cutoff = now() - days * 86400
    with db.transaction() as conn:
        conn.execute("DELETE FROM server_samples WHERE ts < ?", (cutoff,))
        conn.execute("DELETE FROM node_samples WHERE ts < ?", (cutoff,))


def maintenance() -> None:
    """Periodic housekeeping run by the panel background task."""
    expire_commands()
    purge_expired_sessions()
    prune_samples()


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #


def _history_rows(sql: str, params: list[Any], cols: list[str]) -> list[dict]:
    with db.connection() as conn:
        rows = conn.execute(sql, params).fetchall()
    out = []
    for row in rows:
        item: dict[str, Any] = {"ts": int(row["t"])}
        for col in cols:
            value = row[col]
            item[col] = None if value is None else round(float(value), 3)
        out.append(item)
    return out


def server_history(server_id: int, minutes: int = 60, max_points: int = 120) -> list[dict]:
    minutes = max(5, min(7 * 24 * 60, int(minutes)))
    since = now() - minutes * 60
    step = max(5, int(math.ceil(minutes * 60 / max_points)))
    cols = ["cpu", "mem_pct", "disk_pct", "net_rx_rate", "net_tx_rate", "load1"]
    sql = (
        "SELECT (ts / ?) * ? AS t, "
        + ", ".join(f"AVG({c}) AS {c}" for c in cols)
        + " FROM server_samples WHERE server_id = ? AND ts >= ? GROUP BY t ORDER BY t"
    )
    return _history_rows(sql, [step, step, int(server_id), since], cols)


def node_history(node_id: int, minutes: int = 60, max_points: int = 120) -> list[dict]:
    minutes = max(5, min(7 * 24 * 60, int(minutes)))
    since = now() - minutes * 60
    step = max(5, int(math.ceil(minutes * 60 / max_points)))
    cols = ["cpu_pct", "mem_bytes", "traffic_rate", "traffic_used", "traffic_ok"]
    sql = (
        "SELECT (ts / ?) * ? AS t, "
        + ", ".join(f"AVG({c}) AS {c}" for c in cols)
        + " FROM node_samples WHERE node_id = ? AND ts >= ? GROUP BY t ORDER BY t"
    )
    return _history_rows(sql, [step, step, int(node_id), since], cols)


# --------------------------------------------------------------------------- #
# Serialization helpers shared by API and tests
# --------------------------------------------------------------------------- #


def server_status(row, now_ts: Optional[int] = None) -> str:
    if not row["agent_token_hash"]:
        return "pending"
    now_ts = int(now_ts if now_ts is not None else now())
    last_seen = int(row["last_seen"] or 0)
    interval = int(row["push_interval"] or DEFAULT_PUSH_INTERVAL)
    if last_seen and now_ts - last_seen <= max(30, interval * 4 + 10):
        return "online"
    return "offline"


def _pct(used: Any, total: Any) -> Optional[float]:
    if not total:
        return None
    try:
        return round(100.0 * float(used or 0) / float(total), 2)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def compute_limit_state(used: int, limit_bytes: int, expires_at: int, enforce: bool, now_ts: int) -> str:
    if not enforce:
        return "off"
    if limit_bytes > 0 and used >= limit_bytes:
        return "exceeded"
    if expires_at > 0 and now_ts >= expires_at:
        return "expired"
    return "ok"


def serialize_server(row, node_rows: Iterable = (), now_ts: Optional[int] = None) -> dict:
    now_ts = int(now_ts if now_ts is not None else now())
    data = dict(row)
    data["status"] = server_status(row, now_ts)
    data["mem_pct"] = _pct(row["mem_used"], row["mem_total"])
    data["swap_pct"] = _pct(row["swap_used"], row["swap_total"])
    data["disk_pct"] = _pct(row["disk_used"], row["disk_total"])
    data["data_disk_pct"] = _pct(row["data_disk_used"], row["data_disk_total"])
    ip = row["agent_ip"] or ""
    local_ip = row["local_ip"] or ""
    data["ip"] = ip if ip and ip not in ("127.0.0.1", "::1", "testclient") else (local_ip or ip)
    data["install_command"] = None  # never expose secrets through the serializer

    counts = {"total": 0, "running": 0, "stopped": 0, "limited": 0, "missing": 0}
    traffic_used = 0
    traffic_rate = 0.0
    for node in node_rows:
        counts["total"] += 1
        if not node["present"]:
            counts["missing"] += 1
            continue
        if node["auto_stopped"]:
            counts["limited"] += 1
        elif node["state"] == "running":
            counts["running"] += 1
        else:
            counts["stopped"] += 1
        if node["traffic_ok"]:
            traffic_used += max(0, int(node["traffic_total"]) - int(node["traffic_base"]))
            traffic_rate += float(node["traffic_rate"] or 0.0)
    data["nodes"] = counts
    data["traffic_used"] = traffic_used
    data["traffic_rate"] = round(traffic_rate, 1)
    for secret in ("agent_token_hash", "enroll_token_hash"):
        data.pop(secret, None)
    return data


def serialize_node(row, now_ts: Optional[int] = None) -> dict:
    now_ts = int(now_ts if now_ts is not None else now())
    total = int(row["traffic_total"] or 0)
    base = int(row["traffic_base"] or 0)
    used = max(0, total - base)
    limit_bytes = int(row["limit_bytes"] or 0)
    expires_at = int(row["expires_at"] or 0)
    enforce = bool(row["enforce"])
    traffic_ok = bool(row["traffic_ok"])
    limit_state = compute_limit_state(used, limit_bytes, expires_at, enforce, now_ts)
    keys = row.keys()
    server_name = row["_server_name"] if "_server_name" in keys else ""
    cores = row["_server_cores"] if "_server_cores" in keys else None
    mem_total = row["_server_mem_total"] if "_server_mem_total" in keys else None
    if "_server_name" in keys:
        server_online = bool(row["_agent_token_hash"]) and int(row["_server_last_seen"] or 0) > 0 and (
            now_ts - int(row["_server_last_seen"]) <= max(30, int(row["_server_push_interval"] or DEFAULT_PUSH_INTERVAL) * 4 + 10)
        )
        srv_status = ("online" if server_online else ("offline" if row["_agent_token_hash"] else "pending"))
    else:
        srv_status = ""
    aliases = row["alias"] or ""
    return {
        "id": int(row["id"]),
        "server_id": int(row["server_id"]),
        "server_name": server_name,
        "server_status": srv_status,
        "cores": cores,
        "server_mem_total": mem_total,
        "node_key": row["node_key"],
        "kind": row["kind"],
        "name": row["name"],
        "alias": aliases,
        "display_name": aliases or row["name"],
        "mode": row["mode"],
        "service_name": row["service_name"],
        "container_name": row["container_name"],
        "app_dir": row["app_dir"],
        "data_dir": row["data_dir"],
        "service_port": int(row["service_port"] or 0),
        "api_port": int(row["api_port"] or 0),
        "version": row["version"],
        "xray_version": row["xray_version"],
        "present": bool(row["present"]),
        "state": row["state"],
        "auto_stopped": bool(row["auto_stopped"]),
        "stop_reason": row["stop_reason"],
        "traffic_ok": traffic_ok,
        "traffic_source": row["traffic_source"],
        "traffic_used": used,
        "traffic_total": total,
        "traffic_base": base,
        "traffic_rate": round(float(row["traffic_rate"] or 0.0), 1),
        "traffic_last_at": int(row["traffic_last_at"] or 0),
        "cpu_pct": None if row["cpu_pct"] is None else round(float(row["cpu_pct"]), 2),
        "mem_bytes": row["mem_bytes"],
        "mem_limit_bytes": row["mem_limit_bytes"],
        "pids": row["pids"],
        "disk_bytes": row["disk_bytes"],
        "limit_bytes": limit_bytes,
        "expires_at": expires_at,
        "enforce": enforce,
        "limit_state": limit_state,
        "remaining_bytes": max(0, limit_bytes - used) if limit_bytes > 0 else None,
        "expires_in": (expires_at - now_ts) if expires_at > 0 else None,
        "limit_at_total": (base + limit_bytes) if (enforce and limit_bytes > 0) else None,
        "first_seen": int(row["first_seen"] or 0),
        "last_seen": int(row["last_seen"] or 0),
    }


def build_overview(now_ts: Optional[int] = None) -> dict:
    now_ts = int(now_ts if now_ts is not None else now())
    server_rows = fetch_servers()
    node_rows = fetch_nodes()
    nodes_by_server: dict[int, list] = {}
    for node in node_rows:
        nodes_by_server.setdefault(int(node["server_id"]), []).append(node)

    servers = [serialize_server(s, nodes_by_server.get(int(s["id"]), []), now_ts) for s in server_rows]
    status_by_server = {s["id"]: s["status"] for s in servers}
    nodes = []
    for node in node_rows:
        item = serialize_node(node, now_ts)
        if item["server_status"] == "":
            item["server_status"] = status_by_server.get(item["server_id"], "")
        nodes.append(item)

    stats = {
        "servers_total": len(servers),
        "servers_online": sum(1 for s in servers if s["status"] == "online"),
        "servers_offline": sum(1 for s in servers if s["status"] == "offline"),
        "servers_pending": sum(1 for s in servers if s["status"] == "pending"),
        "nodes_total": len(nodes),
        "nodes_running": sum(1 for n in nodes if n["present"] and n["state"] == "running" and not n["auto_stopped"]),
        "nodes_stopped": sum(1 for n in nodes if n["present"] and n["state"] != "running" and not n["auto_stopped"]),
        "nodes_limited": sum(1 for n in nodes if n["auto_stopped"]),
        "nodes_missing": sum(1 for n in nodes if not n["present"]),
        "nodes_with_limit": sum(1 for n in nodes if n["limit_bytes"] > 0 or n["expires_at"] > 0),
        "traffic_used": sum(int(n["traffic_used"]) for n in nodes if n["traffic_ok"]),
        "traffic_rate": round(sum(float(n["traffic_rate"]) for n in nodes if n["traffic_ok"]), 1),
    }
    return {"server_time": now_ts, "stats": stats, "servers": servers, "nodes": nodes}
