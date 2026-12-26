"""SQLite storage for the NodeGuard panel.

A single SQLite file (WAL mode) holds users, servers, nodes, commands and the
short metric history used for charts.  All writes go through a process-wide
lock so the FastAPI thread pool can never race on the same connection.
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Iterator

PANEL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_DIR = os.path.dirname(PANEL_DIR)

_db_path: str | None = None
_lock = threading.RLock()


def default_data_dir() -> str:
    return os.environ.get("NODEGUARD_DATA_DIR") or os.path.join(PROJECT_DIR, "data")


def set_data_dir(path: str) -> None:
    """Point the store at *path* (used by tests and the bootstrap CLI)."""
    global _db_path
    os.makedirs(path, exist_ok=True)
    _db_path = os.path.join(path, "nodeguard.db")


def get_db_path() -> str:
    global _db_path
    if _db_path is None:
        set_data_dir(default_data_dir())
    assert _db_path is not None
    return _db_path


def write_lock() -> threading.RLock:
    return _lock


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    ip TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS servers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    enroll_token_hash TEXT,
    enroll_expires_at INTEGER NOT NULL DEFAULT 0,
    agent_token_hash TEXT,
    agent_version TEXT NOT NULL DEFAULT '',
    hostname TEXT NOT NULL DEFAULT '',
    os_name TEXT NOT NULL DEFAULT '',
    kernel TEXT NOT NULL DEFAULT '',
    arch TEXT NOT NULL DEFAULT '',
    agent_ip TEXT NOT NULL DEFAULT '',
    local_ip TEXT NOT NULL DEFAULT '',
    last_seen INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL,
    push_interval INTEGER NOT NULL DEFAULT 10,
    cpu_pct REAL,
    mem_used INTEGER,
    mem_total INTEGER,
    swap_used INTEGER,
    swap_total INTEGER,
    disk_used INTEGER,
    disk_total INTEGER,
    data_disk_used INTEGER,
    data_disk_total INTEGER,
    load1 REAL,
    load5 REAL,
    load15 REAL,
    cores INTEGER,
    uptime INTEGER,
    net_rx_rate REAL,
    net_tx_rate REAL,
    net_rx_total INTEGER,
    net_tx_total INTEGER
);

CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
    node_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    alias TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT '',
    service_name TEXT NOT NULL DEFAULT '',
    container_name TEXT NOT NULL DEFAULT '',
    app_dir TEXT NOT NULL DEFAULT '',
    data_dir TEXT NOT NULL DEFAULT '',
    service_port INTEGER NOT NULL DEFAULT 0,
    api_port INTEGER NOT NULL DEFAULT 0,
    version TEXT NOT NULL DEFAULT '',
    xray_version TEXT NOT NULL DEFAULT '',
    present INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT '',
    auto_stopped INTEGER NOT NULL DEFAULT 0,
    stop_reason TEXT NOT NULL DEFAULT '',
    traffic_total INTEGER NOT NULL DEFAULT 0,
    traffic_base INTEGER NOT NULL DEFAULT 0,
    traffic_last_at INTEGER NOT NULL DEFAULT 0,
    traffic_source TEXT NOT NULL DEFAULT '',
    traffic_ok INTEGER NOT NULL DEFAULT 0,
    traffic_rate REAL NOT NULL DEFAULT 0,
    cpu_pct REAL,
    mem_bytes INTEGER,
    mem_limit_bytes INTEGER,
    pids INTEGER,
    disk_bytes INTEGER,
    limit_bytes INTEGER NOT NULL DEFAULT 0,
    expires_at INTEGER NOT NULL DEFAULT 0,
    enforce INTEGER NOT NULL DEFAULT 1,
    first_seen INTEGER NOT NULL,
    last_seen INTEGER NOT NULL DEFAULT 0,
    UNIQUE(server_id, node_key)
);

CREATE INDEX IF NOT EXISTS idx_nodes_server ON nodes(server_id);

CREATE TABLE IF NOT EXISTS server_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL,
    ts INTEGER NOT NULL,
    cpu REAL,
    mem_pct REAL,
    disk_pct REAL,
    net_rx_rate REAL,
    net_tx_rate REAL,
    load1 REAL
);
CREATE INDEX IF NOT EXISTS idx_server_samples ON server_samples(server_id, ts);

CREATE TABLE IF NOT EXISTS node_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL,
    ts INTEGER NOT NULL,
    cpu_pct REAL,
    mem_bytes INTEGER,
    traffic_rate REAL,
    traffic_used INTEGER,
    traffic_ok INTEGER
);
CREATE INDEX IF NOT EXISTS idx_node_samples ON node_samples(node_id, ts);

CREATE TABLE IF NOT EXISTS commands (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id INTEGER NOT NULL REFERENCES servers(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    output TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_by INTEGER,
    created_at INTEGER NOT NULL,
    sent_at INTEGER NOT NULL DEFAULT 0,
    done_at INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_commands_server ON commands(server_id, status);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    user_id INTEGER,
    username TEXT NOT NULL DEFAULT '',
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
"""


def _raw_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_db_path(), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db() -> None:
    with _lock:
        conn = _raw_connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(SCHEMA)
        finally:
            conn.close()


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """Read-only style connection (autocommit)."""
    conn = _raw_connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """Serialized write transaction; commits on success, rolls back on error."""
    with _lock:
        conn = _raw_connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            conn.close()


def wait_retry(fn, attempts: int = 3, delay: float = 0.2):
    """Retry a read helper on transient SQLite busy errors."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except sqlite3.OperationalError as exc:  # pragma: no cover - defensive
            last = exc
            if "locked" not in str(exc).lower():
                raise
            time.sleep(delay * (i + 1))
    assert last is not None
    raise last
