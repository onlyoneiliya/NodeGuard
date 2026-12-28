"""Unit tests for the NodeGuard agent (stdlib only, no root needed)."""

from __future__ import annotations

import json
import os
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

AGENT_DIR = Path(__file__).resolve().parents[1]
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import agent  # noqa: E402
from agent import (  # noqa: E402
    AGENT_VERSION,
    CmdResult,
    Node,
    PanelError,
    TrafficTracker,
    parse_size,
    parse_xray_stats,
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


@pytest.fixture(autouse=True)
def _fast_host_probe(monkeypatch):
    # detect_local_ip() opens UDP sockets and can be slow on CI / Windows.
    monkeypatch.setattr(agent, "detect_local_ip", lambda panel_url="": "127.0.0.1")
    # Do not let real /etc/systemd unit files on the test host leak into
    # discovery tests: only the explicitly supplied unit names count.
    monkeypatch.setattr(
        agent.Agent,
        "_unit_available",
        staticmethod(lambda units, unit: bool(unit) and unit in units),
    )


@pytest.fixture
def make_agent(tmp_path):
    def _make(cfg=None):
        cfg = dict(cfg or {})
        cfg.setdefault("panel_url", "http://127.0.0.1:9")
        cfg_path = tmp_path / "config.json"
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
        return agent.Agent(
            config_path=str(cfg_path),
            state_dir=str(tmp_path / "state"),
            opt_dir=str(tmp_path / "opt"),
        )

    return _make


def add_node(a, key="pasarguard:test", kind="pasarguard", name="test", mode="docker", state="running", total=None):
    node = Node(key, kind, name, mode)
    node.state = state
    if total is not None:
        node.traffic.update(int(total), "xray", 1.0)
    with a.nodes_lock:
        a.nodes[key] = node
    return node


class FakeService:
    """Stand-in for Agent._service_action used by evaluate_policies tests."""

    def __init__(self, stop_result=None, start_result=None):
        self.calls = []
        self.stop_result = stop_result
        self.start_result = start_result

    def __call__(self, node, action):
        self.calls.append((node.key, action))
        if action == "stop":
            if self.stop_result is not None:
                return self.stop_result
            return True, "stopped ok", "stopped"
        if action in ("start", "restart"):
            if self.start_result is not None:
                return self.start_result
            return True, "started ok", "running"
        return False, "unknown action", node.state


# --------------------------------------------------------------------------- #
# Parsing helpers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "text,expected",
    [
        ("0B", 0),
        ("10", 10),
        ("12.5MiB", int(12.5 * 1024 ** 2)),
        ("1.2GB", 1200000000),
        ("512KiB", 512 * 1024),
        ("2G", 2 * 1024 ** 3),
        ("1TiB", 1024 ** 4),
        ("1.5t", int(1.5 * 1024 ** 4)),
        (" 3 mb ", 3000000),
        ("1.5kb", 1500),
        ("1PB", 1000 ** 5),
        ("1PiB", 1024 ** 5),
        ("1k", 1024),
        ("1M", 1024 ** 2),
    ],
)
def test_parse_size_valid(text, expected):
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "10XB", "-5MB", "1.2.3GB", "GB", "10 MB extra"])
def test_parse_size_invalid(text):
    assert parse_size(text) is None


def test_parse_xray_stats_sums_user_traffic_only():
    sample = json.dumps(
        {
            "stat": [
                {"name": "user>>>a@b>>>traffic>>>uplink", "value": "100"},
                {"name": "user>>>a@b>>>traffic>>>downlink", "value": 250},
                {"name": "user>>>c>>>traffic>>>uplink", "value": "12.9"},
                {"name": "inbound>>>x>>>traffic>>>uplink", "value": 5000},
                {"name": "user>>>d>>>traffic>>>uplink", "value": -3},
                {"name": "user>>>e>>>traffic>>>uplink", "value": "abc"},
                {"name": "user>>>f>>>traffic>>>uplink", "value": None},
                "junk",
            ]
        }
    )
    assert parse_xray_stats(sample) == 362


def test_parse_xray_stats_empty_and_stats_key():
    assert parse_xray_stats("") == 0
    assert parse_xray_stats("{}") == 0
    assert parse_xray_stats("  \n ") == 0
    alt = json.dumps({"stats": [{"name": "user>>>x>>>traffic>>>downlink", "value": 7}]})
    assert parse_xray_stats(alt) == 7


@pytest.mark.parametrize("text", ["[]", "123", '"x"', '{"stat": "nope"}', '{"stat": {"a": 1}}'])
def test_parse_xray_stats_invalid(text):
    with pytest.raises(ValueError):
        parse_xray_stats(text)


def test_parse_env_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# comment",
                "export FOO=bar",
                'QUOTED="hello world"',
                "SINGLE='x=y'",
                "EMPTY=",
                "NOEQUALS",
                "SPACED = value",
                "XRAY_API_PORT=10085",
            ]
        ),
        encoding="utf-8",
    )
    env = agent.parse_env_file(str(env_file))
    assert env["FOO"] == "bar"
    assert env["QUOTED"] == "hello world"
    assert env["SINGLE"] == "x=y"
    assert env["EMPTY"] == ""
    assert env["SPACED"] == "value"
    assert env["XRAY_API_PORT"] == "10085"
    assert "NOEQUALS" not in env
    assert agent.parse_env_file(str(tmp_path / "missing")) == {}


def test_env_int():
    assert agent.env_int({"A": "12"}, "A") == 12
    assert agent.env_int({"A": "0"}, "A", 5) == 5
    assert agent.env_int({"A": "-4"}, "A", 5) == 5
    assert agent.env_int({"A": "bad"}, "A", 5) == 5
    assert agent.env_int({}, "A") == 0


# --------------------------------------------------------------------------- #
# TrafficTracker
# --------------------------------------------------------------------------- #


def test_traffic_tracker_initial_sample_and_delta():
    t = TrafficTracker()
    assert t.total is None and t.ok is False
    t.update(1000, "xray", 1.0)
    assert (t.total, t.last_raw, t.source, t.rate, t.ok) == (1000, 1000, "xray", 0.0, True)
    t.update(1500, "xray", 2.0)
    assert (t.total, t.last_raw, t.rate) == (1500, 1500, 500.0)


def test_traffic_tracker_counter_reset_adds_raw():
    t = TrafficTracker()
    t.update(1000, "xray", 1.0)
    t.update(1500, "xray", 2.0)  # rate 500
    t.update(400, "xray", 3.0)   # reset: delta = raw = 400, rate smoothed 0.5*400+0.5*500
    assert t.total == 1900
    assert t.rate == pytest.approx(450.0)
    t.update(600, "xray", 4.0)   # delta 200 -> rate 0.5*200+0.5*450
    assert t.total == 2100
    assert t.rate == pytest.approx(325.0)


def test_traffic_tracker_source_switch_never_adds_foreign_delta():
    t = TrafficTracker()
    t.update(1000, "xray", 1.0)
    t.update(1500, "xray", 2.0)
    t.update(999999, "nic", 3.0)
    assert (t.total, t.source, t.rate) == (1500, "nic", 0.0)
    assert t.last_raw == 999999
    t.update(1000099, "nic", 4.0)
    assert t.total == 1600
    assert t.rate == pytest.approx(100.0)


def test_traffic_tracker_long_interval_uses_instant_rate():
    t = TrafficTracker()
    t.update(1000, "xray", 1.0)
    t.update(1500, "xray", 2.0)  # rate 500
    t.update(2500, "xray", 22.0)  # dt=20 > 15 -> rate = 1000/20 = 50 (no smoothing)
    assert t.total == 2500
    assert t.rate == pytest.approx(50.0)


def test_traffic_tracker_negative_and_zero_time():
    t = TrafficTracker()
    t.update(-50, "xray", 1.0)
    assert t.total == 0
    t.update(100, "xray", 1.0)  # dt == 0 -> total updated, rate unchanged
    assert t.total == 100 and t.rate == 0.0


def test_traffic_tracker_mark_idle_and_failed():
    t = TrafficTracker()
    t.mark_failed()
    assert t.ok is False and t.rate == 0.0
    t.update(500, "xray", 1.0)
    t.update(800, "xray", 2.0)
    assert t.rate == 300.0
    t.mark_failed()
    assert t.total == 800 and t.rate == 0.0 and t.ok is True
    t.update(900, "xray", 3.0)
    assert t.total == 900 and t.rate > 0
    t.mark_idle(4.0)
    assert t.total == 900 and t.rate == 0.0 and t.ok is True


def test_traffic_tracker_snapshot_restore_roundtrip():
    t = TrafficTracker()
    t.update(500, "xray", 1.0)
    t.update(800, "xray", 2.0)
    snap = t.snapshot()
    assert snap == {"total": 800, "last_raw": 800, "source": "xray"}
    t2 = TrafficTracker()
    t2.restore(snap)
    assert (t2.total, t2.last_raw, t2.source, t2.rate, t2.ok) == (800, 800, "xray", 0.0, True)
    # counter continues from restored raw value
    t2.update(900, "xray", 3.0)
    assert t2.total == 900


def test_traffic_tracker_restore_invalid_values():
    t = TrafficTracker()
    t.restore({"total": "bad", "last_raw": "nope", "source": None})
    assert t.total is None and t.last_raw is None and t.source == "" and t.ok is False
    t.restore({})
    assert t.total is None and t.ok is False


# --------------------------------------------------------------------------- #
# Limits / policies
# --------------------------------------------------------------------------- #


def test_limit_reason_rules(make_agent):
    a = make_agent()
    node = Node("pasarguard:t", "pasarguard", "t", "docker")
    node.traffic.update(800, "xray", 1.0)
    assert a._limit_reason(node, {"enabled": False, "limit_at_total": 1, "expires_at": 1}, 100.0) == ""
    assert a._limit_reason(node, None, 100.0) == ""
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": 800, "expires_at": None}, 100.0) == "traffic"
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": 700, "expires_at": None}, 100.0) == "traffic"
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": 801, "expires_at": None}, 100.0) == ""
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": None, "expires_at": 100}, 100.0) == "time"
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": 801, "expires_at": 99}, 100.0) == "time"
    # traffic has priority over time when both are hit
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": 800, "expires_at": 1}, 100.0) == "traffic"
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": None, "expires_at": None}, 100.0) == ""
    # no traffic sample yet -> limit cannot be evaluated, expiry still applies
    cold = Node("pasarguard:c", "pasarguard", "c", "docker")
    assert a._limit_reason(cold, {"enabled": True, "limit_at_total": 1, "expires_at": 50}, 100.0) == "time"
    assert a._limit_reason(cold, {"enabled": True, "limit_at_total": 1, "expires_at": None}, 100.0) == ""
    # malformed values are ignored
    assert a._limit_reason(node, {"enabled": True, "limit_at_total": "bad", "expires_at": "bad"}, 100.0) == ""


def test_evaluate_policies_auto_stop_and_auto_resume(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 1000.0
    node = add_node(a, key="pasarguard:test", state="running", total=1000)
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": 1000, "expires_at": None}}
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)

    a.evaluate_policies()
    assert fake.calls == [("pasarguard:test", "stop")]
    assert node.state == "stopped"
    assert node.auto_stopped is True and node.stop_reason == "traffic" and node.manual_stop is False
    saved = json.loads(Path(a.state_dir, "state.json").read_text(encoding="utf-8"))
    assert saved["nodes"]["pasarguard:test"]["auto_stopped"] is True

    # Still over limit but already stopped: nothing else to do.
    a.evaluate_policies()
    assert fake.calls == [("pasarguard:test", "stop")]

    # Limit removed: auto-resume because the stop was automatic.
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": None}}
    a.evaluate_policies()
    assert fake.calls[-1] == ("pasarguard:test", "start")
    assert node.state == "running"
    assert node.auto_stopped is False and node.stop_reason == "" and node.manual_stop is False


def test_evaluate_policies_respects_manual_stop(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 1000.0
    node = add_node(a, key="pasarguard:test", state="stopped", total=100)
    node.manual_stop = True
    node.auto_stopped = False
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": None}}
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)
    a.evaluate_policies()
    assert fake.calls == []
    assert node.state == "stopped" and node.manual_stop is True

    # Manual stop stays even when the policy is later edited (no auto-resume).
    node.auto_stopped = True  # inconsistent state must still not resume
    node.stop_reason = "traffic"
    a.evaluate_policies()
    assert fake.calls == []
    assert node.state == "stopped"


def test_evaluate_policies_time_limit_and_no_action_when_not_running(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 5000.0
    node = add_node(a, key="pasarguard:test", state="running", total=100)
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": 4000}}
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)
    a.evaluate_policies()
    assert fake.calls == [("pasarguard:test", "stop")]
    assert node.auto_stopped is True and node.stop_reason == "time"

    # A node that is already stopped (externally) is not touched.
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": 4000}}
    node.state = "stopped"
    node.auto_stopped = False
    fake.calls.clear()
    a.evaluate_policies()
    assert fake.calls == []
    assert node.auto_stopped is False


def test_evaluate_policies_failed_auto_stop_does_not_flag_node(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 1000.0
    node = add_node(a, key="pasarguard:test", state="running", total=1000)
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": 500, "expires_at": None}}
    fake = FakeService(stop_result=(False, "still running", "running"))
    monkeypatch.setattr(a, "_service_action", fake)
    a.evaluate_policies()
    assert fake.calls == [("pasarguard:test", "stop")]
    assert node.auto_stopped is False and node.stop_reason == ""
    assert node.state == "running"


def test_evaluate_policies_failed_auto_resume_keeps_flag(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 1000.0
    node = add_node(a, key="pasarguard:test", state="stopped", total=100)
    node.auto_stopped = True
    node.stop_reason = "traffic"
    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": None}}
    fake = FakeService(start_result=(False, "start failed", "stopped"))
    monkeypatch.setattr(a, "_service_action", fake)
    a.evaluate_policies()
    assert fake.calls == [("pasarguard:test", "start")]
    assert node.auto_stopped is True and node.stop_reason == "traffic"
    assert node.state == "stopped"


def test_evaluate_policies_ignores_unknown_policy_keys(make_agent, monkeypatch):
    a = make_agent()
    node = add_node(a, key="pasarguard:test", state="running", total=100)
    a.policies = {"rebecca:other": {"enabled": True, "limit_at_total": 1, "expires_at": None}}
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)
    a.evaluate_policies()
    assert fake.calls == []
    assert node.state == "running"


# --------------------------------------------------------------------------- #
# Manual node actions (start/stop/restart guards)
# --------------------------------------------------------------------------- #


def test_handle_node_action_stop_then_start(make_agent, monkeypatch):
    a = make_agent()
    node = add_node(a, key="pasarguard:test", state="running", total=100)
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)

    ok, msg, err = a._handle_node_action("stop", "pasarguard:test")
    assert ok is True and err == "" and "stopped ok" in msg
    assert fake.calls == [("pasarguard:test", "stop")]
    assert node.state == "stopped" and node.manual_stop is True
    assert node.auto_stopped is False and node.stop_reason == ""

    ok, msg, err = a._handle_node_action("start", "pasarguard:test")
    assert ok is True and err == ""
    assert fake.calls[-1] == ("pasarguard:test", "start")
    assert node.state == "running" and node.manual_stop is False
    assert node.auto_stopped is False and node.stop_reason == ""


def test_handle_node_action_already_running_and_already_stopped(make_agent, monkeypatch):
    a = make_agent()
    node = add_node(a, key="pasarguard:test", state="running", total=100)
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)

    ok, msg, err = a._handle_node_action("start", "pasarguard:test")
    assert (ok, msg, err) == (True, "نود از قبل در حال اجرا بود.", "")
    assert fake.calls == []

    node.state = "stopped"
    ok, msg, err = a._handle_node_action("stop", "pasarguard:test")
    assert (ok, msg, err) == (True, "نود از قبل متوقف بود.", "")
    assert fake.calls == []
    assert node.manual_stop is True and node.auto_stopped is False and node.stop_reason == ""


def test_handle_node_action_blocks_start_when_limited(make_agent, monkeypatch):
    a = make_agent()
    a.now = lambda: 1000.0
    node = add_node(a, key="pasarguard:test", state="stopped", total=1000)
    fake = FakeService()
    monkeypatch.setattr(a, "_service_action", fake)

    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": 900, "expires_at": None}}
    ok, msg, err = a._handle_node_action("start", "pasarguard:test")
    assert ok is False
    assert "سقف ترافیک این نود فعال است" in err
    assert fake.calls == []

    ok, msg, err = a._handle_node_action("restart", "pasarguard:test")
    assert ok is False and "سقف ترافیک این نود فعال است" in err

    a.policies = {"pasarguard:test": {"enabled": True, "limit_at_total": None, "expires_at": 500}}
    ok, msg, err = a._handle_node_action("start", "pasarguard:test")
    assert ok is False and "محدودیت زمانی این نود فعال است" in err
    assert fake.calls == []

    # Disabled policy does not block anything.
    a.policies = {"pasarguard:test": {"enabled": False, "limit_at_total": 1, "expires_at": 1}}
    ok, msg, err = a._handle_node_action("start", "pasarguard:test")
    assert ok is True and err == ""
    assert fake.calls == [("pasarguard:test", "start")]


def test_handle_node_action_unknown_node_and_failure(make_agent, monkeypatch):
    a = make_agent()
    ok, msg, err = a._handle_node_action("start", "pasarguard:nope")
    assert ok is False and "پیدا نشد" in err

    node = add_node(a, key="rebecca:r", kind="rebecca", name="r", mode="binary", state="running", total=10)
    fake = FakeService(stop_result=(False, "stop failed", "running"))
    monkeypatch.setattr(a, "_service_action", fake)
    ok, msg, err = a._handle_node_action("stop", "rebecca:r")
    assert ok is False and err == "stop failed"
    assert node.state == "running" and node.manual_stop is False


# --------------------------------------------------------------------------- #
# Docker / systemd service control
# --------------------------------------------------------------------------- #


class DockerEnv:
    def __init__(self, state="running", systemctl_start=True, systemctl_stop=True, docker_start=True, docker_stop=True):
        self.state = state
        self.systemctl_start = systemctl_start
        self.systemctl_stop = systemctl_stop
        self.docker_start = docker_start
        self.docker_stop = docker_stop
        self.calls = []
        self.sleeps = []

    def run(self, args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        self.calls.append(args)
        prog = args[0]
        if prog == "systemctl":
            verb = args[1]
            if verb == "stop":
                if self.systemctl_stop:
                    self.state = "exited"
                    return CmdResult(0, "", "")
                return CmdResult(1, "", "systemctl stop failed")
            if verb == "start":
                if self.systemctl_start:
                    self.state = "running"
                    return CmdResult(0, "", "")
                return CmdResult(1, "", "systemctl start failed")
        if prog == "docker":
            sub = args[1]
            if sub == "inspect":
                return CmdResult(0, self.state + "\n", "")
            if sub == "stop":
                if self.docker_stop:
                    self.state = "exited"
                    return CmdResult(0, "node\n", "")
                return CmdResult(1, "", "docker stop failed")
            if sub == "start":
                if self.docker_start:
                    self.state = "running"
                    return CmdResult(0, "node\n", "")
                return CmdResult(1, "", "docker start failed")
        return CmdResult(1, "", "unexpected command")

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def count(self, prefix):
        return sum(1 for c in self.calls if c[: len(prefix)] == prefix)


def docker_node(service="node-service.service", container="node", key="pasarguard:test"):
    node = Node(key, "pasarguard", "test", "docker")
    node.service_name = service
    node.container_name = container
    node.state = "running"
    return node


def test_docker_action_stop_via_systemd(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="running")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    node = docker_node()
    ok, notes, state = a._docker_action(node, "stop")
    assert ok is True and state == "stopped"
    assert ["systemctl", "stop", "node-service.service"] in env.calls
    assert env.count(["docker", "stop"]) == 0
    assert "systemctl stop node-service.service: rc=0" in notes


def test_docker_action_stop_falls_back_to_docker_stop(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="running", systemctl_stop=False)
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._docker_action(docker_node(), "stop")
    assert ok is True and state == "stopped"
    assert ["systemctl", "stop", "node-service.service"] in env.calls
    assert ["docker", "stop", "-t", "10", "node"] in env.calls
    assert "rc=1" in notes and "systemctl stop failed" in notes


def test_docker_action_stop_without_unit_uses_docker(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="running")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)
    node = docker_node(service="")
    ok, notes, state = a._docker_action(node, "stop")
    assert ok is True and state == "stopped"
    assert env.count(["systemctl"]) == 0
    assert ["docker", "stop", "-t", "10", "node"] in env.calls


def test_docker_action_start_via_systemd(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="exited")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._docker_action(docker_node(), "start")
    assert ok is True and state == "running"
    assert ["systemctl", "start", "node-service.service"] in env.calls
    assert env.count(["docker", "start"]) == 0
    assert "systemctl start node-service.service: rc=0" in notes


def test_docker_action_start_falls_back_to_docker_start(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="exited", systemctl_start=False)
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._docker_action(docker_node(), "start")
    assert ok is True and state == "running"
    assert env.count(["docker", "inspect"]) >= 6  # six probes before the docker fallback
    assert ["docker", "start", "node"] in env.calls
    assert "systemctl start node-service.service: rc=1" in notes


def test_docker_action_start_failure_reports_stopped(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="exited", systemctl_start=False, docker_start=False)
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._docker_action(docker_node(), "start")
    assert ok is False and state == "stopped"
    assert "docker start: rc=1" in notes and "docker start failed" in notes


def test_docker_action_restart_stops_then_starts(make_agent, monkeypatch):
    a = make_agent()
    env = DockerEnv(state="running")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)
    ok, notes, state = a._docker_action(docker_node(), "restart")
    assert ok is True and state == "running"
    verbs = [c[1] for c in env.calls if c[0] == "systemctl"]
    assert verbs == ["stop", "start"]


def test_docker_action_requires_docker_and_container(make_agent, monkeypatch):
    a = make_agent()
    monkeypatch.setattr(agent.shutil, "which", lambda name: None)
    ok, msg, state = a._docker_action(docker_node(), "stop")
    assert ok is False and "کانتینر داکر این نود پیدا نشد" in msg and state == "running"

    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    node = docker_node(container="")
    ok, msg, state = a._docker_action(node, "start")
    assert ok is False and "کانتینر داکر این نود پیدا نشد" in msg


def test_service_action_invalid_action(make_agent):
    a = make_agent()
    node = docker_node()
    ok, msg, state = a._service_action(node, "explode")
    assert ok is False and "نامعتبر" in msg and state == "running"


class SystemdEnv:
    def __init__(self, action_rc=0, final="active", probes=None):
        self.action_rc = action_rc
        self.final = final
        self.probes = list(probes or [])
        self.calls = []
        self.sleeps = []

    def run(self, args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        self.calls.append(args)
        if len(args) >= 2 and args[1] in ("start", "stop", "restart"):
            return CmdResult(self.action_rc, "", "" if self.action_rc == 0 else "Job failed")
        if len(args) >= 2 and args[1] == "is-active":
            out = self.probes.pop(0) if self.probes else self.final
            return CmdResult(0, (out + "\n") if out else "", "")
        return CmdResult(1, "", "unexpected")

    def sleep(self, seconds):
        self.sleeps.append(seconds)

    def probes(self):
        return [c for c in self.calls if len(c) >= 2 and c[1] == "is-active"]


def binary_node(service="rebecca.service", key="rebecca:r"):
    node = Node(key, "rebecca", "r", "binary")
    node.service_name = service
    node.state = "stopped"
    return node


def test_systemd_action_start_and_stop_success(make_agent, monkeypatch):
    a = make_agent()
    env = SystemdEnv(action_rc=0, final="active")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl" if name == "systemctl" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    node = binary_node()
    ok, notes, state = a._systemd_action(node, "start")
    assert ok is True and state == "running"
    assert ["systemctl", "start", "rebecca.service"] in env.calls
    assert len([c for c in env.calls if c[1] == "is-active"]) == 1

    env2 = SystemdEnv(action_rc=0, final="inactive")
    monkeypatch.setattr(agent, "run_cmd", env2.run)
    ok, notes, state = a._systemd_action(node, "stop")
    assert ok is True and state == "stopped"
    assert ["systemctl", "stop", "rebecca.service"] in env2.calls


def test_systemd_action_failed_command_even_if_active(make_agent, monkeypatch):
    a = make_agent()
    env = SystemdEnv(action_rc=1, final="active")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl" if name == "systemctl" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._systemd_action(binary_node(), "start")
    assert ok is False and state == "running"
    assert "rc=1" in notes and "Job failed" in notes


def test_systemd_action_retries_until_active(make_agent, monkeypatch):
    a = make_agent()
    env = SystemdEnv(action_rc=0, final="inactive", probes=["activating", "active"])
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl" if name == "systemctl" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._systemd_action(binary_node(), "restart")
    assert ok is True and state == "running"
    assert ["systemctl", "restart", "rebecca.service"] in env.calls
    is_active_calls = [c for c in env.calls if c[1] == "is-active"]
    assert len(is_active_calls) == 2
    assert env.sleeps == [0.4, 0.4]


def test_systemd_action_times_out_waiting(make_agent, monkeypatch):
    a = make_agent()
    env = SystemdEnv(action_rc=0, final="activating")
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl" if name == "systemctl" else None)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    monkeypatch.setattr(agent.time, "sleep", env.sleep)

    ok, notes, state = a._systemd_action(binary_node(), "start")
    assert ok is False and state == "starting"
    assert len([c for c in env.calls if c[1] == "is-active"]) == 8
    assert "final state: activating" in notes


def test_systemd_action_missing_unit_or_binary(make_agent, monkeypatch):
    a = make_agent()
    ok, msg, state = a._systemd_action(binary_node(service=""), "start")
    assert ok is False and "سرویس systemd این نود پیدا نشد" in msg

    monkeypatch.setattr(agent.shutil, "which", lambda name: None)
    ok, msg, state = a._systemd_action(binary_node(), "start")
    assert ok is False and "systemctl روی سرور در دسترس نیست" in msg


def test_state_mapping_helpers():
    m = agent.Agent._map_docker_state
    assert m("running") == "running"
    assert m("Running") == "running"
    assert m("restarting") == "restarting"
    assert m("paused") == "paused"
    assert m("removing") == "removing"
    assert m("created") == "stopped"
    assert m("exited") == "stopped"
    assert m("dead") == "stopped"
    assert m("") == "unknown"
    s = agent.Agent._map_systemd_state
    assert s("active") == "running"
    assert s("reloading") == "running"
    assert s("activating") == "starting"
    assert s("deactivating") == "stopping"
    assert s("inactive") == "stopped"
    assert s("failed") == "stopped"
    assert s("dead") == "stopped"
    assert s("") == "unknown"


def test_refresh_states_docker_and_binary(make_agent, monkeypatch):
    a = make_agent()
    d = add_node(a, key="pasarguard:test", state="stopped", mode="docker")
    d.container_name = "node"
    b = add_node(a, key="rebecca:r", kind="rebecca", name="r", state="stopped", mode="binary")
    b.service_name = "rebecca.service"

    def fake_run(args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        if args[:2] == ["docker", "inspect"]:
            return CmdResult(0, "/node\trunning\n", "")
        if args[:2] == ["systemctl", "is-active"]:
            return CmdResult(0, "active\n", "")
        return CmdResult(1, "", "unexpected")

    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", fake_run)
    a.refresh_states()
    assert d.state == "running" and b.state == "running"


# --------------------------------------------------------------------------- #
# Xray traffic sampling and port discovery
# --------------------------------------------------------------------------- #


def test_query_xray_total_caches_working_port(make_agent):
    a = make_agent()
    node = docker_node()
    seen = []

    def fake_stats(n, port, timeout=3.0):
        seen.append(port)
        return 1234 if port == 10086 else None

    a._stats_query = fake_stats
    a._discover_stats_ports = lambda n: [10085, 10086, 10087]
    node.last_port_scan = 0.0
    assert a._query_xray_total(node, 100.0) == 1234
    assert node.stats_port == 10086
    assert seen == [10085, 10086]

    # Cached port is tried first on the next call.
    seen.clear()
    assert a._query_xray_total(node, 101.0) == 1234
    assert seen == [10086]
    assert node.stats_port == 10086


def test_query_xray_total_respects_port_scan_cooldown(make_agent):
    a = make_agent()
    node = docker_node()
    node.stats_port = 0
    node.last_port_scan = 100.0
    scans = []

    def fake_stats(n, port, timeout=3.0):
        return None

    def fake_discover(n):
        scans.append(1)
        return [10085]

    a._stats_query = fake_stats
    a._discover_stats_ports = fake_discover
    assert a._query_xray_total(node, 105.0) is None
    assert scans == [] and node.last_port_scan == 100.0
    assert a._query_xray_total(node, 111.0) is None
    assert scans == [] and node.last_port_scan == 100.0
    assert a._query_xray_total(node, 131.0) is None
    assert scans == [1] and node.last_port_scan == 131.0


def test_query_xray_total_resets_stale_port(make_agent):
    a = make_agent()
    node = docker_node()
    node.stats_port = 10085
    node.last_port_scan = 50.0
    calls = []

    def fake_stats(n, port, timeout=3.0):
        calls.append(port)
        return None

    a._stats_query = fake_stats
    a._discover_stats_ports = lambda n: [10086]
    # 10085 fails, cooldown expired -> scans 10086, still fails
    assert a._query_xray_total(node, 200.0) is None
    assert calls == [10085, 10086]
    assert node.stats_port == 0
    assert node.last_port_scan == 200.0


def test_discover_stats_ports_does_not_treat_pasarguard_api_port_as_xray(make_agent, monkeypatch):
    a = make_agent()
    node = docker_node()
    node.kind = "pasarguard"
    node.container_id = "cid-1"
    node.service_port = 1010
    node.api_port = 1011
    node.env_api_port = 0
    monkeypatch.setattr(agent, "listening_ports_in_container", lambda cid: [] if cid == "cid-1" else [999])
    assert a._discover_stats_ports(node) == []

    # Once the xray process inside the container is running, its own port is used.
    monkeypatch.setattr(agent, "listening_ports_in_container", lambda cid: [23976] if cid == "cid-1" else [])
    assert a._discover_stats_ports(node) == [23976]

    # The container id is required; without it no /proc lookup is possible.
    node.container_id = ""
    assert a._discover_stats_ports(node) == []

    # Rebecca keeps XRAY_API_PORT from .env (and api_port is the same value).
    rb = docker_node(service="rb.service", container="rb", key="rebecca:rb")
    rb.kind = "rebecca"
    rb.container_id = "cid-2"
    rb.api_port = 10086
    rb.env_api_port = 10086
    monkeypatch.setattr(agent, "listening_ports_in_container", lambda cid: [])
    assert a._discover_stats_ports(rb) == [10086]


def test_sample_traffic_all_prefers_xray_per_node(make_agent):
    a = make_agent()
    n = add_node(a, key="pasarguard:test", state="running", total=None)
    a._query_xray_total = lambda node, now: 1000
    a.sample_traffic_all(10.0)
    assert (n.traffic.total, n.traffic.source) == (1000, "xray")
    a._query_xray_total = lambda node, now: 1600
    a.sample_traffic_all(11.0)
    assert n.traffic.total == 1600
    assert n.traffic.rate == 600.0


def test_sample_traffic_all_nic_fallback_only_for_single_node(make_agent):
    a = make_agent()
    n = add_node(a, key="pasarguard:test", state="running")
    a._query_xray_total = lambda node, now: None
    a.net.snapshot = {"rx_total": 500, "tx_total": 200, "rx_rate": 0.0, "tx_rate": 0.0}
    a.sample_traffic_all(1.0)
    assert (n.traffic.total, n.traffic.source) == (700, "nic")

    a.net.snapshot = {"rx_total": 600, "tx_total": 300, "rx_rate": 0.0, "tx_rate": 0.0}
    a.sample_traffic_all(2.0)
    assert n.traffic.total == 900
    assert n.traffic.rate == 200.0

    # With more than one node the host NIC would double count -> sampling fails.
    other = add_node(a, key="pasarguard:other", name="other", state="running")
    a.net.snapshot = {"rx_total": 99999, "tx_total": 99999, "rx_rate": 0.0, "tx_rate": 0.0}
    a.sample_traffic_all(3.0)
    assert n.traffic.total == 900 and n.traffic.rate == 0.0
    assert other.traffic.source == "" and other.traffic.ok is False


def test_sample_traffic_all_marks_stopped_nodes_idle(make_agent):
    a = make_agent()
    n = add_node(a, key="pasarguard:test", state="stopped", total=500)
    calls = []
    a._query_xray_total = lambda node, now: calls.append(node.key) or 999
    a.sample_traffic_all(10.0)
    assert calls == []
    assert n.traffic.total == 500 and n.traffic.rate == 0.0 and n.traffic.ok is True


# --------------------------------------------------------------------------- #
# Node logs
# --------------------------------------------------------------------------- #


def test_handle_node_logs_docker_and_binary(make_agent, monkeypatch):
    a = make_agent()
    d = add_node(a, key="pasarguard:test", state="running", mode="docker")
    d.container_name = "node"
    b = add_node(a, key="rebecca:r", kind="rebecca", name="r", state="running", mode="binary")
    b.service_name = "rebecca.service"
    calls = []

    def fake_shell(command, timeout):
        calls.append((command, timeout))
        return CmdResult(0, "line1\nline2\n", "")

    monkeypatch.setattr(agent, "shell_command", fake_shell)

    ok, out, err = a._handle_node_logs({"key": "pasarguard:test", "lines": 5})
    assert ok is True and out == "line1\nline2\n" and err == ""
    assert calls[-1] == ("docker logs --tail 20 --timestamps node 2>&1", 25.0)

    ok, out, err = a._handle_node_logs({"key": "rebecca:r", "lines": 5000})
    assert ok is True
    assert calls[-1] == ("journalctl -u rebecca.service -n 1000 --no-pager -o short-iso 2>&1", 25.0)

    ok, out, err = a._handle_node_logs({"key": "rebecca:r"})
    assert ok is True
    assert calls[-1][0] == "journalctl -u rebecca.service -n 120 --no-pager -o short-iso 2>&1"


def test_handle_node_logs_errors(make_agent, monkeypatch):
    a = make_agent()
    d = add_node(a, key="pasarguard:test", state="running", mode="docker")
    d.container_name = "node"
    empty = add_node(a, key="rebecca:r", kind="rebecca", name="r", state="running", mode="binary")

    ok, out, err = a._handle_node_logs({"key": "pasarguard:nope"})
    assert ok is False and err == "نود پیدا نشد."

    ok, out, err = a._handle_node_logs({"key": "rebecca:r"})
    assert ok is False and "سرویس systemd این نود پیدا نشد" in err

    d.container_name = ""
    ok, out, err = a._handle_node_logs({"key": "pasarguard:test"})
    assert ok is False and "کانتینر داکر این نود پیدا نشد" in err

    d.container_name = "node"
    monkeypatch.setattr(agent, "shell_command", lambda command, timeout: CmdResult(1, "", "boom"))
    ok, out, err = a._handle_node_logs({"key": "pasarguard:test", "lines": 50})
    assert ok is False and err == "boom" and out == "boom"


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


def test_handle_command_cmd_exec(make_agent, monkeypatch):
    a = make_agent()
    calls = []

    def fake_shell(command, timeout):
        calls.append((command, timeout))
        return CmdResult(0, "hi\n", "")

    monkeypatch.setattr(agent, "shell_command", fake_shell)
    ok, out, err = a.handle_command("cmd.exec", {"command": "  echo hi  ", "timeout": 10})
    assert (ok, out, err) == (True, "hi\n", "")
    assert calls == [("echo hi", 10.0)]

    # timeout clamping + default
    a.handle_command("cmd.exec", {"command": "x", "timeout": 999})
    assert calls[-1][1] == 60.0
    a.handle_command("cmd.exec", {"command": "x", "timeout": 0})
    assert calls[-1][1] == 1.0
    a.handle_command("cmd.exec", {"command": "x", "timeout": -5})
    assert calls[-1][1] == 1.0
    a.handle_command("cmd.exec", {"command": "x"})
    assert calls[-1][1] == 30.0
    a.handle_command("cmd.exec", {"command": "x", "timeout": "bad"})
    assert calls[-1][1] == 30.0


def test_handle_command_cmd_exec_errors(make_agent, monkeypatch):
    a = make_agent()
    calls = []

    def fake_shell(command, timeout):
        calls.append((command, timeout))
        return CmdResult(0, "", "")

    monkeypatch.setattr(agent, "shell_command", fake_shell)
    ok, out, err = a.handle_command("cmd.exec", {"command": "   "})
    assert (ok, out, err) == (False, "", "دستور خالی است.")
    assert calls == []
    ok, out, err = a.handle_command("cmd.exec", None)
    assert ok is False and err == "دستور خالی است."

    monkeypatch.setattr(agent, "shell_command", lambda c, t: CmdResult(2, "out", "bad things"))
    ok, out, err = a.handle_command("cmd.exec", {"command": "false", "timeout": 10})
    assert ok is False and err == "exit code 2"
    assert out == "out\nbad things"

    monkeypatch.setattr(agent, "shell_command", lambda c, t: CmdResult(124, "", "timeout"))
    ok, out, err = a.handle_command("cmd.exec", {"command": "sleep 99", "timeout": 10})
    assert ok is False and err == "مهلت اجرای دستور (10 ثانیه) تمام شد."
    assert out == "timeout"


def test_handle_command_dispatch(make_agent, monkeypatch):
    a = make_agent()
    ok, out, err = a.handle_command("nope.nope", {})
    assert ok is False and "پشتیبانی‌نشده" in err
    ok, out, err = a.handle_command("node.fly", {})
    assert ok is False and "پشتیبانی‌نشده" in err

    node = add_node(a, key="pasarguard:test", state="running", total=10)
    seen = []
    monkeypatch.setattr(a, "_service_action", lambda n, action: seen.append(action) or (True, "ok", "stopped" if action == "stop" else "running"))
    ok, out, err = a.handle_command("node.stop", {"key": "pasarguard:test"})
    assert ok is True and seen == ["stop"] and node.manual_stop is True

    monkeypatch.setattr(a, "_handle_node_logs", lambda payload: (True, "log for " + str(payload.get("lines")), ""))
    ok, out, err = a.handle_command("node.logs", {"key": "pasarguard:test", "lines": 33})
    assert ok is True and out == "log for 33"


def test_handle_command_discover(make_agent, monkeypatch):
    a = make_agent()
    monkeypatch.setattr(a, "run_discovery", lambda: True)
    monkeypatch.setattr(a, "refresh_states", lambda: None)
    ok, out, err = a.handle_command("discover", {})
    assert ok is True and out == "discovery ok: 0 node(s) detected" and err == ""

    add_node(a, key="pasarguard:test", state="running")
    ok, out, err = a.handle_command("discover", {})
    assert ok is True and out == "discovery ok: 1 node(s) detected"

    monkeypatch.setattr(a, "run_discovery", lambda: False)
    ok, out, err = a.handle_command("discover", {})
    assert ok is False and "discovery partial: 1 node(s)" in out and err == "docker ps failed"


def test_update_agent_branches(make_agent, monkeypatch, tmp_path):
    a = make_agent()
    up_to_date = f'#!/usr/bin/env python3\nAGENT_VERSION = "{AGENT_VERSION}"\nclass Agent:\n    pass\n'
    a.http_get_text = lambda path, timeout=20.0: up_to_date
    ok, out, err = a._update_agent()
    assert ok is True and "آخرین نسخه" in out and AGENT_VERSION in out and err == ""
    assert a.exit_after_result is False

    a.http_get_text = lambda path, timeout=20.0: "print('not the agent')"
    ok, out, err = a._update_agent()
    assert ok is False and "فایل دریافتی معتبر نیست" in err

    bad_syntax = 'AGENT_VERSION = "9.9.9"\nclass Agent(:\n'
    a.http_get_text = lambda path, timeout=20.0: bad_syntax
    ok, out, err = a._update_agent()
    assert ok is False and "خطای نگارشی" in err

    # Successful update writes to the (patched) __file__ location.
    target = tmp_path / "installed_agent.py"
    target.write_text("# old agent\n", encoding="utf-8")
    monkeypatch.setattr(agent, "__file__", str(target))
    new_src = '#!/usr/bin/env python3\nAGENT_VERSION = "9.9.9"\nclass Agent:\n    pass\n'
    a.http_get_text = lambda path, timeout=20.0: new_src
    ok, out, err = a._update_agent()
    assert ok is True and err == "" and "9.9.9" in out and AGENT_VERSION in out
    assert target.read_text(encoding="utf-8") == new_src
    assert (tmp_path / "installed_agent.py.bak").read_text(encoding="utf-8") == "# old agent\n"
    assert a.exit_after_result is True and a.stop_event.is_set()


# --------------------------------------------------------------------------- #
# Heartbeat, timing, serialization
# --------------------------------------------------------------------------- #


def test_apply_timing_clamps_values(make_agent):
    a = make_agent()
    a._apply_timing({"push_interval": 1, "sample_interval": 0.1})
    assert (a.push_interval, a.sample_interval) == (2.0, 1.0)
    a._apply_timing({"push_interval": 999, "sample_interval": 99})
    assert (a.push_interval, a.sample_interval) == (60.0, 10.0)
    a._apply_timing({"push_interval": 10, "sample_interval": 2})
    assert (a.push_interval, a.sample_interval) == (10.0, 2.0)
    # unknown / zero / invalid values keep previous settings
    a._apply_timing({"push_interval": 0, "sample_interval": -1})
    assert (a.push_interval, a.sample_interval) == (10.0, 2.0)
    a._apply_timing({"push_interval": "abc", "sample_interval": None})
    assert (a.push_interval, a.sample_interval) == (10.0, 2.0)


def test_apply_server_time(make_agent):
    a = make_agent()
    assert a.time_offset == 0.0
    for bad in (None, "x", 5, True, 999):
        a._apply_server_time(bad)
        assert a.time_offset == 0.0
    server_time = int(time.time()) + 3600
    a._apply_server_time(server_time)
    assert 3590 < a.time_offset < 3610
    assert abs(a.now() - server_time) < 5


def test_handle_heartbeat_response(make_agent):
    a = make_agent()
    assert a.wake.is_set() is False
    a.handle_heartbeat_response(
        {
            "push_interval": 7,
            "sample_interval": 1.5,
            "server_time": 2_000_000_000,
            "policies": {
                "pasarguard:test": {"enabled": True, "limit_at_total": 10, "expires_at": None},
                "bad": "not-a-dict",
            },
            "commands": [
                {"id": 1, "kind": "cmd.exec", "payload": {"command": "echo hi"}},
                {"kind": "no-id"},
                "junk",
            ],
        }
    )
    assert a.push_interval == 7.0 and a.sample_interval == 1.5
    assert abs(a.now() - 2_000_000_000) < 5
    assert a.policies == {"pasarguard:test": {"enabled": True, "limit_at_total": 10, "expires_at": None}}
    assert a.wake.is_set() is True
    assert a.command_queue.qsize() == 1
    queued = a.command_queue.get_nowait()
    assert queued["id"] == 1 and queued["kind"] == "cmd.exec"

    # Non-dict policies / non-list commands are ignored.
    a.handle_heartbeat_response({"policies": ["x"], "commands": "nope"})
    assert a.policies == {"pasarguard:test": {"enabled": True, "limit_at_total": 10, "expires_at": None}}
    assert a.command_queue.empty()
    # Missing keys keep current timing.
    a.handle_heartbeat_response({})
    assert a.push_interval == 7.0 and a.sample_interval == 1.5


def test_register_success_and_failures(make_agent, monkeypatch):
    a = make_agent({"panel_url": "http://panel.test:8080", "token": "enroll-123"})
    calls = []
    server_time = int(time.time()) + 60

    def fake_post(path, body, token=None, timeout=15.0):
        calls.append({"path": path, "body": body, "token": token, "timeout": timeout})
        return {
            "ok": True,
            "server_id": 7,
            "agent_token": "agent-tok",
            "name": "srv",
            "push_interval": 9,
            "sample_interval": 1.0,
            "server_time": server_time,
        }

    a.http_post = fake_post
    a.register()
    assert len(calls) == 1
    call = calls[0]
    assert call["path"] == "/api/agent/register"
    assert call["token"] is None and call["timeout"] == 20.0
    assert call["body"]["token"] == "enroll-123"
    assert call["body"]["agent_version"] == AGENT_VERSION
    assert "hostname" in call["body"] and "local_ip" in call["body"]
    assert a.agent_token == "agent-tok" and a.server_id == 7
    assert a.push_interval == 9.0
    saved_cfg = json.loads(Path(a.config_path).read_text(encoding="utf-8"))
    assert saved_cfg["agent_token"] == "agent-tok" and saved_cfg["server_id"] == 7
    assert saved_cfg["token"] == "enroll-123" and saved_cfg["panel_url"] == "http://panel.test:8080"

    # Missing token configured -> no HTTP call.
    a.enroll_token = ""
    with pytest.raises(PanelError) as exc:
        a.register()
    assert exc.value.status == 0 and exc.value.transient is True
    assert len(calls) == 1

    # Response without agent_token is rejected.
    b = make_agent({"panel_url": "http://panel.test", "token": "t"})
    b.http_post = lambda path, body, token=None, timeout=15.0: {"ok": True, "server_id": 1}
    with pytest.raises(PanelError):
        b.register()


def test_panel_error_transient_flag():
    assert PanelError(0, "network").transient is True
    assert PanelError(401, "unauthorized").transient is False
    assert PanelError(500, "boom").transient is False
    assert PanelError(403, "").detail == "خطای نامشخص"


def test_serialize_node_and_build_heartbeat(make_agent):
    a = make_agent()
    a.collect_server_metrics = lambda: {"cpu_pct": 12.5, "mem_total": 100, "cores": 2}
    a.collect_node_metrics = lambda: None

    cold = add_node(a, key="rebecca:a", kind="rebecca", name="a", mode="binary", state="stopped")
    hot = add_node(a, key="pasarguard:b", name="b", state="running", total=None)
    hot.traffic.update(1000, "xray", 1.0)
    hot.traffic.update(1500, "xray", 2.0)
    hot.auto_stopped = True
    hot.stop_reason = "traffic"
    hot.container_name = "node"
    hot.service_name = "pg-node-service.service"
    hot.version = "1.2.3"

    payload = a.build_heartbeat()
    assert payload["agent_version"] == AGENT_VERSION
    assert payload["server"] == {"cpu_pct": 12.5, "mem_total": 100, "cores": 2}
    assert payload["discovery_ok"] is False  # no discovery ran yet
    assert [n["key"] for n in payload["nodes"]] == ["pasarguard:b", "rebecca:a"]

    item = payload["nodes"][0]
    assert item["kind"] == "pasarguard" and item["name"] == "b" and item["mode"] == "docker"
    assert item["container_name"] == "node" and item["service_name"] == "pg-node-service.service"
    assert item["state"] == "running" and item["auto_stopped"] is True and item["stop_reason"] == "traffic"
    assert item["traffic_total"] == 1500 and item["traffic_ok"] is True
    assert item["traffic_rate"] == 500.0 and item["traffic_source"] == "xray"
    assert item["version"] == "1.2.3"
    assert item["api_port"] == 0 and item["stats_port"] == 0

    cold_item = payload["nodes"][1]
    assert cold_item["traffic_total"] == 0 and cold_item["traffic_ok"] is False
    assert cold_item["traffic_rate"] == 0.0 and cold_item["traffic_source"] == ""
    assert cold_item["state"] == "stopped"


def test_serialize_node_includes_stats_port(make_agent):
    a = make_agent()
    node = Node("pasarguard:test", "pasarguard", "test", "docker")
    node.api_port = 0
    node.stats_port = 10085
    node.traffic.update(500, "xray", 1.0)
    item = a.serialize_node(node)
    assert item["api_port"] == 10085 and item["stats_port"] == 10085
    node.api_port = 20000
    assert a.serialize_node(node)["api_port"] == 20000


# --------------------------------------------------------------------------- #
# State persistence
# --------------------------------------------------------------------------- #


def test_save_state_and_restore(make_agent):
    a = make_agent()
    node = add_node(a, key="pasarguard:test", state="running", total=None)
    node.traffic.update(500, "xray", 1.0)
    node.traffic.update(800, "xray", 2.0)
    node.auto_stopped = True
    node.stop_reason = "traffic"
    node.manual_stop = False
    a.state_dirty = True
    a.save_state()

    state_file = Path(a.state_dir, "state.json")
    data = json.loads(state_file.read_text(encoding="utf-8"))
    assert data["version"] == 1 and isinstance(data["saved_at"], int)
    saved = data["nodes"]["pasarguard:test"]
    assert saved["auto_stopped"] is True and saved["stop_reason"] == "traffic" and saved["manual_stop"] is False
    assert saved["traffic"] == {"total": 800, "last_raw": 800, "source": "xray"}
    assert a.state_dirty is False
    if os.name == "posix":
        assert stat.S_IMODE(state_file.stat().st_mode) == 0o600

    # A fresh agent loads the file during __init__ and restores it onto the node.
    a2 = make_agent()
    assert "pasarguard:test" in a2.saved_state
    restored = Node("pasarguard:test", "pasarguard", "test", "docker")
    a2._restore_node_state(restored)
    assert restored.auto_stopped is True and restored.stop_reason == "traffic" and restored.manual_stop is False
    assert restored.traffic.total == 800 and restored.traffic.last_raw == 800
    assert restored.traffic.source == "xray" and restored.traffic.ok is True
    assert restored.traffic.rate == 0.0

    unknown = Node("pasarguard:unknown", "pasarguard", "unknown", "docker")
    a2._restore_node_state(unknown)
    assert unknown.auto_stopped is False and unknown.traffic.total is None


def test_save_state_respects_dirty_flag_and_retention(make_agent):
    a = make_agent()
    add_node(a, key="pasarguard:test", state="running", total=100)
    a.state_dirty = True
    a.save_state()
    state_file = Path(a.state_dir, "state.json")
    mtime = state_file.stat().st_mtime_ns

    # state_dirty is False now -> save_state() must not rewrite the file.
    state_file.write_text('{"version": 1, "nodes": {}}', encoding="utf-8")
    a.save_state()
    assert json.loads(state_file.read_text(encoding="utf-8")) == {"version": 1, "nodes": {}}
    assert state_file.stat().st_mtime_ns >= mtime

    # Live nodes are merged with recently saved nodes that are not present anymore.
    a.save_state(force=True)
    assert "pasarguard:test" in json.loads(state_file.read_text(encoding="utf-8"))["nodes"]

    old = {
        "version": 1,
        "nodes": {"pasarguard:old": {"traffic": {"total": 1}, "ts": int(time.time()) - agent.STATE_KEEP_SECONDS - 100}},
    }
    state_file.write_text(json.dumps(old), encoding="utf-8")
    a3 = make_agent()
    a3.save_state(force=True)
    merged = json.loads(state_file.read_text(encoding="utf-8"))["nodes"]
    assert merged == {}


def test_load_state_ignores_corrupt_file(make_agent, tmp_path):
    state_dir = tmp_path / "corrupt-state"
    state_dir.mkdir()
    (state_dir / "state.json").write_text("{not json", encoding="utf-8")
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"panel_url": "http://127.0.0.1:9"}), encoding="utf-8")
    a = agent.Agent(config_path=str(cfg), state_dir=str(state_dir), opt_dir=str(tmp_path / "opt"))
    assert a.saved_state == {}


def test_persist_config_keeps_fields_and_restricts_mode(make_agent):
    a = make_agent({"panel_url": "http://panel.test", "token": "enroll", "insecure": True, "custom": "keep"})
    a.agent_token = "agent-token-value"
    a.server_id = 42
    a._persist_config()
    data = json.loads(Path(a.config_path).read_text(encoding="utf-8"))
    assert data["panel_url"] == "http://panel.test"
    assert data["token"] == "enroll"
    assert data["insecure"] is True
    assert data["custom"] == "keep"
    assert data["agent_token"] == "agent-token-value"
    assert data["server_id"] == 42
    if os.name == "posix":
        assert stat.S_IMODE(Path(a.config_path).stat().st_mode) == 0o600


# --------------------------------------------------------------------------- #
# Discovery
# --------------------------------------------------------------------------- #


def test_docker_node_meta_parsing(make_agent, tmp_path):
    a = make_agent()
    opt = Path(a.opt_dir)
    (opt / "pg-node").mkdir(parents=True)
    (opt / "pg-node" / ".env").write_text(
        "SERVICE_PORT=1011\nAPI_PORT=1012\nXRAY_API_PORT=10085\n", encoding="utf-8"
    )
    units = {"pg-node-service.service", "finlad-service.service"}
    meta = a._docker_node_meta("node", "pasarguard/node:latest", "pg-node", "", "cid-1", units)
    assert meta["kind"] == "pasarguard" and meta["name"] == "pg-node" and meta["mode"] == "docker"
    assert meta["service_name"] == "pg-node-service.service"
    assert meta["container_name"] == "node" and meta["container_id"] == "cid-1"
    assert meta["app_dir"] == str(opt / "pg-node")
    assert meta["data_dir"] == "/var/lib/pg-node"
    assert (meta["service_port"], meta["api_port"], meta["env_api_port"]) == (1011, 1012, 10085)

    # No unit file available -> service_name is empty, API port comes from .env.
    meta2 = a._docker_node_meta("finlad", "pasarguard/node:latest", "", "", "cid-2", set())
    assert meta2["kind"] == "pasarguard" and meta2["name"] == "finlad"
    assert meta2["service_name"] == "" and meta2["api_port"] == 0

    # Rebecca in docker: API port is XRAY_API_PORT, service unit name <name>.service.
    (opt / "rb").mkdir()
    (opt / "rb" / ".env").write_text("SERVICE_PORT=5000\nXRAY_API_PORT=10086\nREBECCA_DATA_DIR=/srv/rb\n")
    meta3 = a._docker_node_meta("rebecca", "ghcr.io/x/rebecca-node:1.0", "rb", "", "cid-3", {"rb.service"})
    assert meta3["kind"] == "rebecca" and meta3["name"] == "rb"
    assert meta3["service_name"] == "rb.service"
    assert meta3["api_port"] == 10086 and meta3["env_api_port"] == 10086
    assert meta3["data_dir"] == "/srv/rb" and meta3["service_port"] == 5000

    # Unrelated containers are ignored.
    assert a._docker_node_meta("x", "nginx:latest", "x", "", "cid", units) is None
    assert a._docker_node_meta("x", "rebecca/web:1", "x", "", "cid", units) is None
    # Empty derived name is rejected.
    assert a._docker_node_meta("!!!", "pasarguard/node:latest", "!!!", "", "cid", units) is None


def test_scan_rebecca_binary(make_agent):
    a = make_agent()
    opt = Path(a.opt_dir)
    rb = opt / "rb"
    (rb / "bin").mkdir(parents=True)
    (rb / "bin" / "rebecca-node").write_text("#!/bin/sh\n", encoding="utf-8")
    (rb / ".env").write_text("SERVICE_PORT=6000\nXRAY_API_PORT=10087\nREBECCA_DATA_DIR=/data/rb\n", encoding="utf-8")

    marker = opt / "rb2"
    marker.mkdir()
    (marker / ".install-mode").write_text("binary\n", encoding="utf-8")

    other = opt / "unrelated"
    other.mkdir()
    (other / "readme.txt").write_text("hi", encoding="utf-8")

    descs = a._scan_rebecca_binary({"rb.service"})
    assert set(descs) == {"rebecca:rb", "rebecca:rb2"}
    rb_meta = descs["rebecca:rb"]
    assert rb_meta["kind"] == "rebecca" and rb_meta["mode"] == "binary"
    assert rb_meta["service_name"] == "rb.service" and rb_meta["container_name"] == ""
    assert rb_meta["service_port"] == 6000 and rb_meta["api_port"] == 10087
    assert rb_meta["env_api_port"] == 10087 and rb_meta["data_dir"] == "/data/rb"
    assert descs["rebecca:rb2"]["service_name"] == ""
    assert descs["rebecca:rb2"]["data_dir"] == "/var/lib/rb2"


def test_apply_discovery_adds_updates_and_removes(make_agent):
    a = make_agent()
    descs = {
        "pasarguard:pg-node": {
            "kind": "pasarguard", "name": "pg-node", "mode": "docker",
            "service_name": "pg-node-service.service", "container_name": "node",
            "container_id": "cid-1", "app_dir": "/opt/pg-node", "data_dir": "/var/lib/pg-node",
            "service_port": 1011, "api_port": 1012, "env_api_port": 10085,
        }
    }
    new_nodes = a._apply_discovery(descs)
    assert [n.key for n in new_nodes] == ["pasarguard:pg-node"]
    node = a.nodes["pasarguard:pg-node"]
    assert node.state == "unknown" and node.container_name == "node"
    node.state = "running"
    node.auto_stopped = True
    node.stop_reason = "traffic"

    # Second discovery updates metadata but keeps runtime/traffic state.
    descs["pasarguard:pg-node"]["container_id"] = "cid-2"
    assert a._apply_discovery(descs) == []
    assert a.nodes["pasarguard:pg-node"] is node
    assert node.container_id == "cid-2" and node.stats_port == 0
    assert node.state == "running" and node.auto_stopped is True and node.stop_reason == "traffic"

    # A node that vanished is removed from the live map.
    assert a._apply_discovery({}) == []
    assert "pasarguard:pg-node" not in a.nodes


def test_run_discovery_discovers_docker_and_keeps_nodes_on_docker_failure(make_agent, monkeypatch):
    a = make_agent()
    opt = Path(a.opt_dir)
    (opt / "pg-node").mkdir(parents=True)
    (opt / "pg-node" / ".env").write_text("SERVICE_PORT=1011\n", encoding="utf-8")

    docker_ok = {"value": True}

    def fake_run(args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        prog = os.path.basename(str(args[0]))
        if prog == "docker" and args[1] == "ps":
            if not docker_ok["value"]:
                return CmdResult(1, "", "Cannot connect to the Docker daemon")
            line = "node\tpasarguard/node:latest\trunning\tpg-node\t\tcid-1"
            return CmdResult(0, line + "\n", "")
        if prog == "systemctl" and args[1] == "list-unit-files":
            return CmdResult(0, "pg-node-service.service enabled\n", "")
        return CmdResult(1, "", "unexpected")

    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", fake_run)
    monkeypatch.setattr(a, "enrich_version", lambda node: None)

    assert a.run_discovery() is True
    assert a.discovery_ok is True
    assert list(a.nodes) == ["pasarguard:pg-node"]
    node = a.nodes["pasarguard:pg-node"]
    assert node.container_name == "node" and node.service_name == "pg-node-service.service"
    assert node.app_dir == str(opt / "pg-node") and node.service_port == 1011

    # Docker daemon failure: discovery reports False but keeps the previous docker node.
    docker_ok["value"] = False
    assert a.run_discovery() is False
    assert a.discovery_ok is False
    assert list(a.nodes) == ["pasarguard:pg-node"]

    # Docker still down but node had vanished? Existing nodes are preserved as long as docker fails.
    docker_ok["value"] = True
    assert a.run_discovery() is True
    assert "pasarguard:pg-node" in a.nodes


def test_run_discovery_ignores_non_node_containers(make_agent, monkeypatch):
    a = make_agent()
    (Path(a.opt_dir)).mkdir(parents=True, exist_ok=True)

    def fake_run(args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        prog = os.path.basename(str(args[0]))
        if prog == "docker" and args[1] == "ps":
            lines = [
                "web\tnginx:latest\trunning\tweb\t\tcid-9",
                "node\tpasarguard/node:latest\trunning\tpg-node\t\tcid-1",
            ]
            return CmdResult(0, "\n".join(lines) + "\n", "")
        if prog == "systemctl" and args[1] == "list-unit-files":
            return CmdResult(0, "", "")
        return CmdResult(1, "", "unexpected")

    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(agent, "run_cmd", fake_run)
    monkeypatch.setattr(a, "enrich_version", lambda node: None)
    assert a.run_discovery() is True
    assert list(a.nodes) == ["pasarguard:pg-node"]


# --------------------------------------------------------------------------- #
# CLI / run() early exits
# --------------------------------------------------------------------------- #


def test_parse_args_and_run_early_exits(make_agent, monkeypatch, tmp_path):
    args = agent.parse_args(["--once", "--register-only", "--verbose", "--config", "/x/c.json", "--opt-dir", "/opt"])
    assert args.once is True and args.register_only is True and args.verbose is True
    assert args.config == "/x/c.json" and args.opt_dir == "/opt"

    # No panel_url -> config error exit code 2.
    a = agent.Agent(config_path=str(tmp_path / "missing.json"), state_dir=str(tmp_path / "s"), opt_dir=str(tmp_path / "o"))
    assert a.panel_url == ""
    assert a.run() == 2

    # register_only with existing token -> no network, exit 0.
    b = make_agent({"panel_url": "http://panel.test", "agent_token": "already"})
    b.register_only = True
    b.http_post = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not call the panel"))
    assert b.run() == 0

    # Running normally without any token -> exit 2.
    c = make_agent({"panel_url": "http://panel.test"})
    assert c.run() == 2

    # register_only failure -> exit 1.
    d = make_agent({"panel_url": "http://panel.test", "token": "bad"})
    d.register_only = True

    def fail_post(path, body, token=None, timeout=15.0):
        raise PanelError(403, "توکن نصب نامعتبر یا منقضی شده است")

    d.http_post = fail_post
    assert d.run() == 1


def test_agent_reads_config_defaults(make_agent):
    a = make_agent({"panel_url": "http://panel.test/", "token": "t", "push_interval": 1})
    assert a.panel_url == "http://panel.test"
    assert a.push_interval == 2.0  # clamped to MIN_PUSH_INTERVAL
    assert a.sample_interval == 3.0
    assert a.agent_token == "" and a.server_id == 0


def test_agent_config_overrides_sample_interval(make_agent):
    a = make_agent({"panel_url": "http://panel.test/", "sample_interval": 0.1})
    assert a.sample_interval == 1.0  # clamped to MIN_SAMPLE_INTERVAL
    b = make_agent({"panel_url": "http://panel.test/", "sample_interval": 99})
    assert b.sample_interval == 10.0  # clamped to MAX_SAMPLE_INTERVAL
    c = make_agent({"panel_url": "http://panel.test/", "sample_interval": 5})
    assert c.sample_interval == 5.0


def test_default_timing_constants_are_light_on_nodes():
    assert agent.DEFAULT_PUSH_INTERVAL == 10.0
    assert agent.DEFAULT_SAMPLE_INTERVAL == 3.0
    assert agent.STATE_REFRESH_INTERVAL >= 10.0
    assert agent.DISCOVERY_INTERVAL >= 120.0
    assert agent.DISK_REFRESH >= 900.0
    assert agent.VERSION_REFRESH >= 1800.0


def test_traffic_loop_respects_sample_interval(make_agent):
    a = make_agent()
    a.sample_interval = 3.0
    a.last_discovery = time.time()  # keep discovery out of this test
    samples = []
    a.sample_network = lambda now: {}
    a.refresh_states = lambda: None
    a.sample_traffic_all = lambda now: samples.append(time.monotonic())
    a.evaluate_policies = lambda: None

    thread = threading.Thread(target=a.traffic_loop, daemon=True)
    thread.start()
    try:
        time.sleep(0.2)
        # Heartbeat responses set the wake event; that must not trigger an early sample.
        a.wake.set()
        time.sleep(0.5)
    finally:
        a.stop_event.set()
        a.wake.set()
        thread.join(timeout=3.0)
    assert not thread.is_alive()
    assert len(samples) == 1


def test_collect_node_metrics_throttles_docker_stats(make_agent, monkeypatch):
    a = make_agent()
    node = add_node(a, key="pasarguard:p", state="running", mode="docker")
    node.container_name = "node"
    calls = []

    def fake_run(args, timeout=10.0, input_text=None, env=None):
        calls.append(list(args))
        return CmdResult(
            0,
            json.dumps({"Name": "node", "CPUPerc": "1.5%", "MemUsage": "10MiB / 1GiB", "PIDs": "3"}) + "\n",
            "",
        )

    monkeypatch.setattr(agent, "run_cmd", fake_run)
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)

    a.collect_node_metrics()
    assert len(calls) == 1 and calls[0][:2] == ["docker", "stats"]
    assert node.cpu_pct == 1.5 and node.pids == 3
    assert node.mem_bytes == 10 * 1024 ** 2 and node.mem_limit_bytes == 1024 ** 3

    # Cached: a second heartbeat within NODE_METRICS_INTERVAL does not call docker again.
    a.collect_node_metrics()
    assert len(calls) == 1 and node.cpu_pct == 1.5

    # A newly running container not in the cache is sampled immediately.
    other = add_node(a, key="pasarguard:other", name="other", state="running", mode="docker")
    other.container_name = "other"
    a.collect_node_metrics()
    assert len(calls) == 2

    # Forced refresh always queries docker stats.
    a.collect_node_metrics(force=True)
    assert len(calls) == 3


# --------------------------------------------------------------------------- #
# Node deletion
# --------------------------------------------------------------------------- #


class DeleteEnv:
    """Fake systemctl/docker runner for node deletion tests."""

    def __init__(self, disable_rc=0, stop_rc=0, active="inactive", docker_rc=0,
                 docker_err="", unit_present=True, docker_present=True):
        self.disable_rc = disable_rc
        self.stop_rc = stop_rc
        self.active = active
        self.docker_rc = docker_rc
        self.docker_err = docker_err
        self.unit_present = unit_present
        self.docker_present = docker_present
        self.calls = []

    def which(self, name):
        if name == "systemctl":
            return "/usr/bin/systemctl"
        if name == "docker" and self.docker_present:
            return "/usr/bin/docker"
        return None

    def run(self, args, timeout=10.0, input_text=None, env=None):
        args = list(args)
        self.calls.append(args)
        if args[0] == "systemctl":
            verb = args[1] if len(args) > 1 else ""
            unit = args[-1] if len(args) > 2 else ""
            if verb == "disable":
                if not self.unit_present:
                    return CmdResult(1, "", f"Failed to disable unit: Unit file {unit} does not exist.")
                return CmdResult(self.disable_rc, "", "" if self.disable_rc == 0 else "Failed to disable unit")
            if verb == "stop":
                if not self.unit_present:
                    return CmdResult(1, "", f"Unit {unit} not loaded.")
                return CmdResult(self.stop_rc, "", "" if self.stop_rc == 0 else "Failed to stop unit")
            if verb == "is-active":
                if not self.unit_present:
                    return CmdResult(3, "inactive\n", f"Unit {unit} could not be found.")
                out = f"{self.active}\n" if self.active else ""
                return CmdResult(0 if self.active == "active" else 3, out, "")
            if verb == "daemon-reload":
                return CmdResult(0, "", "")
        if args[:3] == ["docker", "rm", "-f"]:
            return CmdResult(self.docker_rc, "", self.docker_err)
        return CmdResult(1, "", "unexpected call: " + " ".join(args))


def setup_delete_node(a, tmp_path, name="pg-node", kind="pasarguard", mode="docker",
                      key=None, service=None, container=None, data_parent=None,
                      with_files=True):
    node = Node(key or f"{kind}:{name}", kind, name, mode)
    if service is not None:
        node.service_name = service
    elif mode == "docker":
        node.service_name = f"{name}-service.service"
    else:
        node.service_name = f"{name}.service"
    node.container_name = ("node" if mode == "docker" else "") if container is None else container
    app_dir = Path(a.opt_dir) / name
    node.app_dir = str(app_dir)
    if data_parent is None:
        data_parent = tmp_path / "data"
    node.data_dir = str(Path(data_parent) / name)
    node.state = "running"
    with a.nodes_lock:
        a.nodes[node.key] = node
    if with_files:
        app_dir.mkdir(parents=True, exist_ok=True)
        (app_dir / "config.yml").write_text("x=1", encoding="utf-8")
        Path(node.data_dir).mkdir(parents=True, exist_ok=True)
        (Path(node.data_dir) / "state.db").write_text("data", encoding="utf-8")
    return node


def delete_payload(node, **overrides):
    payload = {
        "key": node.key,
        "kind": node.kind,
        "name": node.name,
        "mode": node.mode,
        "service_name": node.service_name,
        "container_name": node.container_name,
        "app_dir": node.app_dir,
        "data_dir": node.data_dir,
    }
    payload.update(overrides)
    return payload


def test_node_delete_docker_end_to_end(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="pg-node")
    unit_file = systemd_dir / node.service_name
    unit_file.write_text("[Unit]\n", encoding="utf-8")
    a.policies[node.key] = {"limit_bytes": 123}
    a.saved_state[node.key] = {"auto_stopped": True, "traffic": {"total": 5}}
    a.state_dirty = True
    a.save_state()
    env = DeleteEnv(active="inactive", unit_present=True)
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)

    ok, out, err = a.handle_command("node.delete", delete_payload(node))
    assert (ok, err) == (True, "")
    assert "deleted node pasarguard:pg-node" in out
    assert "removed app dir" in out and "removed data dir" in out
    assert not unit_file.exists()
    assert not Path(node.app_dir).exists() and not Path(node.data_dir).exists()
    assert node.key not in a.nodes and node.key not in a.policies and node.key not in a.saved_state
    assert a._deleting_keys == set()
    saved = json.loads(Path(a.state_dir, "state.json").read_text(encoding="utf-8"))
    assert node.key not in saved["nodes"]
    assert a.build_heartbeat()["nodes"] == []

    # systemd teardown happens before the container is removed.
    assert ["systemctl", "disable", "--now", node.service_name] in env.calls
    assert ["systemctl", "daemon-reload"] in env.calls
    assert ["docker", "rm", "-f", "node"] in env.calls
    assert env.calls.index(["systemctl", "disable", "--now", node.service_name]) < env.calls.index(
        ["docker", "rm", "-f", "node"]
    )


def test_node_delete_binary_uses_systemd_only(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="rebec", kind="rebecca", mode="binary")
    unit_file = systemd_dir / "rebec.service"
    unit_file.write_text("[Unit]\n", encoding="utf-8")
    env = DeleteEnv(active="inactive", unit_present=True)
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)

    ok, out, err = a.handle_command("node.delete", delete_payload(node))
    assert (ok, err) == (True, "")
    assert ["systemctl", "disable", "--now", "rebec.service"] in env.calls
    assert ["systemctl", "daemon-reload"] in env.calls
    assert not [c for c in env.calls if c[0] == "docker"]
    assert not unit_file.exists()
    assert not Path(node.app_dir).exists() and not Path(node.data_dir).exists()
    assert node.key not in a.nodes


def test_node_delete_metadata_validation(make_agent, tmp_path):
    a = make_agent()
    base = {
        "key": "pasarguard:pg-node",
        "kind": "pasarguard",
        "name": "pg-node",
        "mode": "docker",
        "service_name": "pg-node-service.service",
        "container_name": "node",
        "app_dir": str(Path(a.opt_dir) / "pg-node"),
        "data_dir": str(tmp_path / "data" / "pg-node"),
    }
    meta, err = a._validate_delete_meta(base)
    assert err == "" and meta["name"] == "pg-node" and meta["app_dir"] == base["app_dir"]
    assert meta["data_dir"] == base["data_dir"] and meta["data_dir_skipped"] is False

    bad_cases = [
        {"key": ""},
        {"name": "../etc"},
        {"name": "pg node"},
        {"name": "."},
        {"name": "pg/node"},
        {"kind": "unknown"},
        {"mode": "weird"},
        {"service_name": "other.service"},
        {"service_name": "pg-node-other.service"},
        {"container_name": ""},
        {"container_name": "../node"},
        {"container_name": "bad container"},
        {"app_dir": str(tmp_path / "outside" / "pg-node")},
        {"app_dir": a.opt_dir},
        {"app_dir": str(Path(a.opt_dir) / "pg-node" / ".." / "other")},
        {"app_dir": "relative/path"},
        {"app_dir": "/opt/pg-node"},
    ]
    for case in bad_cases:
        payload = dict(base)
        payload.update(case)
        ok, out, err = a._handle_node_delete(payload)
        assert ok is False and err == "اطلاعات نود برای حذف معتبر نیست.", case
        assert out == ""

    # Service names allowed are only <name>.service / <name>-service.service.
    binary = dict(base, mode="binary", service_name="pg-node.service", container_name="")
    assert a._validate_delete_meta(binary)[1] == ""
    binary["service_name"] = "pg-node-service.service"
    assert a._validate_delete_meta(binary)[1] == ""

    # docker mode ignores an absent/raw container only when valid.
    ok, out, err = a._handle_node_delete({"key": "pasarguard:pg-node"})
    assert ok is False and err == "اطلاعات نود برای حذف معتبر نیست."


def test_node_delete_unsafe_data_dir_is_skipped_with_note(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="pg-node")
    # Data dir inside the managed opt dir is never deleted automatically.
    inside_opt = Path(a.opt_dir) / "data" / "pg-node"
    inside_opt.mkdir(parents=True, exist_ok=True)
    (inside_opt / "keep.txt").write_text("keep", encoding="utf-8")
    node.data_dir = str(inside_opt)
    payload = delete_payload(node)
    meta, err = a._validate_delete_meta(payload)
    assert err == "" and meta["data_dir"] == "" and meta["data_dir_skipped"] is True

    env = DeleteEnv(active="inactive", unit_present=False)
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)
    ok, out, err = a.handle_command("node.delete", payload)
    assert (ok, err) == (True, "")
    assert "data dir left in place" in out
    assert (inside_opt / "keep.txt").exists()
    assert not Path(node.app_dir).exists()
    assert node.key not in a.nodes


def test_node_delete_rejects_symlinked_paths(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    outside = tmp_path / "outside"
    (outside / "pg-node").mkdir(parents=True)
    (outside / "pg-node" / "keep.txt").write_text("keep", encoding="utf-8")
    opt = Path(a.opt_dir)
    opt.mkdir(parents=True, exist_ok=True)
    link = opt / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
        os.symlink(outside / "pg-node", opt / "pg-node2", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not permitted on this host")
    calls = []
    monkeypatch.setattr(agent, "run_cmd", lambda *args, **kwargs: calls.append(args) or CmdResult(0))
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl")

    # Symlink in an ancestor below opt escapes to outside.
    escape = {
        "key": "pasarguard:pg-node",
        "kind": "pasarguard",
        "name": "pg-node",
        "mode": "docker",
        "service_name": "pg-node-service.service",
        "container_name": "node",
        "app_dir": str(link / "pg-node"),
        "data_dir": str(tmp_path / "data" / "pg-node"),
    }
    ok, out, err = a._handle_node_delete(escape)
    assert ok is False and err == "اطلاعات نود برای حذف معتبر نیست."
    assert (outside / "pg-node" / "keep.txt").exists()

    # Final app_dir symlink is rejected too.
    direct = dict(escape, app_dir=str(opt / "pg-node2"))
    ok, out, err = a._handle_node_delete(direct)
    assert ok is False and err == "اطلاعات نود برای حذف معتبر نیست."
    assert (outside / "pg-node" / "keep.txt").exists() and calls == []

    # Symlinked data_dir is skipped instead of followed.
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    try:
        os.symlink(outside / "pg-node", data_dir / "pg-node", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not permitted on this host")
    safe_app = str(opt / "pg-node")
    meta, err = a._validate_delete_meta(dict(escape, app_dir=safe_app, data_dir=str(data_dir / "pg-node")))
    assert err == "" and meta["data_dir"] == "" and meta["data_dir_skipped"] is True


@pytest.mark.parametrize("shared", ["container_name", "service_name", "app_dir", "data_dir"])
def test_node_delete_rejects_shared_resources(make_agent, tmp_path, monkeypatch, shared):
    a = make_agent()
    node = setup_delete_node(a, tmp_path, name="pg-node", with_files=False)
    other = setup_delete_node(
        a, tmp_path, name="pg-other", key="pasarguard:pg-other",
        service="pg-other-service.service", container="other", with_files=False,
    )
    setattr(other, shared, getattr(node, shared))
    calls = []
    monkeypatch.setattr(agent, "run_cmd", lambda *args, **kwargs: calls.append(args) or CmdResult(0))
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl")
    a.policies[node.key] = {"limit_bytes": 1}

    ok, out, err = a.handle_command("node.delete", delete_payload(node))
    assert ok is False and err == "منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد."
    assert calls == []
    assert a.nodes[node.key] is node and a.nodes[other.key] is other
    assert a.policies[node.key] == {"limit_bytes": 1}


def test_node_delete_stop_failure_restores_node_policy_and_files(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="pg-node")
    unit_file = systemd_dir / node.service_name
    unit_file.write_text("[Unit]\n", encoding="utf-8")
    a.policies[node.key] = {"limit_bytes": 99}
    a.saved_state[node.key] = {"auto_stopped": False}
    env = DeleteEnv(disable_rc=1, stop_rc=1, active="active", unit_present=True)
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)

    ok, out, err = a.handle_command("node.delete", delete_payload(node))
    assert ok is False and err == "سرویس systemd این نود متوقف نشد؛ حذف انجام نشد."
    assert a.nodes[node.key] is node and a.policies[node.key] == {"limit_bytes": 99}
    assert unit_file.exists()
    assert Path(node.app_dir).exists() and Path(node.data_dir).exists()
    assert node.key in a.saved_state and a._deleting_keys == set()
    assert ["docker", "rm", "-f", "node"] not in env.calls


def test_node_delete_partial_failure_then_idempotent_retry(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="pg-node")
    unit_file = systemd_dir / node.service_name
    unit_file.write_text("[Unit]\n", encoding="utf-8")
    a.policies[node.key] = {"limit_bytes": 5}
    a.saved_state[node.key] = {"auto_stopped": True}
    env = DeleteEnv(docker_rc=1, docker_err="permission denied", unit_present=True)
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)

    payload = delete_payload(node)
    ok, out, err = a.handle_command("node.delete", payload)
    assert ok is False and "could not remove container node" in err
    assert not unit_file.exists()
    assert Path(node.app_dir).exists() and Path(node.data_dir).exists()
    assert a.nodes[node.key] is node and a.policies[node.key] == {"limit_bytes": 5}

    # Retry after partial cleanup: the unit file is gone and docker now succeeds.
    env.unit_present = False
    env.docker_rc = 0
    env.docker_err = ""
    ok, out, err = a.handle_command("node.delete", payload)
    assert (ok, err) == (True, "")
    assert not Path(node.app_dir).exists() and not Path(node.data_dir).exists()
    assert node.key not in a.nodes and node.key not in a.policies and node.key not in a.saved_state
    assert a._deleting_keys == set()


def test_node_delete_missing_live_node_is_idempotent(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    systemd_dir = tmp_path / "systemd"
    systemd_dir.mkdir()
    a.systemd_dir = str(systemd_dir)
    node = setup_delete_node(a, tmp_path, name="pg-node")
    payload = delete_payload(node)
    with a.nodes_lock:
        a.nodes.pop(node.key, None)
    a.policies[node.key] = {"limit_bytes": 1}
    a.saved_state[node.key] = {"auto_stopped": True}
    env = DeleteEnv(
        disable_rc=1, stop_rc=1, unit_present=False,
        docker_rc=1, docker_err="Error response from daemon: No such container: node",
    )
    monkeypatch.setattr(agent.shutil, "which", env.which)
    monkeypatch.setattr(agent, "run_cmd", env.run)

    ok, out, err = a.handle_command("node.delete", payload)
    assert (ok, err) == (True, "")
    assert "No such container" in out
    assert not Path(node.app_dir).exists() and not Path(node.data_dir).exists()
    assert node.key not in a.saved_state and node.key not in a.policies
    assert a._deleting_keys == set()

    # Running the same request again is a harmless successful no-op.
    ok2, out2, err2 = a.handle_command("node.delete", payload)
    assert (ok2, err2) == (True, "")
    assert "already absent" in out2
    assert a.nodes == {} and a._deleting_keys == set()

    # Docker failures other than "not found" still fail the command.
    a2 = make_agent()
    a2.systemd_dir = str(systemd_dir)
    env2 = DeleteEnv(disable_rc=1, stop_rc=1, unit_present=False, docker_rc=1, docker_err="daemon is down")
    monkeypatch.setattr(agent.shutil, "which", env2.which)
    monkeypatch.setattr(agent, "run_cmd", env2.run)
    ok3, out3, err3 = a2.handle_command("node.delete", payload)
    assert ok3 is False and "could not remove container node" in err3 and "daemon is down" in out3


def test_node_delete_rejects_duplicate_and_skips_discovery(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    node = setup_delete_node(a, tmp_path, name="pg-node", with_files=False)
    a._deleting_keys.add(node.key)
    calls = []
    monkeypatch.setattr(agent, "run_cmd", lambda *args, **kwargs: calls.append(args) or CmdResult(0))
    monkeypatch.setattr(agent.shutil, "which", lambda name: "/usr/bin/systemctl")

    ok, out, err = a._handle_node_delete(delete_payload(node))
    assert ok is False and err == "حذف این نود در حال انجام است."
    assert calls == [] and a.nodes[node.key] is node

    descs = {
        "pasarguard:pg-node": {
            "kind": "pasarguard", "name": "pg-node", "mode": "docker",
            "service_name": "pg-node-service.service", "container_name": "node",
            "app_dir": node.app_dir, "data_dir": node.data_dir,
        }
    }
    assert a._apply_discovery(descs) == []
    assert a.nodes[node.key] is node


def test_node_delete_detaches_node_during_cleanup(make_agent, tmp_path, monkeypatch):
    a = make_agent()
    node = setup_delete_node(a, tmp_path, name="pg-node", with_files=False)
    a.policies[node.key] = {"limit_bytes": 1}
    started = threading.Event()
    release = threading.Event()

    def fake_remove(meta):
        started.set()
        assert release.wait(5)
        return True, "removed", ""

    monkeypatch.setattr(a, "_remove_node_deployment", fake_remove)
    result = {}
    worker = threading.Thread(
        target=lambda: result.update(zip(("ok", "out", "err"), a._handle_node_delete(delete_payload(node)))),
        daemon=True,
    )
    worker.start()
    assert started.wait(5)
    assert node.key not in a.nodes and node.key not in a.policies
    assert node.key in a._deleting_keys

    # Discovery while deletion is running must not resurrect the node.
    descs = {
        "pasarguard:pg-node": {
            "kind": "pasarguard", "name": "pg-node", "mode": "docker",
            "service_name": "pg-node-service.service", "container_name": "node",
            "app_dir": node.app_dir, "data_dir": node.data_dir,
        }
    }
    assert a._apply_discovery(descs) == []
    assert node.key not in a.nodes

    # A second delete request while the first is running is rejected.
    dup_ok, dup_out, dup_err = a._handle_node_delete(delete_payload(node))
    assert dup_ok is False and dup_err == "حذف این نود در حال انجام است."

    # Policy evaluation does nothing for a node detached for deletion.
    fake_svc = FakeService()
    monkeypatch.setattr(a, "_service_action", fake_svc)
    a.evaluate_policies()
    assert fake_svc.calls == []

    release.set()
    worker.join(5)
    assert not worker.is_alive()
    assert result["ok"] is True and result["err"] == ""
    assert node.key not in a.nodes and node.key not in a.policies and node.key not in a.saved_state
    assert a._deleting_keys == set()
