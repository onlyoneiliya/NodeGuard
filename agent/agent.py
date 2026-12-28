#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NodeGuard agent.

Runs on every managed server as the ``nodeguard-agent`` systemd service and
uses only the Python standard library.  The agent:

* discovers PasarGuard (Docker) and Rebecca (binary or Docker) nodes,
* samples each node's Xray ``user>>>`` traffic counters every second,
* enforces traffic quotas / expiry times locally (even if the panel is down),
* reports server + node metrics to the panel every few seconds and executes
  the commands (start/stop/restart, logs, shell, discovery) it receives back.

Usage:
    python3 agent.py [--config /etc/nodeguard-agent/config.json]
                     [--state-dir /var/lib/nodeguard-agent]
                     [--once] [--register-only] [--verbose]
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import queue
import re
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

AGENT_VERSION = "1.1"

DEFAULT_CONFIG_PATH = "/etc/nodeguard-agent/config.json"
DEFAULT_STATE_DIR = "/var/lib/nodeguard-agent"

# Defaults are intentionally light on the node servers: cumulative Xray counters
# remain exact at any sampling interval, so a slower cadence only reduces load.
DEFAULT_PUSH_INTERVAL = 10.0
DEFAULT_SAMPLE_INTERVAL = 3.0
MIN_PUSH_INTERVAL = 2.0
MAX_PUSH_INTERVAL = 60.0
MIN_SAMPLE_INTERVAL = 1.0
MAX_SAMPLE_INTERVAL = 10.0
DISCOVERY_INTERVAL = 120.0
ENRICH_INTERVAL = 120.0
STATE_SAVE_INTERVAL = 5.0
STATE_REFRESH_INTERVAL = 10.0
NODE_METRICS_INTERVAL = 20.0
PORT_SCAN_COOLDOWN = 30.0
VERSION_REFRESH = 1800.0
DISK_REFRESH = 900.0
STATE_KEEP_SECONDS = 30 * 86400
MAX_COMMAND_OUTPUT = 50000

DOCKER_XRAY_BIN = "/usr/local/bin/xray"

# Docker ps format: one line per container, tab separated.
DOCKER_PS_FORMAT = (
    '{{.Names}}\t{{.Image}}\t{{.State}}\t'
    '{{.Label "com.docker.compose.project"}}\t'
    '{{.Label "com.docker.compose.project.working_dir"}}\t{{.ID}}'
)

# Node deletion safety guards. Only names/paths matching these patterns are
# ever touched, and paths outside the agent's opt dir or standard data-dir
# locations are rejected or left in place.
SAFE_NODE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
PROTECTED_DELETE_PATHS = {
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64", "/media",
    "/mnt", "/opt", "/proc", "/root", "/run", "/sbin", "/srv", "/sys", "/tmp",
    "/usr", "/var", "/var/cache", "/var/lib", "/var/log", "/var/run",
}
PROTECTED_DATA_PARENTS = {
    "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64", "/media",
    "/mnt", "/opt", "/proc", "/root", "/run", "/sbin", "/sys", "/tmp", "/usr",
    "/var", "/var/log", "/var/run",
}

_VERBOSE = False


# --------------------------------------------------------------------------- #
# Logging / small helpers
# --------------------------------------------------------------------------- #


def log(message: str) -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    try:
        print(f"[{stamp}] {message}", flush=True)
    except OSError:  # pragma: no cover - stdout closed
        pass


def debug(message: str) -> None:
    if _VERBOSE:
        log("DEBUG " + message)


def read_text(path: str, default: str = "") -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return default


def atomic_write_json(path: str, data: Any, mode: int = 0o600) -> None:
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def parse_env_file(path: str) -> Dict[str, str]:
    """Very small .env reader (KEY=VALUE, ignores comments and ``export``)."""
    result: Dict[str, str] = {}
    for raw in read_text(path).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            result[key] = value
    return result


def env_int(env: Dict[str, str], key: str, default: int = 0) -> int:
    try:
        value = int(str(env.get(key, "")).strip())
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


_SIZE_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)\s*$")
_SIZE_UNITS = {
    "": 1,
    "b": 1,
    "kb": 1000,
    "mb": 1000 ** 2,
    "gb": 1000 ** 3,
    "tb": 1000 ** 4,
    "pb": 1000 ** 5,
    "kib": 1024,
    "mib": 1024 ** 2,
    "gib": 1024 ** 3,
    "tib": 1024 ** 4,
    "pib": 1024 ** 5,
    "k": 1024,
    "m": 1024 ** 2,
    "g": 1024 ** 3,
    "t": 1024 ** 4,
}


def parse_size(text: str) -> Optional[int]:
    """Parse sizes like ``12.5MiB``, ``1.2GB`` or ``0B`` into bytes."""
    match = _SIZE_RE.match(text or "")
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2).lower()
    factor = _SIZE_UNITS.get(unit)
    if factor is None:
        return None
    return int(number * factor)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def tail_text(text: str, limit: int = 500) -> str:
    text = (text or "").strip().replace("\n", " | ")
    return text if len(text) <= limit else "…" + text[-limit:]


# --------------------------------------------------------------------------- #
# Subprocess helpers
# --------------------------------------------------------------------------- #


class CmdResult:
    __slots__ = ("rc", "out", "err")

    def __init__(self, rc: int, out: str = "", err: str = "") -> None:
        self.rc = rc
        self.out = out
        self.err = err

    @property
    def text(self) -> str:
        if self.out and self.err:
            sep = "" if self.out.endswith("\n") else "\n"
            return self.out + sep + self.err
        return self.out or self.err


def run_cmd(
    args: Any,
    timeout: float = 10.0,
    input_text: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
) -> CmdResult:
    """Run a command without a shell, capturing stdout/stderr as text."""
    try:
        proc = subprocess.run(
            args,
            input=input_text.encode("utf-8") if input_text is not None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return CmdResult(124, "", "timeout")
    except (OSError, ValueError) as exc:
        return CmdResult(127, "", str(exc))
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    return CmdResult(int(proc.returncode), out, err)


def shell_command(command: str, timeout: float) -> CmdResult:
    shell = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
    return run_cmd([shell, "-lc", command], timeout=timeout)


# --------------------------------------------------------------------------- #
# Host inventory
# --------------------------------------------------------------------------- #


def collect_host_info() -> Dict[str, str]:
    try:
        hostname = socket.gethostname()
    except OSError:
        hostname = "unknown"
    os_name = ""
    try:
        for line in read_text("/etc/os-release").splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip().strip('"')
                break
    except Exception:
        os_name = ""
    if not os_name:
        os_name = f"{platform.system()} {platform.release()}".strip()
    return {
        "hostname": hostname,
        "os": os_name[:120],
        "kernel": platform.release()[:120],
        "arch": platform.machine()[:40],
    }


def detect_local_ip(panel_url: str) -> str:
    """Best-effort local IP address used to reach the panel."""
    host = ""
    try:
        host = urllib.parse.urlsplit(panel_url).hostname or ""
    except ValueError:
        host = ""
    targets: List[Tuple[str, int]] = []
    if host:
        port = 443 if panel_url.startswith("https") else 80
        targets.append((host, port))
    targets.append(("10.255.255.255", 1))
    for target_host, port in targets:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.5)
            sock.connect((target_host, port))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        except OSError:
            continue
        finally:
            sock.close()
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


# --------------------------------------------------------------------------- #
# Panel HTTP client
# --------------------------------------------------------------------------- #


class PanelError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = int(status)
        self.detail = detail or "خطای نامشخص"

    @property
    def transient(self) -> bool:
        return self.status == 0


# --------------------------------------------------------------------------- #
# Traffic accounting
# --------------------------------------------------------------------------- #


class TrafficTracker:
    """Turns raw monotonic counters into a never-decreasing usage total.

    ``total`` is what the panel stores as ``traffic_total``.  It survives
    counter resets (Xray restart / NIC counter wrap) and source switches
    (Xray <-> NIC fallback) because only same-source deltas are added.
    """

    def __init__(self) -> None:
        self.total: Optional[int] = None
        self.last_raw: Optional[int] = None
        self.source = ""
        self.rate = 0.0
        self.ok = False
        self.rate_ts = 0.0
        self._rate_ready = False

    def update(self, raw: int, source: str, now: float) -> None:
        raw = max(0, int(raw))
        if self.total is None:
            # First ever sample: the raw counter is cumulative, usage starts at 0.
            self.total = raw
            self.last_raw = raw
            self.source = source
            self.rate = 0.0
            self.rate_ts = now
            self._rate_ready = False
            self.ok = True
            return
        if source != self.source:
            # Different counter: continue the total but never add a foreign delta.
            self.source = source
            self.last_raw = raw
            self.rate = 0.0
            self.rate_ts = now
            self._rate_ready = False
            self.ok = True
            return
        previous = self.last_raw if self.last_raw is not None else raw
        delta = raw - previous
        if delta < 0:
            # Counter reset (service restart): everything counted now is new usage.
            delta = raw
        self.total += delta
        self.last_raw = raw
        dt = now - self.rate_ts
        if dt > 0:
            instant = delta / dt
            if self._rate_ready and dt <= 15.0:
                self.rate = 0.5 * instant + 0.5 * self.rate
            else:
                self.rate = instant
            self.rate_ts = now
            self._rate_ready = True
        elif dt < 0:
            self.rate_ts = now
        self.ok = True

    def mark_idle(self, now: float) -> None:
        """Node is intentionally not running: keep the last total, rate is 0."""
        self.rate = 0.0
        self.rate_ts = 0.0
        self._rate_ready = False
        self.ok = self.total is not None

    def mark_failed(self) -> None:
        """Sampling failed but the node may still be running."""
        self.rate = 0.0
        self.rate_ts = 0.0
        self._rate_ready = False
        self.ok = self.total is not None

    def restore(self, data: Dict[str, Any]) -> None:
        try:
            total = data.get("total")
            if total is not None:
                self.total = max(0, int(total))
        except (TypeError, ValueError):
            self.total = None
        try:
            last_raw = data.get("last_raw")
            self.last_raw = None if last_raw is None else max(0, int(last_raw))
        except (TypeError, ValueError):
            self.last_raw = None
        self.source = str(data.get("source") or "")
        self.rate = 0.0
        self.rate_ts = 0.0
        self._rate_ready = False
        self.ok = self.total is not None

    def snapshot(self) -> Dict[str, Any]:
        return {"total": self.total, "last_raw": self.last_raw, "source": self.source}


def parse_xray_stats(text: str) -> int:
    """Sum all ``user>>>...>>>traffic>>>...`` counters from statsquery JSON."""
    data = json.loads((text or "").strip() or "{}")
    if not isinstance(data, dict):
        raise ValueError("unexpected stats output")
    items = data.get("stat")
    if items is None:
        items = data.get("stats")
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError("unexpected stats list")
    total = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        if not name.startswith("user>>>") or ">>>traffic>>>" not in name:
            continue
        try:
            value = int(float(item.get("value") or 0))
        except (TypeError, ValueError):
            continue
        if value > 0:
            total += value
    return total


# --------------------------------------------------------------------------- #
# Host samplers (CPU, network, disk, cgroup)
# --------------------------------------------------------------------------- #


class CpuSampler:
    def __init__(self) -> None:
        self._prev: Optional[Tuple[int, int]] = None

    @staticmethod
    def _read() -> Optional[Tuple[int, int]]:
        try:
            with open("/proc/stat", "r", encoding="ascii", errors="replace") as fh:
                line = fh.readline()
        except OSError:
            return None
        parts = line.split()
        if not parts or parts[0] != "cpu" or len(parts) < 5:
            return None
        try:
            values = [int(x) for x in parts[1:9]]
        except ValueError:
            return None
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        return sum(values), idle

    def sample(self) -> Optional[float]:
        current = self._read()
        if current is None:
            return None
        previous, self._prev = self._prev, current
        if previous is None:
            return 0.0
        total_delta = current[0] - previous[0]
        idle_delta = current[1] - previous[1]
        if total_delta <= 0:
            return 0.0
        pct = 100.0 * (total_delta - idle_delta) / total_delta
        return round(clamp(pct, 0.0, 100.0), 2)


_IFACE_SKIP_PREFIXES = (
    "lo", "docker", "veth", "br-", "virbr", "tun", "tap", "wg", "xray", "zt",
    "tailscale", "sit", "ip6tnl", "kube", "cni", "flannel", "dummy", "nlmon",
    "ifb", "vxlan", "genev", "podman",
)
_IFACE_OK_PREFIXES = ("eth", "en", "wl", "ww", "bond", "em", "ib", "venet")


def _read_proc_net_dev() -> List[Tuple[str, int, int]]:
    result: List[Tuple[str, int, int]] = []
    try:
        with open("/proc/net/dev", "r", encoding="ascii", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return result
    for line in lines:
        if ":" not in line:
            continue
        name, data = line.split(":", 1)
        name = name.strip()
        fields = data.split()
        if len(fields) < 16:
            continue
        try:
            rx = int(fields[0])
            tx = int(fields[8])
        except ValueError:
            continue
        result.append((name, rx, tx))
    return result


def _select_interfaces() -> List[str]:
    entries = _read_proc_net_dev()
    names = [name for name, _, _ in entries]
    if not names:
        return []
    chosen: List[str] = []
    for name in names:
        if any(name.startswith(prefix) for prefix in _IFACE_SKIP_PREFIXES):
            continue
        has_device = os.path.exists(f"/sys/class/net/{name}/device")
        if has_device or name.startswith(_IFACE_OK_PREFIXES):
            chosen.append(name)
    if not chosen:
        chosen = [n for n in names if not any(n.startswith(p) for p in _IFACE_SKIP_PREFIXES)]
    if not chosen:
        chosen = [n for n in names if n != "lo"]
    return chosen


class NetSampler:
    """Sums RX/TX bytes over physical interfaces and derives rates."""

    def __init__(self) -> None:
        self._ifaces: List[str] = []
        self._ifaces_at = 0.0
        self._prev: Optional[Tuple[int, int, float]] = None
        self.snapshot: Dict[str, float] = {
            "rx_total": 0, "tx_total": 0, "rx_rate": 0.0, "tx_rate": 0.0,
        }

    def _refresh_ifaces(self, now: float) -> None:
        if self._ifaces and now - self._ifaces_at < 60.0:
            return
        self._ifaces = _select_interfaces()
        self._ifaces_at = now

    def sample(self, now: float) -> Dict[str, float]:
        if not os.path.exists("/proc/net/dev"):
            return self.snapshot
        self._refresh_ifaces(now)
        entries = _read_proc_net_dev()
        if not entries:
            return self.snapshot
        wanted = set(self._ifaces)
        rx_total = 0
        tx_total = 0
        matched = False
        for name, rx, tx in entries:
            if name in wanted:
                rx_total += rx
                tx_total += tx
                matched = True
        if not matched:
            return self.snapshot
        rx_rate = 0.0
        tx_rate = 0.0
        if self._prev is not None:
            prev_rx, prev_tx, prev_ts = self._prev
            dt = now - prev_ts
            if dt > 0:
                d_rx = rx_total - prev_rx
                d_tx = tx_total - prev_tx
                if d_rx < 0:
                    d_rx = 0
                if d_tx < 0:
                    d_tx = 0
                rx_rate = d_rx / dt
                tx_rate = d_tx / dt
        self._prev = (rx_total, tx_total, now)
        self.snapshot = {
            "rx_total": rx_total,
            "tx_total": tx_total,
            "rx_rate": round(rx_rate, 1),
            "tx_rate": round(tx_rate, 1),
        }
        return self.snapshot


def disk_usage(path: str) -> Tuple[Optional[int], Optional[int]]:
    try:
        st = os.statvfs(path)
    except (OSError, AttributeError):
        return None, None
    total = int(st.f_blocks * st.f_frsize)
    free = int(st.f_bfree * st.f_frsize)
    return max(0, total - free), total


def read_meminfo() -> Dict[str, int]:
    values: Dict[str, int] = {}
    for line in read_text("/proc/meminfo").splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.split()
        if not parts:
            continue
        try:
            values[key.strip()] = int(parts[0]) * 1024
        except ValueError:
            continue
    return values


def read_uptime() -> Optional[int]:
    try:
        return int(float(read_text("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        return None


def read_loadavg() -> Tuple[Optional[float], Optional[float], Optional[float]]:
    try:
        load1, load5, load15 = os.getloadavg()
        return round(load1, 2), round(load5, 2), round(load15, 2)
    except (OSError, AttributeError):
        pass
    parts = read_text("/proc/loadavg").split()
    try:
        return round(float(parts[0]), 2), round(float(parts[1]), 2), round(float(parts[2]), 2)
    except (ValueError, IndexError):
        return None, None, None


def _read_first_int(path: str) -> Optional[int]:
    text = read_text(path).strip()
    if not text:
        return None
    try:
        return int(text.split()[0])
    except (ValueError, IndexError):
        return None


def _read_key_from_stat(path: str, key: str) -> Optional[int]:
    for line in read_text(path).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == key:
            try:
                return int(parts[1])
            except ValueError:
                return None
    return None


class CgroupSampler:
    """Reads CPU / memory / PID counters of a systemd unit from cgroupfs."""

    def __init__(self, unit: str) -> None:
        self.unit = unit
        self.cgroup = ""
        self.path = ""
        self.version = 2
        self._last_cpu: Optional[Tuple[int, float]] = None  # (usage_usec, monotonic)

    def _resolve(self) -> bool:
        if not self.unit or not os.path.isdir("/sys/fs/cgroup"):
            return False
        res = run_cmd(["systemctl", "show", "-p", "ControlGroup", "--value", self.unit], timeout=4)
        cg = res.out.strip()
        if res.rc != 0 or not cg:
            return False
        self.cgroup = cg
        is_v2 = os.path.exists("/sys/fs/cgroup/cgroup.controllers")
        candidate = "/sys/fs/cgroup" + cg
        if is_v2 and os.path.isdir(candidate):
            self.path = candidate
            self.version = 2
            return True
        if not is_v2:
            for sub in ("cpu,cpuacct", "cpuacct,cpu", "cpuacct"):
                p = "/sys/fs/cgroup/" + sub + cg
                if os.path.isdir(p):
                    self.path = p
                    self.version = 1
                    return True
        if os.path.isdir(candidate):
            self.path = candidate
            self.version = 2 if os.path.exists(os.path.join(candidate, "cpu.stat")) else 1
            return True
        self.path = ""
        return False

    def _cpu_usec(self) -> Optional[int]:
        if self.version == 2:
            return _read_key_from_stat(os.path.join(self.path, "cpu.stat"), "usage_usec")
        nanos = _read_first_int(os.path.join(self.path, "cpuacct.usage"))
        return None if nanos is None else nanos // 1000

    def _memory(self) -> Tuple[Optional[int], Optional[int]]:
        if self.version == 2:
            current = _read_first_int(os.path.join(self.path, "memory.current"))
            maximum_raw = read_text(os.path.join(self.path, "memory.max")).strip()
            maximum = int(maximum_raw) if maximum_raw.isdigit() else None
            if current is not None:
                inactive_file = _read_key_from_stat(os.path.join(self.path, "memory.stat"), "inactive_file") or 0
                current = max(0, current - inactive_file)
            return current, maximum
        root = "/sys/fs/cgroup/memory" + self.cgroup
        current = _read_first_int(os.path.join(root, "memory.usage_in_bytes"))
        maximum_raw = read_text(os.path.join(root, "memory.limit_in_bytes")).strip()
        maximum = int(maximum_raw) if maximum_raw.isdigit() else None
        if maximum is not None and maximum > 10 ** 15:
            maximum = None
        return current, maximum

    def _pids(self) -> Optional[int]:
        if self.version == 2:
            return _read_first_int(os.path.join(self.path, "pids.current"))
        return _read_first_int("/sys/fs/cgroup/pids" + self.cgroup + "/pids.current")

    def sample(self, monotonic_now: float) -> Dict[str, Any]:
        if not self.path or not os.path.isdir(self.path):
            self.path = ""
            if not self._resolve():
                return {}
        result: Dict[str, Any] = {}
        usage = self._cpu_usec()
        if usage is not None:
            cpu_pct = 0.0
            if self._last_cpu is not None:
                prev_usage, prev_ts = self._last_cpu
                dt = monotonic_now - prev_ts
                d_usage = usage - prev_usage
                if dt > 0 and d_usage >= 0:
                    cpu_pct = round(100.0 * (d_usage / 1_000_000.0) / dt, 2)
            self._last_cpu = (usage, monotonic_now)
            result["cpu_pct"] = cpu_pct
        memory, limit = self._memory()
        if memory is not None:
            result["mem_bytes"] = memory
            result["mem_limit_bytes"] = limit
        pids = self._pids()
        if pids is not None:
            result["pids"] = pids
        return result

    def reset(self) -> None:
        self._last_cpu = None

# --------------------------------------------------------------------------- #
# /proc inspection helpers (port discovery for Xray's random API port)
# --------------------------------------------------------------------------- #


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _iter_proc_pids() -> List[str]:
    try:
        return [entry for entry in os.listdir("/proc") if entry.isdigit()]
    except OSError:
        return []


def _proc_cmdline(pid: str) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            raw = fh.read()
    except OSError:
        return ""
    return raw.replace(b"\x00", b" ").decode("utf-8", "replace").strip()


def _listening_ports_for_pids(pids: Iterable[str]) -> List[int]:
    """Return TCP ports in LISTEN state owned by the given PIDs."""
    inodes = set()
    for pid in pids:
        fd_dir = f"/proc/{pid}/fd"
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(f"{fd_dir}/{fd}")
            except OSError:
                continue
            if target.startswith("socket:[") and target.endswith("]"):
                inodes.add(target[8:-1])
    if not inodes:
        return []
    ports: List[int] = []
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(path, "r", encoding="ascii", errors="replace") as fh:
                lines = fh.read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) < 10:
                continue
            if parts[3] != "0A" or parts[9] not in inodes:
                continue
            try:
                port = int(parts[1].rsplit(":", 1)[1], 16)
            except (ValueError, IndexError):
                continue
            if 0 < port < 65536 and port not in ports:
                ports.append(port)
    return ports


def listening_ports_in_container(container_id: str) -> List[int]:
    """Listening ports of xray processes belonging to a Docker container."""
    if not container_id or not os.path.isdir("/proc"):
        return []
    full = container_id.strip()
    short = full[:12]
    xray_pids: List[str] = []
    for pid in _iter_proc_pids():
        cg = read_text(f"/proc/{pid}/cgroup")
        if not cg:
            continue
        if full not in cg and short not in cg:
            continue
        if "xray" in _proc_cmdline(pid).lower():
            xray_pids.append(pid)
    if not xray_pids:
        return []
    return _listening_ports_for_pids(xray_pids)


def listening_ports_for_substring(needle: str) -> List[int]:
    """Listening ports of host xray processes whose cmdline contains *needle*."""
    if not needle or not os.path.isdir("/proc"):
        return []
    lowered = needle.lower()
    pids: List[str] = []
    for pid in _iter_proc_pids():
        cmd = _proc_cmdline(pid).lower()
        if lowered in cmd and "xray" in cmd:
            pids.append(pid)
    return _listening_ports_for_pids(pids)


def _parse_xray_version(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        match = re.search(r"Xray\s+[0-9][^\s,)]*", line)
        if match:
            return match.group(0)[:80]
        return line[:80]
    return ""


# --------------------------------------------------------------------------- #
# Node model
# --------------------------------------------------------------------------- #


class Node:
    def __init__(self, key: str, kind: str, name: str, mode: str) -> None:
        self.key = key
        self.kind = kind
        self.name = name
        self.mode = mode  # "docker" | "binary"
        self.service_name = ""
        self.container_name = ""
        self.container_id = ""
        self.app_dir = ""
        self.data_dir = ""
        self.service_port = 0
        self.api_port = 0
        self.env_api_port = 0

        self.version = ""
        self.xray_version = ""
        self.version_at = 0.0

        self.state = "unknown"
        self.auto_stopped = False
        self.stop_reason = ""
        self.manual_stop = False

        self.traffic = TrafficTracker()
        self.stats_port = 0
        self.last_port_scan = 0.0

        self.cpu_pct: Optional[float] = None
        self.mem_bytes: Optional[int] = None
        self.mem_limit_bytes: Optional[int] = None
        self.pids: Optional[int] = None
        self.disk_bytes: Optional[int] = None
        self.disk_at = 0.0

        self.cgroup: Optional[CgroupSampler] = None

    def update_meta(self, meta: Dict[str, Any]) -> None:
        container_changed = (
            str(meta.get("container_name") or "") != self.container_name
            or str(meta.get("container_id") or "") != self.container_id
        )
        self.service_name = str(meta.get("service_name") or "")
        self.container_name = str(meta.get("container_name") or "")
        self.container_id = str(meta.get("container_id") or "")
        self.app_dir = str(meta.get("app_dir") or "")
        self.data_dir = str(meta.get("data_dir") or "")
        self.service_port = int(meta.get("service_port") or 0)
        self.api_port = int(meta.get("api_port") or 0)
        self.env_api_port = int(meta.get("env_api_port") or 0)
        if container_changed:
            self.stats_port = 0
            self.last_port_scan = 0.0
        if self.mode == "binary":
            if self.service_name:
                if self.cgroup is None or self.cgroup.unit != self.service_name:
                    self.cgroup = CgroupSampler(self.service_name)
            else:
                self.cgroup = None

    def meta(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "name": self.name,
            "mode": self.mode,
            "service_name": self.service_name,
            "container_name": self.container_name,
            "container_id": self.container_id,
            "app_dir": self.app_dir,
            "data_dir": self.data_dir,
            "service_port": self.service_port,
            "api_port": self.api_port,
            "env_api_port": self.env_api_port,
        }


# --------------------------------------------------------------------------- #
# The agent
# --------------------------------------------------------------------------- #


class Agent:
    def __init__(
        self,
        config_path: str = DEFAULT_CONFIG_PATH,
        state_dir: Optional[str] = None,
        opt_dir: Optional[str] = None,
        once: bool = False,
        register_only: bool = False,
    ) -> None:
        self.config_path = config_path
        cfg: Dict[str, Any] = {}
        try:
            loaded = json.loads(read_text(config_path, "") or "{}")
            if isinstance(loaded, dict):
                cfg = loaded
        except ValueError:
            cfg = {}
        self.cfg = cfg
        self.panel_url = str(cfg.get("panel_url") or "").strip().rstrip("/")
        self.enroll_token = str(cfg.get("token") or "").strip()
        self.agent_token = str(cfg.get("agent_token") or "").strip()
        self.insecure = bool(cfg.get("insecure"))
        try:
            self.server_id = int(cfg.get("server_id") or 0)
        except (TypeError, ValueError):
            self.server_id = 0
        self.push_interval = clamp(
            _to_float(cfg.get("push_interval"), DEFAULT_PUSH_INTERVAL),
            MIN_PUSH_INTERVAL,
            MAX_PUSH_INTERVAL,
        )
        self.sample_interval = clamp(
            _to_float(cfg.get("sample_interval"), DEFAULT_SAMPLE_INTERVAL),
            MIN_SAMPLE_INTERVAL,
            MAX_SAMPLE_INTERVAL,
        )
        self.state_dir = state_dir or str(cfg.get("state_dir") or DEFAULT_STATE_DIR)
        self.opt_dir = opt_dir or str(cfg.get("opt_dir") or "/opt")
        self.systemd_dir = str(cfg.get("systemd_dir") or "/etc/systemd/system")
        self.once = once
        self.register_only = register_only

        self.host_info = collect_host_info()
        self.local_ip = detect_local_ip(self.panel_url)
        self.ssl_context = (
            ssl._create_unverified_context() if self.insecure else ssl.create_default_context()
        )

        self.time_offset = 0.0
        self.nodes: Dict[str, Node] = {}
        self.policies: Dict[str, Dict[str, Any]] = {}
        self.nodes_lock = threading.RLock()
        self.action_lock = threading.Lock()
        self._deleting_keys: set = set()
        self.state_lock = threading.RLock()
        self.stop_event = threading.Event()
        self.wake = threading.Event()
        self.command_queue: "queue.Queue[Optional[Dict[str, Any]]]" = queue.Queue()

        self.discovery_ok = False
        self.last_discovery = 0.0
        self.last_discovery_attempt = 0.0
        self.exit_after_result = False

        self.saved_state: Dict[str, Any] = {}
        self.state_dirty = False
        self._last_state_save = 0.0
        self.cpu = CpuSampler()
        self.net = NetSampler()
        self._node_stats_at = 0.0
        self._node_stats_cache: Dict[str, Dict[str, Any]] = {}
        self._docker_err_logged = 0.0
        self._last_401_log = 0.0
        self._load_state()

    # -- time / state persistence ------------------------------------------ #

    def now(self) -> float:
        return time.time() + self.time_offset

    def _state_path(self) -> str:
        return os.path.join(self.state_dir, "state.json")

    def _load_state(self) -> None:
        raw = read_text(self._state_path(), "")
        if not raw:
            return
        try:
            data = json.loads(raw)
        except ValueError:
            return
        nodes = data.get("nodes") if isinstance(data, dict) else None
        if isinstance(nodes, dict):
            self.saved_state = {str(k): v for k, v in nodes.items() if isinstance(v, dict)}

    def _restore_node_state(self, node: Node) -> None:
        saved = self.saved_state.get(node.key)
        if not isinstance(saved, dict):
            return
        node.auto_stopped = bool(saved.get("auto_stopped"))
        node.stop_reason = str(saved.get("stop_reason") or "")
        node.manual_stop = bool(saved.get("manual_stop"))
        tracker_state = saved.get("traffic")
        if isinstance(tracker_state, dict):
            node.traffic.restore(tracker_state)
        if node.traffic.total is not None:
            log(f"restored state for {node.key}: used_total={node.traffic.total} auto_stopped={node.auto_stopped}")

    def save_state(self, force: bool = False) -> None:
        with self.state_lock:
            if not force and not self.state_dirty:
                return
            now = time.time()
            merged: Dict[str, Any] = {}
            for key, saved in self.saved_state.items():
                if not isinstance(saved, dict):
                    continue
                ts = _to_float(saved.get("ts"), 0.0)
                if ts and now - ts <= STATE_KEEP_SECONDS:
                    merged[key] = saved
            with self.nodes_lock:
                live = list(self.nodes.values())
            for node in live:
                merged[node.key] = {
                    "auto_stopped": bool(node.auto_stopped),
                    "stop_reason": node.stop_reason or "",
                    "manual_stop": bool(node.manual_stop),
                    "traffic": node.traffic.snapshot(),
                    "ts": int(now),
                }
            self.saved_state = merged
            try:
                atomic_write_json(
                    self._state_path(),
                    {"version": 1, "saved_at": int(now), "nodes": merged},
                    0o600,
                )
                self.state_dirty = False
            except OSError as exc:
                log(f"could not save state: {exc}")

    def _persist_config(self) -> None:
        updated = dict(self.cfg)
        updated["agent_token"] = self.agent_token
        updated["server_id"] = int(self.server_id)
        try:
            atomic_write_json(self.config_path, updated, 0o600)
            self.cfg = updated
        except OSError as exc:
            log(f"could not write config {self.config_path}: {exc}")

    # -- panel HTTP -------------------------------------------------------- #

    def http_post(
        self,
        path: str,
        body: Dict[str, Any],
        token: Optional[str] = None,
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        url = self.panel_url + path
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=payload, method="POST")
        request.add_header("Content-Type", "application/json")
        request.add_header("User-Agent", f"nodeguard-agent/{AGENT_VERSION}")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=self.ssl_context) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raw_err = ""
            try:
                raw_err = exc.read().decode("utf-8", "replace")
            except Exception:
                raw_err = ""
            detail: Any = ""
            try:
                parsed = json.loads(raw_err)
                if isinstance(parsed, dict):
                    detail = parsed.get("detail") or ""
            except ValueError:
                detail = raw_err[:200]
            if not isinstance(detail, str):
                detail = json.dumps(detail, ensure_ascii=False)
            raise PanelError(exc.code, detail or str(exc.reason or ""))
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError, ssl.SSLError) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise PanelError(0, str(reason))
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            raise PanelError(0, "پاسخ نامعتبر از پنل دریافت شد")
        if not isinstance(data, dict):
            raise PanelError(0, "پاسخ نامعتبر از پنل دریافت شد")
        return data

    def http_get_text(self, path: str, timeout: float = 20.0) -> str:
        url = self.panel_url + path
        request = urllib.request.Request(url, method="GET")
        request.add_header("User-Agent", f"nodeguard-agent/{AGENT_VERSION}")
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=self.ssl_context) as response:
                return response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            raise PanelError(exc.code, f"HTTP {exc.code}")
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError, ssl.SSLError) as exc:
            reason = getattr(exc, "reason", None) or exc
            raise PanelError(0, str(reason))

    def _apply_timing(self, data: Dict[str, Any]) -> None:
        push = _to_float(data.get("push_interval"), 0.0)
        if push > 0:
            self.push_interval = clamp(push, MIN_PUSH_INTERVAL, MAX_PUSH_INTERVAL)
        sample = _to_float(data.get("sample_interval"), 0.0)
        if sample > 0:
            self.sample_interval = clamp(sample, MIN_SAMPLE_INTERVAL, MAX_SAMPLE_INTERVAL)

    def _apply_server_time(self, value: Any) -> None:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 1_000_000_000:
            self.time_offset = float(value) - time.time()

    def register(self) -> None:
        if not self.enroll_token:
            raise PanelError(0, "توکن نصب در تنظیمات ایجنت نیست؛ اسکریپت نصب را دوباره با --token اجرا کنید.")
        body: Dict[str, Any] = {"token": self.enroll_token, "agent_version": AGENT_VERSION}
        body.update(self.host_info)
        body["local_ip"] = self.local_ip
        data = self.http_post("/api/agent/register", body, timeout=20.0)
        token = str(data.get("agent_token") or "")
        if not token:
            raise PanelError(0, "پاسخ ثبت‌نام توکن ایجنت نداشت")
        self.agent_token = token
        try:
            self.server_id = int(data.get("server_id") or 0)
        except (TypeError, ValueError):
            pass
        self._apply_timing(data)
        self._apply_server_time(data.get("server_time"))
        self._persist_config()
        log(f"registered with panel: server_id={self.server_id} name={data.get('name') or ''}")

    # -- discovery --------------------------------------------------------- #

    @staticmethod
    def _installed_units() -> set:
        units: set = set()
        res = run_cmd(["systemctl", "list-unit-files", "--type=service", "--no-legend", "--plain"], timeout=8)
        if res.rc == 0:
            for line in res.out.splitlines():
                parts = line.split()
                if parts:
                    units.add(parts[0])
        return units

    @staticmethod
    def _unit_available(units: set, unit: str) -> bool:
        if not unit:
            return False
        if unit in units:
            return True
        for directory in ("/etc/systemd/system", "/run/systemd/system", "/usr/lib/systemd/system", "/lib/systemd/system"):
            if os.path.exists(os.path.join(directory, unit)):
                return True
        return False

    def _docker_node_meta(
        self, cname: str, image: str, project: str, workdir: str, cid: str, units: set
    ) -> Optional[Dict[str, Any]]:
        low = (image or "").lower()
        if "pasarguard/node" in low:
            kind = "pasarguard"
        elif "rebecca" in low and "node" in low:
            kind = "rebecca"
        else:
            return None

        opt_prefix = self.opt_dir.rstrip("/") + "/"
        name = (project or "").strip()
        if not name and workdir:
            wd = workdir.rstrip("/")
            if wd.startswith(opt_prefix):
                name = os.path.basename(wd)
        if not name and cname:
            name = cname
            if not os.path.isdir(os.path.join(self.opt_dir, name)):
                for suffix in ("-node", "-service"):
                    if name.endswith(suffix) and os.path.isdir(os.path.join(self.opt_dir, name[: -len(suffix)])):
                        name = name[: -len(suffix)]
                        break
        name = re.sub(r"[^A-Za-z0-9_.-]", "", name or "")
        if not name:
            return None
        if workdir and workdir.rstrip("/").startswith(opt_prefix):
            app_dir = workdir.rstrip("/")
        else:
            app_dir = os.path.join(self.opt_dir, name)
        env = parse_env_file(os.path.join(app_dir, ".env"))
        env_api_port = env_int(env, "XRAY_API_PORT", 0)
        data_dir = (env.get("REBECCA_DATA_DIR") or "").strip() or f"/var/lib/{name}"

        if kind == "pasarguard":
            candidate = f"{name}-service.service"
            service_name = candidate if self._unit_available(units, candidate) else ""
            service_port = env_int(env, "SERVICE_PORT", 0)
            api_port = env_int(env, "API_PORT", 0)
        else:
            service_name = ""
            for candidate in (f"{name}.service", f"{name}-service.service"):
                if self._unit_available(units, candidate):
                    service_name = candidate
                    break
            service_port = env_int(env, "SERVICE_PORT", 0)
            api_port = env_api_port
        return {
            "kind": kind,
            "name": name,
            "mode": "docker",
            "service_name": service_name,
            "container_name": cname,
            "container_id": cid,
            "app_dir": app_dir,
            "data_dir": data_dir,
            "service_port": service_port,
            "api_port": api_port,
            "env_api_port": env_api_port,
        }

    def _scan_rebecca_binary(self, units: set) -> Dict[str, Dict[str, Any]]:
        descs: Dict[str, Dict[str, Any]] = {}
        opt = self.opt_dir
        try:
            entries = sorted(os.listdir(opt))
        except OSError:
            return descs
        for entry in entries:
            app_dir = os.path.join(opt, entry)
            if not os.path.isdir(app_dir):
                continue
            bin_path = os.path.join(app_dir, "bin", "rebecca-node")
            mode_text = read_text(os.path.join(app_dir, ".install-mode")).strip().lower()
            looks_binary = (
                os.path.isfile(bin_path)
                or mode_text == "binary"
                or ("binary" in mode_text and "rebecca" in mode_text)
            )
            if not looks_binary:
                continue
            name = re.sub(r"[^A-Za-z0-9_.-]", "", entry)
            if not name:
                continue
            key = f"rebecca:{name}"
            if key in descs:
                continue
            env = parse_env_file(os.path.join(app_dir, ".env"))
            data_dir = (env.get("REBECCA_DATA_DIR") or "").strip() or f"/var/lib/{name}"
            unit = f"{name}.service"
            service_name = unit if self._unit_available(units, unit) else ""
            descs[key] = {
                "kind": "rebecca",
                "name": name,
                "mode": "binary",
                "service_name": service_name,
                "container_name": "",
                "container_id": "",
                "app_dir": app_dir,
                "data_dir": data_dir,
                "service_port": env_int(env, "SERVICE_PORT", 0),
                "api_port": env_int(env, "XRAY_API_PORT", 0),
                "env_api_port": env_int(env, "XRAY_API_PORT", 0),
            }
        return descs

    def _apply_discovery(self, descs: Dict[str, Dict[str, Any]]) -> List[Node]:
        new_nodes: List[Node] = []
        with self.nodes_lock:
            for key, meta in descs.items():
                if key in self._deleting_keys:
                    continue
                node = self.nodes.get(key)
                if node is None:
                    node = Node(key=key, kind=meta["kind"], name=meta["name"], mode=meta["mode"])
                    node.update_meta(meta)
                    self._restore_node_state(node)
                    self.nodes[key] = node
                    new_nodes.append(node)
                    log(f"discovered node {key} (mode={meta['mode']}, app_dir={meta.get('app_dir', '')})")
                else:
                    node.update_meta(meta)
            for key in [k for k in self.nodes if k not in descs]:
                self.nodes.pop(key, None)
                log(f"node no longer present: {key}")
        return new_nodes

    def run_discovery(self) -> bool:
        now = time.time()
        self.last_discovery_attempt = now
        units = self._installed_units()
        descs: Dict[str, Dict[str, Any]] = {}
        docker_ok = True
        docker_bin = shutil.which("docker")
        if docker_bin:
            res = run_cmd(
                [docker_bin, "ps", "-a", "--no-trunc", "--format", DOCKER_PS_FORMAT],
                timeout=20.0,
            )
            if res.rc != 0:
                docker_ok = False
                if now - self._docker_err_logged > 300.0:
                    self._docker_err_logged = now
                    log(f"docker ps failed: {tail_text(res.err or res.out)}")
            else:
                for line in res.out.splitlines():
                    parts = line.split("\t")
                    if len(parts) < 6:
                        continue
                    cname, image, _cstate, project, workdir, cid = (p.strip() for p in parts[:6])
                    meta = self._docker_node_meta(cname, image, project, workdir, cid, units)
                    if meta:
                        descs[f"{meta['kind']}:{meta['name']}"] = meta
        if not docker_ok:
            # Docker daemon unreachable: keep previously known Docker nodes so the
            # panel does not mark them missing because of a transient failure.
            with self.nodes_lock:
                for node in self.nodes.values():
                    if node.mode == "docker":
                        descs[node.key] = node.meta()
        for key, meta in self._scan_rebecca_binary(units).items():
            descs.setdefault(key, meta)

        new_nodes = self._apply_discovery(descs)
        for node in new_nodes:
            try:
                self.enrich_version(node)
            except Exception as exc:  # pragma: no cover - best effort
                debug(f"version enrichment failed for {node.key}: {exc}")
        self.last_discovery = now
        self.discovery_ok = docker_ok
        return docker_ok

    # -- enrichment (version / xray / disk size) --------------------------- #

    def _xray_binary(self, node: Node) -> str:
        candidates = [
            os.path.join(node.data_dir, "xray-core", "xray") if node.data_dir else "",
            os.path.join(node.app_dir, "xray-core", "xray") if node.app_dir else "",
            os.path.join(node.app_dir, "bin", "xray") if node.app_dir else "",
        ]
        for candidate in candidates:
            if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
        return ""

    def enrich_version(self, node: Node) -> None:
        now = time.time()
        try:
            if node.mode == "docker" and node.container_name:
                res = run_cmd(["docker", "inspect", "-f", "{{.Config.Image}}", node.container_name], timeout=6)
                image = res.out.strip() if res.rc == 0 else ""
                res2 = run_cmd(
                    [
                        "docker", "inspect", "-f",
                        '{{index .Config.Labels "org.opencontainers.image.version"}}',
                        node.container_name,
                    ],
                    timeout=6,
                )
                version = res2.out.strip() if res2.rc == 0 else ""
                if not version and image:
                    last = image.rsplit("/", 1)[-1]
                    version = last.split(":", 1)[1] if ":" in last else last
                if version:
                    node.version = version[:120]
                if node.state == "running" and (
                    not node.xray_version or now - node.version_at > VERSION_REFRESH
                ):
                    xres = run_cmd(["docker", "exec", node.container_name, DOCKER_XRAY_BIN, "version"], timeout=8)
                    parsed = _parse_xray_version(xres.out if xres.rc == 0 else "")
                    if parsed:
                        node.xray_version = parsed
            elif node.mode == "binary":
                release_raw = read_text(os.path.join(node.app_dir, ".binary-release.json"), "")
                if release_raw:
                    try:
                        data = json.loads(release_raw)
                        if isinstance(data, dict):
                            for key in ("version", "tag_name", "tag", "release", "name"):
                                value = data.get(key)
                                if value:
                                    node.version = str(value)[:120]
                                    break
                    except ValueError:
                        pass
                xbin = self._xray_binary(node)
                if xbin and (not node.xray_version or now - node.version_at > VERSION_REFRESH):
                    xres = run_cmd([xbin, "version"], timeout=8)
                    parsed = _parse_xray_version(xres.out if xres.rc == 0 else "")
                    if parsed:
                        node.xray_version = parsed
        finally:
            node.version_at = now

    def enrich_disk(self, node: Node) -> None:
        now = time.time()
        node.disk_at = now
        data_dir = node.data_dir
        if not data_dir or not os.path.isdir(data_dir):
            return
        res = run_cmd(["du", "-sb", data_dir], timeout=25.0)
        if res.rc == 0:
            try:
                node.disk_bytes = max(0, int(res.out.split()[0]))
            except (ValueError, IndexError):
                pass

    # -- traffic sampling -------------------------------------------------- #

    def _stats_query(self, node: Node, port: int, timeout: float = 3.0) -> Optional[int]:
        base = ["api", "statsquery", f"--server=127.0.0.1:{port}", "-pattern", "user>>>"]
        if node.mode == "docker":
            if not node.container_name:
                return None
            args = ["docker", "exec", node.container_name, DOCKER_XRAY_BIN] + base
        else:
            xbin = self._xray_binary(node)
            if not xbin:
                return None
            args = [xbin] + base
        res = run_cmd(args, timeout=timeout)
        if res.rc != 0:
            debug(f"stats query {node.key} port {port} failed: {tail_text(res.err or res.out, 160)}")
            return None
        try:
            return parse_xray_stats(res.out)
        except (ValueError, TypeError) as exc:
            debug(f"stats parse {node.key} port {port}: {exc}")
            return None

    def _discover_stats_ports(self, node: Node) -> List[int]:
        ports: List[int] = []

        def add(port: Any) -> None:
            try:
                value = int(port)
            except (TypeError, ValueError):
                return
            if 0 < value < 65536 and value not in ports:
                ports.append(value)

        if node.env_api_port:
            add(node.env_api_port)
        if node.mode == "docker":
            for port in listening_ports_in_container(node.container_id):
                add(port)
            # PasarGuard's API_PORT is the node gRPC service, not Xray's stats
            # API (which is discovered from the running xray process above).
            if node.kind == "rebecca" and node.api_port:
                add(node.api_port)
        else:
            if node.data_dir:
                for port in listening_ports_for_substring(os.path.join(node.data_dir, "xray-core", "xray")):
                    add(port)
            if node.api_port:
                add(node.api_port)
            add(10085)
        return ports

    def _query_xray_total(self, node: Node, now: float) -> Optional[int]:
        if node.stats_port:
            total = self._stats_query(node, node.stats_port)
            if total is not None:
                return total
            node.stats_port = 0
            node.last_port_scan = 0.0
        if now - node.last_port_scan < PORT_SCAN_COOLDOWN:
            return None
        node.last_port_scan = now
        for port in self._discover_stats_ports(node):
            total = self._stats_query(node, port)
            if total is not None:
                node.stats_port = port
                log(f"xray stats API for {node.key}: 127.0.0.1:{port}")
                return total
        return None

    def sample_network(self, now: float) -> Dict[str, float]:
        return self.net.sample(now)

    def sample_traffic_all(self, now: float) -> None:
        with self.nodes_lock:
            nodes = list(self.nodes.values())
        single = len(nodes) == 1
        net = self.net.snapshot
        for node in nodes:
            try:
                if node.state != "running":
                    node.traffic.mark_idle(now)
                    continue
                raw = self._query_xray_total(node, now)
                if raw is not None:
                    node.traffic.update(raw, "xray", now)
                    continue
                if single and net:
                    nic_raw = int(net.get("rx_total", 0)) + int(net.get("tx_total", 0))
                    node.traffic.update(nic_raw, "nic", now)
                else:
                    node.traffic.mark_failed()
            except Exception as exc:  # pragma: no cover - defensive
                debug(f"traffic sample {node.key}: {type(exc).__name__}: {exc}")
                node.traffic.mark_failed()

    # -- state refresh ----------------------------------------------------- #

    @staticmethod
    def _map_docker_state(value: str) -> str:
        value = (value or "").strip().lower()
        if value == "running":
            return "running"
        if value in ("restarting", "paused", "removing"):
            return value
        if value in ("created", "exited", "dead"):
            return "stopped"
        return value or "unknown"

    @staticmethod
    def _map_systemd_state(value: str) -> str:
        value = (value or "").strip().lower()
        mapping = {
            "active": "running",
            "reloading": "running",
            "activating": "starting",
            "deactivating": "stopping",
            "inactive": "stopped",
            "failed": "stopped",
            "dead": "stopped",
        }
        return mapping.get(value, value or "unknown")

    def _binary_state(self, unit: str) -> Optional[str]:
        if not unit:
            return None
        res = run_cmd(["systemctl", "is-active", unit], timeout=5)
        lines = [line.strip() for line in res.out.splitlines() if line.strip()]
        if not lines:
            err = (res.err or "").strip().lower()
            if "could not be found" in err or "not-found" in err:
                return None
            return None
        return self._map_systemd_state(lines[0])

    @staticmethod
    def _set_node_state(node: Node, state: Optional[str]) -> None:
        if not state:
            return
        if state != node.state:
            if node.state == "running" and state != "running" and node.cgroup is not None:
                node.cgroup.reset()
            node.state = state

    def refresh_states(self) -> None:
        with self.nodes_lock:
            nodes = list(self.nodes.values())
        docker_nodes = [n for n in nodes if n.mode == "docker" and n.container_name]
        if docker_nodes and shutil.which("docker"):
            args = ["docker", "inspect", "-f", "{{.Name}}\t{{.State.Status}}"]
            args += [n.container_name for n in docker_nodes]
            res = run_cmd(args, timeout=12)
            states: Dict[str, str] = {}
            for line in res.out.splitlines():
                if "\t" not in line:
                    continue
                cname, status = line.split("\t", 1)
                states[cname.lstrip("/")] = self._map_docker_state(status)
            for node in docker_nodes:
                if node.container_name in states:
                    self._set_node_state(node, states[node.container_name])
        for node in nodes:
            if node.mode != "binary" or not node.service_name:
                continue
            try:
                self._set_node_state(node, self._binary_state(node.service_name))
            except Exception as exc:  # pragma: no cover
                debug(f"state refresh {node.key}: {exc}")

    # -- service control --------------------------------------------------- #

    @staticmethod
    def _docker_state(container: str) -> str:
        if not container or not shutil.which("docker"):
            return ""
        res = run_cmd(["docker", "inspect", "-f", "{{.State.Status}}", container], timeout=6)
        return res.out.strip().lower() if res.rc == 0 else ""

    def _service_action(self, node: Node, action: str) -> Tuple[bool, str, str]:
        """Start/stop/restart a node. Caller must hold ``self.action_lock``."""
        if action not in ("start", "stop", "restart"):
            return False, "عملیات نامعتبر است.", node.state
        if node.mode == "docker":
            return self._docker_action(node, action)
        return self._systemd_action(node, action)

    def _docker_action(self, node: Node, action: str) -> Tuple[bool, str, str]:
        container = node.container_name
        unit = node.service_name
        notes: List[str] = []
        if not container or not shutil.which("docker"):
            return False, "کانتینر داکر این نود پیدا نشد.", node.state

        if action in ("stop", "restart"):
            if unit:
                res = run_cmd(["systemctl", "stop", unit], timeout=50)
                notes.append(f"systemctl stop {unit}: rc={res.rc}")
                if res.rc != 0:
                    notes.append(tail_text(res.err or res.out, 200))
            if self._docker_state(container) == "running":
                res = run_cmd(["docker", "stop", "-t", "10", container], timeout=40)
                notes.append(f"docker stop: rc={res.rc}")
                if res.rc != 0:
                    notes.append(tail_text(res.err or res.out, 200))

        if action in ("start", "restart"):
            started = False
            if unit:
                res = run_cmd(["systemctl", "start", unit], timeout=50)
                notes.append(f"systemctl start {unit}: rc={res.rc}")
                if res.rc != 0:
                    notes.append(tail_text(res.err or res.out, 200))
                for _ in range(6):
                    if self._docker_state(container) == "running":
                        started = True
                        break
                    time.sleep(0.4)
            if not started:
                res = run_cmd(["docker", "start", container], timeout=40)
                notes.append(f"docker start: rc={res.rc}")
                if res.rc != 0:
                    notes.append(tail_text(res.err or res.out, 200))
                time.sleep(0.3)

        raw = self._docker_state(container)
        final_state = self._map_docker_state(raw) if raw else "unknown"
        if action in ("start", "restart"):
            ok = final_state == "running"
        else:
            ok = final_state == "stopped"
        if not ok and not raw:
            notes.append(f"final state unknown; message: {'; '.join(notes)}")
        return ok, "; ".join(n for n in notes if n), final_state

    def _systemd_action(self, node: Node, action: str) -> Tuple[bool, str, str]:
        unit = node.service_name
        if not unit:
            return False, "سرویس systemd این نود پیدا نشد.", node.state
        if shutil.which("systemctl") is None:
            return False, "systemctl روی سرور در دسترس نیست.", node.state
        res = run_cmd(["systemctl", action, unit], timeout=70)
        notes = [f"systemctl {action} {unit}: rc={res.rc}"]
        if res.rc != 0:
            notes.append(tail_text(res.err or res.out, 250))
        raw = ""
        for _ in range(8):
            time.sleep(0.4)
            probe = run_cmd(["systemctl", "is-active", unit], timeout=5)
            lines = [line.strip() for line in probe.out.splitlines() if line.strip()]
            raw = lines[0] if lines else ""
            if action in ("start", "restart") and raw == "active":
                break
            if action == "stop" and raw in ("inactive", "failed", "dead"):
                break
        final_state = self._map_systemd_state(raw)
        if action in ("start", "restart"):
            ok = res.rc == 0 and final_state == "running"
        else:
            ok = final_state == "stopped"
        if res.rc == 0 and not ok:
            notes.append(f"final state: {raw or 'unknown'}")
        return ok, "; ".join(notes), final_state

    # -- quotas / expiry --------------------------------------------------- #

    @staticmethod
    def _limit_reason(node: Node, policy: Dict[str, Any], now: float) -> str:
        if not isinstance(policy, dict) or not policy.get("enabled"):
            return ""
        limit_at = policy.get("limit_at_total")
        if limit_at is not None and node.traffic.total is not None:
            try:
                if int(node.traffic.total) >= int(limit_at):
                    return "traffic"
            except (TypeError, ValueError):
                pass
        expires_at = policy.get("expires_at")
        if expires_at is not None:
            try:
                if now >= float(expires_at):
                    return "time"
            except (TypeError, ValueError):
                pass
        return ""

    def evaluate_policies(self) -> None:
        now = self.now()
        with self.nodes_lock:
            items = [(node, dict(self.policies.get(node.key) or {})) for node in self.nodes.values()]
        for node, policy in items:
            reason = self._limit_reason(node, policy, now)
            if not reason and not (node.auto_stopped and not node.manual_stop):
                continue
            if reason and node.state != "running":
                # Not running: nothing to stop right now. Any external start is
                # caught by refresh_states + the next evaluation tick.
                continue
            with self.action_lock:
                with self.nodes_lock:
                    if self.nodes.get(node.key) is not node:
                        continue
                fresh_reason = self._limit_reason(node, policy, self.now())
                if fresh_reason and node.state == "running":
                    ok, msg, state = self._service_action(node, "stop")
                    self._set_node_state(node, state)
                    if ok:
                        changed = not (node.auto_stopped and node.stop_reason == fresh_reason)
                        node.auto_stopped = True
                        node.stop_reason = fresh_reason
                        node.manual_stop = False
                        self.state_dirty = True
                        if changed:
                            log(f"auto-stopped {node.key} (reason={fresh_reason}): {msg}")
                        self.save_state()
                    else:
                        log(f"auto-stop failed for {node.key}: {msg}")
                elif not fresh_reason and node.auto_stopped and not node.manual_stop:
                    ok, msg, state = self._service_action(node, "start")
                    self._set_node_state(node, state)
                    if ok:
                        node.auto_stopped = False
                        node.stop_reason = ""
                        self.state_dirty = True
                        log(f"auto-resumed {node.key}: {msg}")
                        self.save_state()
                    else:
                        log(f"auto-resume failed for {node.key}: {msg}")

    # -- metrics / heartbeat payload --------------------------------------- #

    def collect_server_metrics(self) -> Dict[str, Any]:
        mem = read_meminfo()
        mem_total = mem.get("MemTotal")
        if mem_total is not None:
            mem_available = mem.get("MemAvailable")
            if mem_available is None:
                mem_available = mem.get("MemFree", 0) + mem.get("Buffers", 0) + mem.get("Cached", 0)
            mem_used: Optional[int] = max(0, mem_total - mem_available)
        else:
            mem_used = None
        swap_total = mem.get("SwapTotal", 0)
        swap_used = max(0, swap_total - mem.get("SwapFree", 0)) if swap_total else 0
        disk_used, disk_total = disk_usage("/")
        data_used, data_total = disk_usage("/var/lib")
        if data_total is None:
            data_used, data_total = disk_used, disk_total
        load1, load5, load15 = read_loadavg()
        net = self.net.snapshot
        try:
            cores = os.cpu_count()
        except Exception:
            cores = None
        return {
            "cpu_pct": self.cpu.sample(),
            "mem_used": mem_used,
            "mem_total": mem_total,
            "swap_used": swap_used,
            "swap_total": swap_total,
            "disk_used": disk_used,
            "disk_total": disk_total,
            "data_disk_used": data_used,
            "data_disk_total": data_total,
            "load1": load1,
            "load5": load5,
            "load15": load15,
            "cores": cores,
            "uptime": read_uptime(),
            "net_rx_rate": net.get("rx_rate", 0.0),
            "net_tx_rate": net.get("tx_rate", 0.0),
            "net_rx_total": int(net.get("rx_total", 0)),
            "net_tx_total": int(net.get("tx_total", 0)),
        }

    def collect_node_metrics(self, force: bool = False) -> None:
        now_mono = time.monotonic()
        with self.nodes_lock:
            nodes = list(self.nodes.values())
        docker_running = [
            n for n in nodes if n.mode == "docker" and n.container_name and n.state == "running"
        ]
        # ``docker stats --no-stream`` is the most expensive probe (it samples
        # cgroups for ~1 second per call).  Refresh it only every
        # NODE_METRICS_INTERVAL seconds (or for a container not sampled yet)
        # and reuse cached values in between; binary nodes read cgroupfs directly.
        needs_stats = bool(docker_running) and shutil.which("docker") and (
            force
            or now_mono - self._node_stats_at >= NODE_METRICS_INTERVAL
            or any(n.container_name not in self._node_stats_cache for n in docker_running)
        )
        if needs_stats:
            stats_by_name: Dict[str, Dict[str, Any]] = {}
            args = ["docker", "stats", "--no-stream", "--format", "{{json .}}"]
            args += [n.container_name for n in docker_running]
            res = run_cmd(args, timeout=15.0)
            for line in res.out.splitlines():
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and item.get("Name"):
                    stats_by_name[str(item["Name"]).lstrip("/")] = item
            self._node_stats_at = now_mono
            if stats_by_name or res.rc == 0:
                self._node_stats_cache = stats_by_name
        stats_by_name = self._node_stats_cache

        for node in nodes:
            if node.mode == "docker":
                item = stats_by_name.get(node.container_name)
                if node.state == "running" and item:
                    cpu_raw = str(item.get("CPUPerc") or "0").strip().rstrip("%")
                    node.cpu_pct = round(_to_float(cpu_raw, 0.0), 2)
                    mem_used, mem_limit = None, None
                    usage = str(item.get("MemUsage") or "")
                    if "/" in usage:
                        left, right = usage.split("/", 1)
                        mem_used = parse_size(left)
                        mem_limit = parse_size(right)
                    node.mem_bytes = mem_used
                    node.mem_limit_bytes = mem_limit
                    pids_raw = str(item.get("PIDs") or "").strip()
                    node.pids = int(pids_raw) if pids_raw.isdigit() else None
                elif node.state != "running":
                    node.cpu_pct = 0.0
                    node.mem_bytes = 0
                    node.pids = 0
                else:
                    node.cpu_pct = None
                    node.mem_bytes = None
                    node.pids = None
            else:
                if node.state == "running":
                    sampler = node.cgroup
                    if sampler is None and node.service_name:
                        sampler = CgroupSampler(node.service_name)
                        node.cgroup = sampler
                    if sampler is not None:
                        try:
                            metrics = sampler.sample(now_mono)
                        except Exception as exc:  # pragma: no cover - best effort
                            debug(f"cgroup sample {node.key}: {exc}")
                            metrics = {}
                        if "cpu_pct" in metrics:
                            node.cpu_pct = metrics["cpu_pct"]
                        if "mem_bytes" in metrics:
                            node.mem_bytes = metrics["mem_bytes"]
                        if "mem_limit_bytes" in metrics:
                            node.mem_limit_bytes = metrics["mem_limit_bytes"]
                        if "pids" in metrics:
                            node.pids = metrics["pids"]
                    else:
                        node.cpu_pct = None
                        node.mem_bytes = None
                        node.pids = None
                else:
                    node.cpu_pct = 0.0
                    node.mem_bytes = 0
                    node.pids = 0
                    if node.cgroup is not None:
                        node.cgroup.reset()

    def serialize_node(self, node: Node) -> Dict[str, Any]:
        total = node.traffic.total
        return {
            "key": node.key,
            "kind": node.kind,
            "name": node.name,
            "mode": node.mode,
            "service_name": node.service_name,
            "container_name": node.container_name,
            "app_dir": node.app_dir,
            "data_dir": node.data_dir,
            "service_port": node.service_port,
            "api_port": node.api_port or node.stats_port or 0,
            "stats_port": node.stats_port or 0,
            "version": node.version,
            "xray_version": node.xray_version,
            "state": node.state or "unknown",
            "auto_stopped": bool(node.auto_stopped),
            "stop_reason": node.stop_reason or "",
            "traffic_total": int(total) if total is not None else 0,
            "traffic_rate": round(float(node.traffic.rate or 0.0), 1),
            "traffic_ok": bool(node.traffic.ok and total is not None),
            "traffic_source": node.traffic.source or "",
            "cpu_pct": node.cpu_pct,
            "mem_bytes": node.mem_bytes,
            "mem_limit_bytes": node.mem_limit_bytes,
            "pids": node.pids,
            "disk_bytes": node.disk_bytes,
        }

    def build_heartbeat(self) -> Dict[str, Any]:
        server = self.collect_server_metrics()
        self.collect_node_metrics()
        with self.nodes_lock:
            payload_nodes = [self.serialize_node(n) for n in sorted(self.nodes.values(), key=lambda n: n.key)]
        return {
            "agent_version": AGENT_VERSION,
            "hostname": self.host_info.get("hostname", ""),
            "os": self.host_info.get("os", ""),
            "kernel": self.host_info.get("kernel", ""),
            "arch": self.host_info.get("arch", ""),
            "local_ip": self.local_ip,
            "discovery_ok": bool(self.discovery_ok),
            "server": server,
            "nodes": payload_nodes,
        }

    def handle_heartbeat_response(self, data: Dict[str, Any]) -> None:
        self._apply_timing(data)
        self._apply_server_time(data.get("server_time"))
        policies = data.get("policies")
        if isinstance(policies, dict):
            self.policies = {str(k): v for k, v in policies.items() if isinstance(v, dict)}
            self.wake.set()
        commands = data.get("commands") or []
        if isinstance(commands, list):
            for cmd in commands:
                if isinstance(cmd, dict) and cmd.get("id") is not None:
                    self.command_queue.put(cmd)

    # -- commands ---------------------------------------------------------- #

    def _node_by_key(self, key: str) -> Optional[Node]:
        with self.nodes_lock:
            return self.nodes.get(str(key))

    def _report_command(self, command_id: Any, ok: bool, output: str, error: str) -> None:
        if command_id is None:
            return
        body = {
            "id": command_id,
            "ok": bool(ok),
            "output": (output or "")[-MAX_COMMAND_OUTPUT:],
            "error": (error or "")[:2000],
        }
        for attempt in range(2):
            try:
                self.http_post("/api/agent/command_result", body, token=self.agent_token, timeout=15.0)
                return
            except PanelError as exc:
                log(f"could not report command #{command_id}: [{exc.status}] {exc.detail}")
                if attempt == 0:
                    time.sleep(1.0)

    def _handle_node_action(self, action: str, key: str) -> Tuple[bool, str, str]:
        node = self._node_by_key(key)
        if node is None:
            return False, "", f"نود «{key}» روی این سرور پیدا نشد."
        with self.action_lock:
            policy = dict(self.policies.get(node.key) or {})
            if action in ("start", "restart"):
                reason = self._limit_reason(node, policy, self.now())
                if reason:
                    label = "سقف ترافیک" if reason == "traffic" else "محدودیت زمانی"
                    return (
                        False,
                        "",
                        f"{label} این نود فعال است؛ برای روشن‌کردن، ابتدا محدودیت را بردارید یا تمدید/ریست کنید.",
                    )
            if action == "start" and node.state == "running":
                node.auto_stopped = False
                node.stop_reason = ""
                node.manual_stop = False
                self.state_dirty = True
                self.save_state()
                return True, "نود از قبل در حال اجرا بود.", ""
            if action == "stop" and node.state != "running":
                node.manual_stop = True
                node.auto_stopped = False
                node.stop_reason = ""
                self.state_dirty = True
                self.save_state()
                return True, "نود از قبل متوقف بود.", ""
            ok, msg, state = self._service_action(node, action)
            self._set_node_state(node, state)
            if ok:
                if action == "stop":
                    node.manual_stop = True
                    node.auto_stopped = False
                    node.stop_reason = ""
                else:
                    node.manual_stop = False
                    node.auto_stopped = False
                    node.stop_reason = ""
                self.state_dirty = True
                self.save_state()
                return True, msg, ""
            return False, msg, msg

    def _handle_node_logs(self, payload: Dict[str, Any]) -> Tuple[bool, str, str]:
        node = self._node_by_key(str(payload.get("key") or ""))
        if node is None:
            return False, "", "نود پیدا نشد."
        lines = int(clamp(_to_float(payload.get("lines"), 120.0), 20.0, 1000.0))
        if node.mode == "docker":
            if not node.container_name:
                return False, "", "کانتینر داکر این نود پیدا نشد."
            command = f"docker logs --tail {lines} --timestamps {shlex.quote(node.container_name)} 2>&1"
            res = shell_command(command, 25.0)
        else:
            if not node.service_name:
                return False, "", "سرویس systemd این نود پیدا نشد."
            command = f"journalctl -u {shlex.quote(node.service_name)} -n {lines} --no-pager -o short-iso 2>&1"
            res = shell_command(command, 25.0)
        output = res.text[-MAX_COMMAND_OUTPUT:]
        if res.rc == 0:
            return True, output, ""
        return False, output, tail_text(res.err or res.out, 300) or f"exit code {res.rc}"

    # -- node deletion ----------------------------------------------------- #

    @staticmethod
    def _norm_delete_path(raw: Any) -> str:
        text = str(raw or "").strip()
        if not text or "\x00" in text or not os.path.isabs(text):
            return ""
        pieces = text.replace("\\", "/").split("/")
        if ".." in pieces or "." in pieces:
            return ""
        return os.path.normpath(os.path.abspath(text))

    @staticmethod
    def _delete_path_tail(path: str) -> str:
        text = (path or "").replace("\\", "/")
        if len(text) >= 2 and text[1] == ":" and text[2:3] == "/":
            text = text[2:]
        return text or "/"

    def _safe_app_dir(self, raw: Any) -> str:
        path = self._norm_delete_path(raw)
        if not path:
            return ""
        base = os.path.normpath(os.path.abspath(self.opt_dir))
        if path == base:
            return ""
        try:
            if os.path.commonpath([base, path]) != base:
                return ""
        except ValueError:
            return ""
        base_real = os.path.realpath(base)
        real = os.path.realpath(path)
        try:
            if os.path.commonpath([base_real, real]) != base_real:
                return ""
        except ValueError:
            return ""
        if os.path.normcase(real) == os.path.normcase(base_real):
            return ""
        # Reject any symlink below the managed opt dir so cleanup cannot
        # escape to another directory through a link.
        rel = os.path.relpath(path, base)
        cur = base
        for part in rel.split(os.sep):
            cur = os.path.join(cur, part)
            if os.path.islink(cur):
                return ""
        return path

    def _data_dir_ok(self, path: str, name: str) -> bool:
        if not path or os.path.basename(path) != name:
            return False
        tail = self._delete_path_tail(path)
        parts = [p for p in tail.split("/") if p]
        if len(parts) < 2 or tail in PROTECTED_DELETE_PATHS:
            return False
        parent = self._delete_path_tail(os.path.dirname(path))
        if parent in PROTECTED_DATA_PARENTS:
            return False
        # Never delete data next to (or above) the managed application root.
        base = os.path.normpath(os.path.abspath(self.opt_dir))
        base_real = os.path.realpath(base)
        try:
            if os.path.commonpath([base, path]) == base:
                return False
        except ValueError:
            pass
        try:
            if os.path.commonpath([base_real, os.path.realpath(path)]) == base_real:
                return False
        except ValueError:
            pass
        return True

    def _safe_data_dir(self, raw: Any, name: str) -> str:
        path = self._norm_delete_path(raw)
        if not path or os.path.islink(path) or not self._data_dir_ok(path, name):
            return ""
        # Symlinked ancestors are rejected rather than followed.
        if os.path.normcase(os.path.realpath(path)) != os.path.normcase(path):
            return ""
        return path

    def _validate_delete_meta(self, meta: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
        bad = "اطلاعات نود برای حذف معتبر نیست."
        name = str(meta.get("name") or "").strip()
        kind = str(meta.get("kind") or "").strip().lower()
        mode = str(meta.get("mode") or "").strip().lower()
        if not name or not SAFE_NODE_NAME_RE.match(name) or name in (".", ".."):
            return {}, bad
        if kind not in ("pasarguard", "rebecca") or mode not in ("docker", "binary"):
            return {}, bad
        service = str(meta.get("service_name") or "").strip()
        if service and service not in (f"{name}.service", f"{name}-service.service"):
            return {}, bad
        container = str(meta.get("container_name") or "").strip()
        if mode == "docker":
            if not container or not SAFE_NODE_NAME_RE.match(container):
                return {}, bad
        else:
            container = ""
        raw_app = str(meta.get("app_dir") or "").strip()
        app_dir = ""
        if raw_app:
            app_dir = self._safe_app_dir(raw_app)
            if not app_dir:
                return {}, bad
        raw_data = str(meta.get("data_dir") or "").strip()
        data_dir = self._safe_data_dir(raw_data, name) if raw_data else ""
        return {
            "name": name,
            "kind": kind,
            "mode": mode,
            "service_name": service,
            "container_name": container,
            "app_dir": app_dir,
            "data_dir": data_dir,
            "data_dir_skipped": bool(raw_data and not data_dir),
        }, ""

    def _delete_conflict(self, key: str, meta: Dict[str, Any]) -> bool:
        app = meta.get("app_dir") or ""
        data = meta.get("data_dir") or ""
        with self.nodes_lock:
            others = [node for k, node in self.nodes.items() if k != key]
        for node in others:
            if meta.get("container_name") and node.mode == "docker" and node.container_name == meta["container_name"]:
                return True
            if meta.get("service_name") and node.service_name == meta["service_name"]:
                return True
            if app and node.app_dir and os.path.normpath(os.path.abspath(node.app_dir)) == app:
                return True
            if data and node.data_dir and os.path.normpath(os.path.abspath(node.data_dir)) == data:
                return True
        return False

    def _stop_node_unit(self, unit: str, notes: List[str]) -> bool:
        res = run_cmd(["systemctl", "disable", "--now", unit], timeout=30)
        notes.append(f"systemctl disable --now {unit}: rc={res.rc}")
        if res.rc == 0:
            return True
        notes.append(tail_text(res.err or res.out, 200))
        res2 = run_cmd(["systemctl", "stop", unit], timeout=20)
        notes.append(f"systemctl stop {unit}: rc={res2.rc}")
        if res2.rc == 0:
            return True
        notes.append(tail_text(res2.err or res2.out, 200))
        probe = run_cmd(["systemctl", "is-active", unit], timeout=5)
        state = ""
        for line in probe.out.splitlines():
            if line.strip():
                state = line.strip().lower()
                break
        notes.append(f"systemctl is-active {unit}: {state or 'unknown'}")
        probe_err = (probe.err or probe.out or "").lower()
        if state in ("inactive", "failed", "dead", "unknown", ""):
            return any(
                marker in probe_err
                for marker in ("not-found", "not found", "could not be found", "not loaded")
            ) or state in ("inactive", "failed", "dead")
        return False

    def _remove_delete_path(self, path: str, label: str, notes: List[str]) -> str:
        if not path:
            return ""
        try:
            if os.path.islink(path):
                os.unlink(path)
                notes.append(f"removed {label} symlink {path}")
            elif os.path.isdir(path):
                shutil.rmtree(path)
                notes.append(f"removed {label} {path}")
            elif os.path.lexists(path):
                os.unlink(path)
                notes.append(f"removed {label} file {path}")
            else:
                notes.append(f"{label} already absent: {path}")
        except OSError as exc:
            notes.append(f"could not remove {label} {path}: {exc}")
            return f"could not remove {label} {path}: {exc}"
        return ""

    def _remove_node_deployment(self, meta: Dict[str, Any]) -> Tuple[bool, str, str]:
        notes: List[str] = []
        unit = meta.get("service_name") or ""
        if unit:
            if not shutil.which("systemctl"):
                return False, "\n".join(notes), "سرویس systemd این نود متوقف نشد؛ حذف انجام نشد."
            if not self._stop_node_unit(unit, notes):
                return False, "\n".join(notes), "سرویس systemd این نود متوقف نشد؛ حذف انجام نشد."
            unit_path = os.path.join(self.systemd_dir, unit)
            if os.path.lexists(unit_path):
                try:
                    os.unlink(unit_path)
                    notes.append(f"removed unit file {unit_path}")
                except OSError as exc:
                    notes.append(f"could not remove unit file {unit_path}: {exc}")
                    return False, "\n".join(notes), f"could not remove unit file {unit_path}: {exc}"
            res = run_cmd(["systemctl", "daemon-reload"], timeout=15)
            notes.append(f"systemctl daemon-reload: rc={res.rc}")

        if meta["mode"] == "docker":
            container = meta["container_name"]
            if not shutil.which("docker"):
                notes.append("docker not available")
                return False, "\n".join(notes), f"docker is not available; could not remove container {container}"
            res = run_cmd(["docker", "rm", "-f", container], timeout=30)
            notes.append(f"docker rm -f {container}: rc={res.rc}")
            if res.rc != 0:
                detail = tail_text(res.err or res.out, 250)
                notes.append(detail)
                low = ((res.err or "") + " " + (res.out or "")).lower()
                if not any(marker in low for marker in ("no such container", "no such object", "not found")):
                    return False, "\n".join(notes), f"could not remove container {container}: {detail or f'exit code {res.rc}'}"

        if meta.get("app_dir"):
            error = self._remove_delete_path(meta["app_dir"], "app dir", notes)
            if error:
                return False, "\n".join(notes), error
        if meta.get("data_dir"):
            error = self._remove_delete_path(meta["data_dir"], "data dir", notes)
            if error:
                return False, "\n".join(notes), error
        elif meta.get("data_dir_skipped"):
            notes.append("data dir left in place (outside safe standard location)")
        notes.append(f"deleted node {meta['kind']}:{meta['name']}")
        return True, "\n".join(notes), ""

    def _handle_node_delete(self, payload: Dict[str, Any]) -> Tuple[bool, str, str]:
        key = str(payload.get("key") or "").strip()
        with self.nodes_lock:
            node = self.nodes.get(key) if key else None
            if node is not None:
                meta_raw = {
                    "kind": node.kind,
                    "name": node.name,
                    "mode": node.mode,
                    "service_name": node.service_name,
                    "container_name": node.container_name,
                    "app_dir": node.app_dir,
                    "data_dir": node.data_dir,
                }
            else:
                meta_raw = {
                    "kind": payload.get("kind"),
                    "name": payload.get("name"),
                    "mode": payload.get("mode"),
                    "service_name": payload.get("service_name"),
                    "container_name": payload.get("container_name"),
                    "app_dir": payload.get("app_dir"),
                    "data_dir": payload.get("data_dir"),
                }
        if not key:
            return False, "", "اطلاعات نود برای حذف معتبر نیست."
        meta, error = self._validate_delete_meta(meta_raw)
        if error:
            return False, "", error
        if self._delete_conflict(key, meta):
            return False, "", "منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد."

        live: Optional[Node] = None
        saved_policy: Optional[Dict[str, Any]] = None
        with self.nodes_lock:
            if key in self._deleting_keys:
                return False, "", "حذف این نود در حال انجام است."
            self._deleting_keys.add(key)
            live = self.nodes.pop(key, None)
        if live is not None:
            saved_policy = self.policies.pop(key, None)

        ok = False
        notes = ""
        error = ""
        try:
            with self.action_lock:
                ok, notes, error = self._remove_node_deployment(meta)
        except Exception as exc:  # pragma: no cover - defensive
            error = f"{type(exc).__name__}: {exc}"
        if ok:
            with self.state_lock:
                self.saved_state.pop(key, None)
            with self.nodes_lock:
                self.policies.pop(key, None)
            self.state_dirty = True
            self.save_state(force=True)
            log(f"deleted node {key}")
        else:
            if live is not None:
                with self.nodes_lock:
                    if key not in self.nodes:
                        self.nodes[key] = live
                if saved_policy is not None:
                    self.policies[key] = saved_policy
        with self.nodes_lock:
            self._deleting_keys.discard(key)
        if ok:
            return True, notes, ""
        return False, notes, error or "خطای نامشخص"

    def _update_agent(self) -> Tuple[bool, str, str]:
        try:
            source = self.http_get_text("/agent.py", timeout=25.0)
        except PanelError as exc:
            return False, "", f"دریافت نسخه جدید ناموفق بود: {exc.detail}"
        if "AGENT_VERSION" not in source or "class Agent" not in source:
            return False, "", "فایل دریافتی معتبر نیست."
        match = re.search(r'AGENT_VERSION\s*=\s*["\']([^"\']+)["\']', source)
        remote_version = match.group(1) if match else ""
        if remote_version and remote_version == AGENT_VERSION:
            return True, f"ایجنت در آخرین نسخه است ({AGENT_VERSION}).", ""
        target = os.path.abspath(__file__)
        try:
            compile(source, target, "exec")
        except SyntaxError as exc:
            return False, "", f"نسخه جدید خطای نگارشی دارد: {exc}"
        tmp = target + ".new"
        try:
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(source)
            try:
                os.chmod(tmp, 0o755)
            except OSError:
                pass
            try:
                if os.path.exists(target):
                    shutil.copy2(target, target + ".bak")
            except OSError:
                pass
            os.replace(tmp, target)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return False, "", f"نوشتن فایل ایجنت ناموفق بود: {exc}"
        self.exit_after_result = True
        self.stop_event.set()
        return (
            True,
            f"ایجنت از {AGENT_VERSION} به {remote_version or 'نسخه جدید'} به‌روزرسانی شد؛ سرویس تا لحظاتی دیگر راه‌اندازی می‌شود.",
            "",
        )

    def handle_command(self, kind: str, payload: Dict[str, Any]) -> Tuple[bool, str, str]:
        payload = payload if isinstance(payload, dict) else {}
        if kind == "discover":
            ok = self.run_discovery()
            try:
                self.refresh_states()
            except Exception:
                pass
            with self.nodes_lock:
                count = len(self.nodes)
            if ok:
                return True, f"discovery ok: {count} node(s) detected", ""
            return False, f"discovery partial: {count} node(s); docker daemon unreachable, previous docker nodes kept", "docker ps failed"
        if kind == "cmd.exec":
            command = str(payload.get("command") or "").strip()
            if not command:
                return False, "", "دستور خالی است."
            timeout = int(clamp(_to_float(payload.get("timeout"), 30.0), 1.0, 60.0))
            res = shell_command(command, float(timeout))
            output = res.text[-MAX_COMMAND_OUTPUT:]
            if res.rc == 124:
                return False, output, f"مهلت اجرای دستور ({timeout} ثانیه) تمام شد."
            if res.rc == 0:
                return True, output, ""
            return False, output, f"exit code {res.rc}"
        if kind == "agent.update":
            return self._update_agent()
        if kind in ("node.start", "node.stop", "node.restart"):
            return self._handle_node_action(kind.split(".", 1)[1], str(payload.get("key") or ""))
        if kind == "node.logs":
            return self._handle_node_logs(payload)
        if kind == "node.delete":
            return self._handle_node_delete(payload)
        return False, "", f"دستور پشتیبانی‌نشده: {kind}"

    def command_loop(self) -> None:
        while not self.stop_event.is_set():
            try:
                cmd = self.command_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if cmd is None:
                break
            command_id = cmd.get("id")
            kind = str(cmd.get("kind") or "")
            payload = cmd.get("payload") if isinstance(cmd.get("payload"), dict) else {}
            try:
                ok, output, error = self.handle_command(kind, payload)
            except Exception as exc:
                ok, output, error = False, "", f"{type(exc).__name__}: {exc}"
                log(f"command {kind} #{command_id} crashed: {error}")
            self._report_command(command_id, ok, output, error)
            if self.exit_after_result or self.stop_event.is_set():
                break

    # -- background loops -------------------------------------------------- #

    def traffic_loop(self) -> None:
        next_tick = time.monotonic()
        last_state_refresh = 0.0
        while not self.stop_event.is_set():
            try:
                now = time.time()
                try:
                    self.sample_network(now)
                except Exception as exc:
                    debug(f"network sample failed: {exc}")
                if now - self.last_discovery >= DISCOVERY_INTERVAL and now - self.last_discovery_attempt >= 10.0:
                    try:
                        self.run_discovery()
                    except Exception as exc:
                        self.last_discovery_attempt = now
                        log(f"discovery failed: {type(exc).__name__}: {exc}")
                if now - last_state_refresh >= STATE_REFRESH_INTERVAL:
                    try:
                        self.refresh_states()
                    except Exception as exc:
                        debug(f"state refresh failed: {exc}")
                    last_state_refresh = now
                try:
                    self.sample_traffic_all(now)
                except Exception as exc:
                    log(f"traffic sampling failed: {type(exc).__name__}: {exc}")
                try:
                    self.evaluate_policies()
                except Exception as exc:
                    log(f"policy evaluation failed: {type(exc).__name__}: {exc}")
                if self.state_dirty and now - self._last_state_save >= STATE_SAVE_INTERVAL:
                    self.save_state()
                    self._last_state_save = now
            except Exception as exc:  # pragma: no cover - loop must survive
                log(f"traffic loop error: {type(exc).__name__}: {exc}")
            next_tick += self.sample_interval
            now_mono = time.monotonic()
            if next_tick < now_mono:
                # A sample took longer than the interval; skip missed ticks
                # instead of running back-to-back stats queries.
                next_tick = now_mono + self.sample_interval
            while not self.stop_event.is_set():
                remaining = next_tick - time.monotonic()
                if remaining <= 0:
                    break
                # Wake events (stop request, policy refresh) never shorten the
                # sampling cadence: re-check the deadline and keep waiting.
                self.wake.wait(remaining)
                self.wake.clear()

    def enrich_loop(self) -> None:
        first = True
        while not self.stop_event.is_set():
            if self.stop_event.wait(3.0 if first else ENRICH_INTERVAL):
                break
            first = False
            now = time.time()
            with self.nodes_lock:
                nodes = list(self.nodes.values())
            for node in nodes:
                if self.stop_event.is_set():
                    break
                try:
                    if (
                        not node.version
                        or not node.xray_version
                        or now - node.version_at > VERSION_REFRESH
                    ):
                        self.enrich_version(node)
                    # Only re-run ``du -sb`` on schedule (even if a previous
                    # attempt failed) so disk usage never hammers the node.
                    if node.disk_at <= 0.0 or now - node.disk_at > DISK_REFRESH:
                        self.enrich_disk(node)
                except Exception as exc:  # pragma: no cover - best effort
                    debug(f"enrich {node.key}: {exc}")

    def _heartbeat_loop(self) -> None:
        failures = 0
        while not self.stop_event.is_set():
            started = time.monotonic()
            try:
                payload = self.build_heartbeat()
                data = self.http_post("/api/agent/heartbeat", payload, token=self.agent_token, timeout=15.0)
                self.handle_heartbeat_response(data)
                if failures:
                    log("heartbeat to panel restored")
                failures = 0
            except PanelError as exc:
                failures += 1
                if exc.status == 401:
                    now = time.time()
                    if now - self._last_401_log > 60.0:
                        self._last_401_log = now
                        log(
                            "panel rejected the agent token (401). If this server was re-enrolled, "
                            "run the install command again with the new token."
                        )
                    self.stop_event.wait(10.0)
                    continue
                if failures == 1 or failures % 12 == 0:
                    log(f"heartbeat failed ({failures}): {exc.detail}")
                if self.exit_after_result:
                    break
                self.stop_event.wait(min(10.0, 1.0 + failures))
                continue
            except Exception as exc:
                failures += 1
                log(f"heartbeat error: {type(exc).__name__}: {exc}")
                self.stop_event.wait(min(10.0, 1.0 + failures))
                continue
            if self.exit_after_result:
                break
            delay = self.push_interval - (time.monotonic() - started)
            self.stop_event.wait(max(1.0, delay))

    # -- entry points ------------------------------------------------------ #

    def request_stop(self, *_args: Any) -> None:
        self.stop_event.set()
        self.wake.set()

    def run_once(self) -> int:
        if not self.agent_token:
            try:
                self.register()
            except PanelError as exc:
                log(f"registration failed: [{exc.status}] {exc.detail}")
                return 1
        try:
            self.run_discovery()
        except Exception as exc:
            log(f"discovery failed: {type(exc).__name__}: {exc}")
        try:
            self.refresh_states()
        except Exception:
            pass
        self.sample_network(time.time())
        self.sample_traffic_all(time.time())
        with self.nodes_lock:
            nodes = list(self.nodes.values())
        for node in nodes:
            try:
                self.enrich_version(node)
            except Exception:
                pass
        payload = self.build_heartbeat()
        try:
            data = self.http_post("/api/agent/heartbeat", payload, token=self.agent_token, timeout=20.0)
        except PanelError as exc:
            log(f"heartbeat failed: [{exc.status}] {exc.detail}")
            return 1
        log(
            f"heartbeat ok: server_id={self.server_id} nodes={len(payload['nodes'])} "
            f"policies={len(data.get('policies') or {})} commands={len(data.get('commands') or [])}"
        )
        for item in payload["nodes"]:
            log(
                f"node {item['key']}: state={item['state']} traffic_ok={item['traffic_ok']} "
                f"total={item['traffic_total']} rate={item['traffic_rate']}B/s source={item['traffic_source']} "
                f"api_port={item['api_port']} stats_port={item['stats_port']} "
                f"version={item['version']} xray={item['xray_version']}"
            )
        return 0

    def run(self) -> int:
        if not self.panel_url:
            log(f"panel_url is not configured in {self.config_path}")
            return 2
        if self.register_only:
            if self.agent_token:
                log("agent is already registered")
                return 0
            try:
                self.register()
                return 0
            except PanelError as exc:
                log(f"registration failed: [{exc.status}] {exc.detail}")
                return 1
        if self.once:
            return self.run_once()
        if not self.agent_token and not self.enroll_token:
            log("no agent token and no enrollment token configured; re-run the install command with --token")
            return 2

        while not self.agent_token and not self.stop_event.is_set():
            try:
                self.register()
            except PanelError as exc:
                log(f"registration failed: [{exc.status}] {exc.detail}; retrying in 15s")
                self.stop_event.wait(15.0)
        if self.stop_event.is_set():
            return 0

        try:
            self.run_discovery()
        except Exception as exc:
            log(f"initial discovery failed: {type(exc).__name__}: {exc}")
        try:
            self.refresh_states()
        except Exception:
            pass

        threads = [
            threading.Thread(target=self.traffic_loop, name="ng-traffic", daemon=True),
            threading.Thread(target=self.command_loop, name="ng-commands", daemon=True),
            threading.Thread(target=self.enrich_loop, name="ng-enrich", daemon=True),
        ]
        for thread in threads:
            thread.start()
        log(
            f"agent {AGENT_VERSION} started: panel={self.panel_url} "
            f"hostname={self.host_info.get('hostname')} push_interval={self.push_interval:g}s"
        )
        try:
            self._heartbeat_loop()
        finally:
            self.stop_event.set()
            self.command_queue.put(None)
        for thread in threads:
            thread.join(timeout=4.0)
        self.save_state(force=True)
        log("agent stopped")
        return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="nodeguard-agent", description="NodeGuard server agent")
    parser.add_argument(
        "--config",
        default=os.environ.get("NODEGUARD_AGENT_CONFIG", DEFAULT_CONFIG_PATH),
        help="path to config.json",
    )
    parser.add_argument("--state-dir", default="", help="directory for state.json")
    parser.add_argument("--opt-dir", default="", help="directory scanned for nodes (default /opt)")
    parser.add_argument("--once", action="store_true", help="register (if needed), send one heartbeat and exit")
    parser.add_argument("--register-only", action="store_true", help="exchange the enrollment token and exit")
    parser.add_argument("--verbose", action="store_true", help="enable debug logging")
    parser.add_argument("--version", action="version", version=f"nodeguard-agent {AGENT_VERSION}")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    global _VERBOSE
    args = parse_args(argv)
    _VERBOSE = bool(args.verbose)
    agent = Agent(
        config_path=args.config,
        state_dir=args.state_dir or None,
        opt_dir=args.opt_dir or None,
        once=args.once,
        register_only=args.register_only,
    )
    try:
        signal.signal(signal.SIGTERM, agent.request_stop)
        signal.signal(signal.SIGINT, agent.request_stop)
    except (ValueError, OSError):  # pragma: no cover - non-main thread
        pass
    try:
        return agent.run()
    except KeyboardInterrupt:  # pragma: no cover
        agent.request_stop()
        return 0


if __name__ == "__main__":
    sys.exit(main())


