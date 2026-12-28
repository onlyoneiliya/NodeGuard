"""API and storage tests for the NodeGuard panel."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PANEL_DIR = Path(__file__).resolve().parents[1]
if str(PANEL_DIR) not in sys.path:
    sys.path.insert(0, str(PANEL_DIR))

from app import admin_api, db, store  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security import (  # noqa: E402
    LoginThrottle,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from app.version import PANEL_VERSION  # noqa: E402

PASSWORD = "TestPass12345!"
CSRF = {"X-Requested-With": "nodeguard"}


# --------------------------------------------------------------------------- #
# Fixtures and helpers
# --------------------------------------------------------------------------- #


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    db.set_data_dir(str(data_dir))
    db.init_db()
    admin_api.throttle.reset()
    store.create_user("admin", hash_password(PASSWORD))
    app = create_app()
    with TestClient(app) as client:
        yield client
    admin_api.throttle.reset()


@pytest.fixture
def fresh_env(tmp_path):
    """A panel with an empty database (no admin user yet)."""
    data_dir = tmp_path / "fresh-data"
    db.set_data_dir(str(data_dir))
    db.init_db()
    admin_api.throttle.reset()
    app = create_app()
    with TestClient(app) as client:
        yield client
    admin_api.throttle.reset()


def login(client, username=None, password=PASSWORD):
    if username is None:
        return client.post("/api/auth/login", json={"password": password})
    return client.post("/api/auth/login", json={"username": username, "password": password})


def login_ok(client):
    res = login(client)
    assert res.status_code == 200, res.text
    return res


def create_server(client, name="srv", **extra):
    res = client.post("/api/servers", json={"name": name, **extra}, headers=CSRF)
    assert res.status_code == 200, res.text
    return res.json()


def register_agent(client, name="srv", hostname="host1"):
    payload = create_server(client, name)
    res = client.post(
        "/api/agent/register",
        json={"token": payload["enroll_token"], "hostname": hostname, "agent_version": "1.0.0"},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    return payload, int(data["server_id"]), data["agent_token"]


def make_node(key="pasarguard:pg-node", kind="pasarguard", name="pg-node", **extra):
    item = {
        "key": key,
        "kind": kind,
        "name": name,
        "mode": "docker",
        "service_name": "pg-node-service.service",
        "container_name": "node",
        "app_dir": "/opt/pg-node",
        "data_dir": "/var/lib/pg-node",
        "service_port": 1011,
        "api_port": 1012,
        "version": "1.2.3",
        "xray_version": "25.1.1",
        "state": "running",
        "auto_stopped": False,
        "stop_reason": "",
        "traffic_total": 1000,
        "traffic_rate": 0.0,
        "traffic_ok": True,
        "traffic_source": "xray",
        "cpu_pct": 5.5,
        "mem_bytes": 1000,
        "mem_limit_bytes": 4000,
        "pids": 3,
        "disk_bytes": 5000,
    }
    item.update(extra)
    return item


def server_metrics(**extra):
    metrics = {
        "cpu_pct": 12.5,
        "mem_used": 500,
        "mem_total": 1000,
        "swap_used": 100,
        "swap_total": 1000,
        "disk_used": 5000,
        "disk_total": 20000,
        "data_disk_used": 100,
        "data_disk_total": 20000,
        "load1": 0.5,
        "load5": 0.4,
        "load15": 0.3,
        "cores": 2,
        "uptime": 3600,
        "net_rx_rate": 100.0,
        "net_tx_rate": 200.0,
        "net_rx_total": 10000,
        "net_tx_total": 20000,
    }
    metrics.update(extra)
    return metrics


def heartbeat(client, token, nodes=None, **overrides):
    body = {
        "agent_version": "1.0.0",
        "hostname": "host1",
        "os": "Ubuntu 22.04",
        "kernel": "6.8.0-test",
        "arch": "x86_64",
        "local_ip": "10.0.0.5",
        "discovery_ok": True,
        "server": server_metrics(),
        "nodes": [make_node()] if nodes is None else nodes,
    }
    body.update(overrides)
    res = client.post(
        "/api/agent/heartbeat",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200, res.text
    return res.json()


def get_node(client, server_id, key="pasarguard:pg-node"):
    detail = client.get(f"/api/servers/{server_id}")
    assert detail.status_code == 200
    for node in detail.json()["nodes"]:
        if node["node_key"] == key:
            return node
    raise AssertionError(f"node {key} not found")


# --------------------------------------------------------------------------- #
# Static UI, headers, docs disabled
# --------------------------------------------------------------------------- #


def test_index_page_assets_and_security_headers(env):
    res = env.get("/")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/html")
    assert res.headers["cache-control"] == "no-cache"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    csp = res.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    html = res.text
    assert 'lang="fa"' in html and 'dir="rtl"' in html
    assert "/assets/app.js" in html and "/assets/styles.css" in html
    # No external CDN dependencies in the shell.
    assert "http://" not in html and "https://" not in html

    css = env.get("/assets/styles.css")
    assert css.status_code == 200
    assert "default-src 'self'" in css.headers["content-security-policy"]
    assert "@font-face" in css.text and "Vazirmatn" in css.text

    js = env.get("/assets/app.js")
    assert js.status_code == 200
    assert "use strict" in js.text
    # No external CDN scripts / stylesheets: everything is served locally.
    assert "cdn." not in js.text.lower() and "cdn." not in css.text.lower()
    assert 'src="http' not in js.text and "@import" not in css.text
    # CSS lives at <base>/assets/styles.css and refers to its fonts relatively,
    # so the same stylesheet works behind the secret panel path.
    assert 'url("fonts/Vazirmatn-Regular.woff2")' in css.text
    assert 'url("/assets/' not in css.text
    # The page exposes the base path via a data attribute (CSP-safe, no inline JS)
    # and the client prefixes every API call with it.
    assert 'data-base=""' in html
    assert "getAttribute('data-base')" in js.text
    assert "fetch(`${BASE}/api${path}`, init)" in js.text
    assert 'src="/favicon.svg"' not in js.text

    font = env.get("/assets/fonts/Vazirmatn-Regular.woff2")
    assert font.status_code == 200
    assert font.content[:4] == b"wOF2" and len(font.content) > 10000

    fav = env.get("/favicon.svg")
    assert fav.status_code == 200
    assert fav.headers["content-type"].startswith("image/svg+xml")

    assert env.get("/assets/nope.js").status_code == 404
    # FastAPI docs are intentionally disabled.
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert env.get(path).status_code == 404


# --------------------------------------------------------------------------- #
# Secret panel path (NODEGUARD_BASE_PATH)
# --------------------------------------------------------------------------- #


def test_normalize_base_path():
    from app.basepath import normalize_base_path

    assert normalize_base_path("") == ""
    assert normalize_base_path(None) == ""
    assert normalize_base_path("/") == ""
    assert normalize_base_path("secret/panel/") == "/secret/panel"
    assert normalize_base_path("/a//b") == "/a/b"
    assert normalize_base_path("  /My-Panel_1.2~x  ") == "/My-Panel_1.2~x"
    for bad in ("/../etc", "/a/./b", "/bad path", "/a?b", "/a#b", "/a/%2e%2e", "/" + "x" * 65):
        with pytest.raises(ValueError):
            normalize_base_path(bad)


def test_invalid_base_path_env_is_rejected(monkeypatch):
    monkeypatch.setenv("NODEGUARD_BASE_PATH", "/bad path")
    with pytest.raises(RuntimeError, match="invalid NODEGUARD_BASE_PATH"):
        create_app()


def test_base_path_hides_panel_and_serves_everything_under_prefix(tmp_path, monkeypatch):
    data_dir = tmp_path / "bp-data"
    db.set_data_dir(str(data_dir))
    db.init_db()
    admin_api.throttle.reset()
    monkeypatch.setenv("NODEGUARD_BASE_PATH", "/secret-panel/")
    app = create_app()
    try:
        with TestClient(app) as client:
            # Outside the secret prefix: plain 404 for UI, assets and every API.
            for method, path in (
                ("GET", "/"),
                ("GET", "/api/setup/status"),
                ("GET", "/api/me"),
                ("GET", "/assets/app.js"),
                ("GET", "/assets/styles.css"),
                ("GET", "/favicon.svg"),
                ("GET", "/secret-panel-x"),
                ("GET", "/secret-panel2/"),
                ("POST", "/api/setup"),
                ("POST", "/api/agent/register"),
                ("GET", "/install.sh"),
                ("GET", "/agent.py"),
            ):
                res = client.request(method, path)
                assert res.status_code == 404, (method, path, res.text)
                assert res.text == "Not Found"
                assert res.headers["cache-control"] == "no-store"
                assert res.headers["x-content-type-options"] == "nosniff"

            # Exact prefix redirects to the slash form and keeps the query string.
            redirect = client.get("/secret-panel?x=1", follow_redirects=False)
            assert redirect.status_code == 307
            assert redirect.headers["location"] == "/secret-panel/?x=1"
            assert client.get("/secret-panel", follow_redirects=True).status_code == 200

            # UI + assets are served under the prefix with prefixed links.
            idx = client.get("/secret-panel/")
            assert idx.status_code == 200
            assert 'data-base="/secret-panel"' in idx.text
            assert 'href="/secret-panel/assets/styles.css"' in idx.text
            assert 'src="/secret-panel/assets/app.js"' in idx.text
            assert 'href="/secret-panel/favicon.svg"' in idx.text
            assert "__BASE_PATH__" not in idx.text
            assert 'src="http' not in idx.text and "https://" not in idx.text
            assert idx.headers["cache-control"] == "no-cache"
            assert "default-src 'self'" in idx.headers["content-security-policy"]

            js = client.get("/secret-panel/assets/app.js")
            assert js.status_code == 200
            assert "getAttribute('data-base')" in js.text
            assert "fetch(`${BASE}/api${path}`, init)" in js.text
            assert 'src="/favicon.svg"' not in js.text
            css = client.get("/secret-panel/assets/styles.css")
            assert css.status_code == 200 and 'url("fonts/Vazirmatn-Regular.woff2")' in css.text
            assert client.get("/secret-panel/assets/fonts/Vazirmatn-Regular.woff2").status_code == 200
            assert client.get("/secret-panel/favicon.svg").status_code == 200
            # Agent install files are also only available below the prefix.
            assert client.get("/secret-panel/install.sh").status_code == 200
            assert client.get("/secret-panel/agent.py").status_code == 200
            # Unknown paths inside the prefix reach the app (JSON 404 for APIs).
            assert client.get("/secret-panel/api/nope").json() == {"detail": "Not Found"}

            # First-run setup + session work entirely under the prefix.
            token, _ = store.issue_setup_token(900)
            status = client.get("/secret-panel/api/setup/status")
            assert status.status_code == 200 and status.json()["needs_setup"] is True
            assert status.json()["token_active"] is True
            payload = {"token": token, "username": "boss", "password": "StrongPass123!"}
            assert client.post("/secret-panel/api/setup", json=payload, headers=CSRF).status_code == 200
            me = client.get("/secret-panel/api/me")
            assert me.status_code == 200 and me.json()["username"] == "boss"
            assert client.get("/secret-panel/api/overview").status_code == 200

            # Generated agent install commands always point at the secret path,
            # whether public_url already includes it, lacks it, or is unset.
            assert client.put(
                "/secret-panel/api/settings", json={"public_url": "https://panel.example.com/secret-panel"}, headers=CSRF
            ).status_code == 200
            s1 = client.post("/secret-panel/api/servers", json={"name": "s1"}, headers=CSRF).json()
            assert s1["install_command"].startswith(
                "curl -fsSL https://panel.example.com/secret-panel/install.sh | bash -s -- "
                "--panel https://panel.example.com/secret-panel --token "
            )
            assert client.put(
                "/secret-panel/api/settings", json={"public_url": "https://panel.example.com/"}, headers=CSRF
            ).status_code == 200
            s2 = client.post("/secret-panel/api/servers", json={"name": "s2"}, headers=CSRF).json()
            assert s2["install_command"].startswith(
                "curl -fsSL https://panel.example.com/secret-panel/install.sh | bash -s -- "
                "--panel https://panel.example.com/secret-panel --token "
            )
            assert client.put("/secret-panel/api/settings", json={"public_url": ""}, headers=CSRF).status_code == 200
            s3 = client.post("/secret-panel/api/servers", json={"name": "s3"}, headers=CSRF).json()
            assert s3["install_command"].startswith(
                "curl -fsSL http://testserver/secret-panel/install.sh | bash -s -- "
                "--panel http://testserver/secret-panel --token "
            )

            # An agent enrolled via the prefixed URL registers and heartbeats under it.
            reg = client.post(
                "/secret-panel/api/agent/register",
                json={"token": s3["enroll_token"], "hostname": "node-host", "agent_version": "1.0.1"},
            )
            assert reg.status_code == 200, reg.text
            agent_token = reg.json()["agent_token"]
            hb = client.post(
                "/secret-panel/api/agent/heartbeat",
                json={
                    "agent_version": "1.0.1",
                    "hostname": "node-host",
                    "discovery_ok": True,
                    "server": server_metrics(),
                    "nodes": [make_node()],
                },
                headers={"Authorization": f"Bearer {agent_token}"},
            )
            assert hb.status_code == 200, hb.text
            assert "policies" in hb.json()

            client.post("/secret-panel/api/auth/logout", headers=CSRF)
            assert client.get("/secret-panel/api/me").status_code == 401
            relogin = client.post(
                "/secret-panel/api/auth/login", json={"username": "boss", "password": "StrongPass123!"}
            )
            assert relogin.status_code == 200
    finally:
        admin_api.throttle.reset()


def test_api_requires_auth_and_sets_no_store(env):
    res = env.get("/api/me")
    assert res.status_code == 401
    assert res.json() == {"detail": "ابتدا وارد شوید."}
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert env.get("/api/overview").status_code == 401
    assert env.get("/api/servers").status_code == 401
    assert env.get("/api/nodes").status_code == 401
    assert env.get("/api/settings").status_code == 401
    assert env.get("/api/audit").status_code == 401
    assert env.post("/api/servers", json={"name": "x"}).status_code == 401


# --------------------------------------------------------------------------- #
# Security helpers
# --------------------------------------------------------------------------- #


def test_password_hashing_and_tokens():
    h1 = hash_password("secret-password")
    h2 = hash_password("secret-password")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert verify_password("secret-password", h1) is True
    assert verify_password("secret-password", h2) is True
    assert verify_password("wrong-password", h1) is False
    assert verify_password("", h1) is False
    assert verify_password("x", "") is False
    assert verify_password("x", "not-a-hash") is False
    assert verify_password("x", "scrypt$16384$8$1$!!!$!!!") is False

    with pytest.raises(ValueError):
        hash_password("")

    t1, t2 = new_token(), new_token()
    assert t1 != t2 and len(t1) >= 40
    assert token_hash(t1) == token_hash(t1) and len(token_hash(t1)) == 64
    assert token_hash(t1) != token_hash(t2)


def test_login_throttle_unit():
    throttle = LoginThrottle(max_attempts=3, window_seconds=60)
    key = "1.2.3.4|admin"
    assert throttle.blocked(key) is False
    throttle.failure(key)
    throttle.failure(key)
    assert throttle.blocked(key) is False
    throttle.failure(key)
    assert throttle.blocked(key) is True
    assert throttle.blocked("other|admin") is False
    throttle.success(key)
    assert throttle.blocked(key) is False
    for _ in range(3):
        throttle.failure(key)
    assert throttle.blocked(key) is True
    throttle.reset()
    assert throttle.blocked(key) is False


# --------------------------------------------------------------------------- #
# Auth API
# --------------------------------------------------------------------------- #


def test_login_me_logout_and_password_change(env):
    res = login(env, password="wrong-password")
    assert res.status_code == 401
    assert res.json()["detail"] == "رمز عبور اشتباه است."
    assert "ng_session" not in env.cookies

    res = login(env)
    assert res.status_code == 200
    assert res.json() == {"ok": True, "user": {"username": "admin"}}
    set_cookie = res.headers["set-cookie"].lower()
    assert "ng_session=" in set_cookie and "httponly" in set_cookie and "samesite=lax" in set_cookie
    assert "ng_session" in env.cookies

    me = env.get("/api/me").json()
    assert me == {
        "username": "admin",
        "panel_version": PANEL_VERSION,
        "session_hours": 24 * 7,
        "retention_days": 7,
        "push_interval": 10,
        "sample_interval": 3.0,
        "public_url": "",
    }

    # Password change requires the CSRF header for mutating cookie-authenticated calls.
    no_csrf = env.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "NewPass12345!"})
    assert no_csrf.status_code == 403 and no_csrf.json()["detail"] == "درخواست نامعتبر است."

    short = env.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "short"},
        headers=CSRF,
    )
    assert short.status_code == 422 and "حداقل ۸ کاراکتر" in short.json()["detail"]

    wrong_current = env.post(
        "/api/auth/password",
        json={"current_password": "nope-nope", "new_password": "NewPass12345!"},
        headers=CSRF,
    )
    assert wrong_current.status_code == 400 and wrong_current.json()["detail"] == "رمز عبور فعلی اشتباه است."

    changed = env.post(
        "/api/auth/password",
        json={"current_password": PASSWORD, "new_password": "NewPass12345!"},
        headers=CSRF,
    )
    assert changed.status_code == 200 and changed.json() == {"ok": True}

    assert env.post("/api/auth/logout").status_code == 403
    out = env.post("/api/auth/logout", headers=CSRF)
    assert out.status_code == 200 and out.json() == {"ok": True}
    assert env.get("/api/me").status_code == 401

    assert login(env, password=PASSWORD).status_code == 401
    assert login(env, password="NewPass12345!").status_code == 200
    assert env.get("/api/me").json()["username"] == "admin"


def test_login_password_only_without_username(env):
    # Password-only login is the primary flow: no username field is required.
    res = env.post("/api/auth/login", json={"password": PASSWORD})
    assert res.status_code == 200, res.text
    assert res.json() == {"ok": True, "user": {"username": "admin"}}
    assert "ng_session" in env.cookies
    assert env.get("/api/me").json()["username"] == "admin"
    env.post("/api/auth/logout", headers=CSRF)

    assert env.post("/api/auth/login", json={"password": "wrong-password"}).status_code == 401
    # Empty password never matches, even when invalid usernames are supplied.
    assert env.post("/api/auth/login", json={"password": ""}).status_code == 401
    assert env.post("/api/auth/login", json={"username": "admin", "password": ""}).status_code == 401
    # Legacy clients may still send a username; the wrong one is rejected.
    assert env.post("/api/auth/login", json={"username": "nobody", "password": PASSWORD}).status_code == 401
    assert env.post("/api/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 200


def test_login_password_only_matches_correct_user_among_many(env):
    store.create_user("second", hash_password("SecondPass123!"))
    res = env.post("/api/auth/login", json={"password": "SecondPass123!"})
    assert res.status_code == 200
    assert res.json() == {"ok": True, "user": {"username": "second"}}
    assert env.get("/api/me").json()["username"] == "second"


def test_login_form_has_no_username_field(env):
    page = env.get("/")
    assert page.status_code == 200
    js = env.get("/assets/app.js")
    assert js.status_code == 200
    body = js.text
    # Login/setup forms post only a password (username is optional in the API).
    assert "body: { password }" in body
    assert "login-user" not in body and "setup-username" not in body


def _en_catalog(js_text):
    """Parse the inline English catalog object from app.js as JSON."""
    marker = "const EN = {"
    start = js_text.index(marker) + len(marker) - 1
    # The object literal is followed by a semicolon; keep only through "}".
    end = js_text.index("\n  };", start) + len("\n  }")
    return json.loads(js_text[start:end])


def test_login_page_has_no_footer_and_uses_node_management_subtitle(env):
    js = env.get("/assets/app.js").text
    catalog = _en_catalog(js)
    login_keys = [k for k in catalog if 'data-form="login"' in k]
    assert len(login_keys) == 1
    fa, en = login_keys[0], catalog[login_keys[0]]
    # The descriptive paragraph at the bottom of the login card is removed.
    assert "login-foot" not in fa and "login-foot" not in en
    # Subtitle under the NodeGuard brand mentions node management only.
    assert "<small>پنل مدیریت نودها</small>" in fa
    assert "<small>Node management panel</small>" in en
    assert "PasarGuard" not in fa and "Rebecca" not in fa
    assert "PasarGuard" not in en and "Rebecca" not in en
    # Language switch sits at the top of the login card.
    assert '<div class="auth-lang">{0}</div>' in fa
    assert "data-form=\"setup\"" not in fa
    # The login renderer still passes the language switch and base path.
    assert 'app.innerHTML = t("<div class=\\"login-page\\">' in js


def test_bilingual_ui_catalog_and_language_switch(env):
    js = env.get("/assets/app.js").text
    catalog = _en_catalog(js)
    assert len(catalog) >= 470
    placeholder = re.compile(r"\{\d+\}")
    for fa, en in catalog.items():
        assert isinstance(en, str) and en.strip(), fa
        assert sorted(placeholder.findall(fa)) == sorted(placeholder.findall(en)), (fa, en)
    # Language state persists in localStorage; fa is the default, en switches to LTR.
    assert "nodeguard.lang" in js
    assert "function setLang(next)" in js and "function toggleLang()" in js
    assert '"toggle-lang"' in js
    assert "html.setAttribute('dir', LANG === 'fa' ? 'rtl' : 'ltr')" in js
    assert "LANG === 'en' ? 'en-US' : 'fa-IR'" in js
    # Fixed agent/backend messages are localized on display in English.
    assert "function localizeOutput(value)" in js
    assert "const OUTPUT_RULES_EN = [" in js
    assert "localizeOutput(cmd.output)" in js
    assert "localizeOutput(cmd.error)" in js


def test_english_pluralization_and_node_action_wording(env):
    js = env.get("/assets/app.js").text
    catalog = _en_catalog(js)
    # tn() picks the "<key> #one" catalog variant when an English count is exactly 1.
    assert "function fillTemplate(str, args)" in js
    assert "function tn(count, key, ...args)" in js
    singular = {
        "{0} نود": "{0} node",
        "{0} نود محدودشده": "{0} limited node",
        "{0} نود پیدا نشد": "{0} node not found",
        "{0} سرور آفلاین": "{0} server offline",
        "{0} سرور در انتظار اتصال": "{0} server awaiting connection",
        " <small>· {0} هسته</small>": " <small>· {0} core</small>",
        "{0} سرور · {1} آنلاین": "{0} server · {1} online",
        "<span>{0} هسته سرور</span>{1}": "<span>{0} server core</span>{1}",
        "{0} <small>پروسه</small>": "{0} <small>process</small>",
        "{0} رویداد</span>": "{0} event</span>",
        '{0} <span class="muted mono">({1} بایت)</span>': '{0} <span class="muted mono">({1} byte)</span>',
    }
    for key, expected in singular.items():
        assert key in catalog
        assert catalog[f"{key} #one"] == expected
    more_nodes_key = '<div class="muted text-sm mt-1">و {0} نود دیگر — <a href="#/nodes" style="color:var(--blue)">مشاهده همه نودها</a></div>'
    assert catalog[f"{more_nodes_key} #one"].startswith('<div class="muted text-sm mt-1">and {0} more node — ')
    for snippet in [
        'tn(limited, "{0} نود محدودشده"',
        'tn(missing, "{0} نود پیدا نشد"',
        'tn(offline, "{0} سرور آفلاین"',
        'tn(pendingSrv, "{0} سرور در انتظار اتصال"',
        'tn(servers.length, "{0} سرور · {1} آنلاین"',
        'tn(nodes.length, "{0} نود"',
        'tn(total, "{0} نود"',
        'tn(moreNodes, "<div class=\\"muted text-sm mt-1\\">و {0} نود دیگر',
        'tn(s.cores, " <small>· {0} هسته</small>"',
        'tn(cores, "<span>{0} هسته سرور</span>{1}"',
        'tn(n.pids, "{0} <small>پروسه</small>"',
        'tn(entries.length, "{0} رویداد</span>"',
        'tn(limit, "{0} <span class=\\"muted mono\\">({1} بایت)</span>"',
        'tn(n.traffic_total, "{0} <span class=\\"muted mono\\">({1} بایت)</span>"',
        'tn(n.traffic_base, "{0} <span class=\\"muted mono\\">({1} بایت)</span>"',
    ]:
        assert snippet in js, snippet
    # Single-node confirm dialogs use explicit Stop node / Restart node titles.
    assert 'title: kind === \'stop\' ? t("توقف این نود") : t("ری‌استارت این نود"),' in js
    assert catalog["توقف این نود"] == "Stop node"
    assert catalog["ری‌استارت این نود"] == "Restart node"
    assert 'title: t("{0} نود", label)' not in js
    assert "Stop nodes" not in catalog.values()
    # Re-enroll confirmation title is an action, not a completed-event label.
    assert 'title: t("توکن نصب جدید"),' in js
    assert catalog["توکن نصب جدید"] == "New install token"
    assert catalog["ساخت توکن نصب جدید"] == "New install token created"
    # Command timeout output is singularized for a 1-second timeout.
    assert "Command timed out (${sec} ${sec === '1' ? 'second' : 'seconds'})." in js
    assert "Command timed out ($1 seconds)." not in js


def test_index_boot_text_is_bilingual_without_inline_script(env):
    html = env.get("/").text
    assert "در حال بارگذاری پنل…" in html and "Loading panel…" in html
    assert "boot-fa" in html and "boot-en" in html
    assert "JavaScript must be enabled" in html
    # CSP forbids inline scripts; the page must not contain any.
    assert "<script>" not in html
    assert '<script src="/assets/app.js" defer></script>' in html
    css = env.get("/assets/styles.css").text
    assert 'html[lang="en"] .boot .boot-fa { display: none; }' in css
    assert 'html[dir="ltr"]' in css and "-apple-system" in css
    # Still no extra webfont for English (only Vazirmatn faces are bundled).
    assert css.count("@font-face") == 4


def test_mobile_layout_uses_responsive_viewport_and_stacked_tables(env):
    html = env.get("/").text
    assert (
        'name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"'
        in html
    )
    css = env.get("/assets/styles.css").text
    # Desktop keeps the regular table inside its horizontal scroll wrapper.
    assert "min-width: 640px" in css
    assert "overflow-x: auto" in css
    # The page never scrolls sideways; tables become stacked cards on phones.
    assert "overflow-x: clip" in css
    assert "@media (max-width: 900px)" in css
    assert "table.tbl td::before" in css
    assert "content: attr(data-label)" in css
    assert "table.tbl thead { display: none; }" in css
    # Notch/home-indicator safe areas and touch-friendly form controls.
    assert "env(safe-area-inset-bottom, 0px)" in css
    assert "font-size: 16px" in css and "min-height: 44px" in css

    js = env.get("/assets/app.js").text
    catalog = _en_catalog(js)
    assert catalog["ترافیک مصرفی"] == "Traffic used"
    assert catalog["انقضا"] == "Expiry"
    # Each stacked row cell carries the localized label rendered by CSS.
    for label in ('esc(t("سرور"))', 'esc(t("وضعیت"))', 'esc(t("نرخ لحظه‌ای"))', 'esc(t("منابع"))', 'esc(t("انقضا"))'):
        assert f'data-label="${{{label}}}"' in js
    # The traffic and expiry cells are localized templates with the label baked in.
    traffic_pairs = [
        (fa, en) for fa, en in catalog.items()
        if 'data-label="ترافیک مصرفی"' in fa and 'data-label="Traffic used"' in en
    ]
    assert traffic_pairs, "traffic cells need a localized data-label"
    expiry_pairs = [
        (fa, en) for fa, en in catalog.items()
        if 'data-label="انقضا"' in fa and 'data-label="Expiry"' in en
    ]
    assert expiry_pairs, "expiry cell needs a localized data-label"


def test_version_1_1_allows_agent_update(env):
    from app.version import AGENT_VERSION

    assert PANEL_VERSION == "1.1"
    assert AGENT_VERSION == "1.1"
    agent_src = (PANEL_DIR.parent / "agent" / "agent.py").read_text(encoding="utf-8")
    assert 'AGENT_VERSION = "1.1"' in agent_src
    # The panel serves the 1.1 agent source so existing 1.x agents update.
    served = env.get("/agent.py")
    assert served.status_code == 200
    assert 'AGENT_VERSION = "1.1"' in served.text
    assert "class Agent" in served.text
    # The UI exposes the "Update agent" action for online servers.
    js = env.get("/assets/app.js").text
    assert any(
        'data-action="agent-update"' in en for en in _en_catalog(js).values()
    )
    assert "'agent-update': actAgentUpdate" in js


def test_login_throttle_via_api(env):
    for _ in range(10):
        res = login(env, password="wrong-password")
        assert res.status_code == 401
    blocked = login(env)  # even with the correct password
    assert blocked.status_code == 429
    assert "تلاش‌های ناموفق زیاد" in blocked.json()["detail"]
    # The optional username cannot bypass the per-IP throttle either.
    assert login(env, username="ghost", password="x").status_code == 429
    assert env.post(
        "/api/auth/login", json={"username": "  admin  ", "password": PASSWORD}
    ).status_code == 429


def test_csrf_guard_on_admin_mutations(env):
    login_ok(env)
    body = {"name": "srv-csrf"}
    assert env.post("/api/servers", json=body).status_code == 403
    wrong = env.post("/api/servers", json=body, headers={"X-Requested-With": "nodeguard2"})
    assert wrong.status_code == 403 and wrong.json()["detail"] == "درخواست نامعتبر است."
    created = env.post("/api/servers", json=body, headers=CSRF)
    assert created.status_code == 200
    server_id = created.json()["server"]["id"]
    assert env.patch(f"/api/servers/{server_id}", json={"notes": "x"}).status_code == 403
    assert env.delete(f"/api/servers/{server_id}").status_code == 403
    assert env.put("/api/settings", json={"retention_days": 8}).status_code == 403
    # Safe methods do not need the custom header.
    assert env.get(f"/api/servers/{server_id}").status_code == 200


# --------------------------------------------------------------------------- #
# Servers + install commands
# --------------------------------------------------------------------------- #


def test_server_crud_and_install_command(env):
    login_ok(env)

    empty = env.post("/api/servers", json={"name": "   "}, headers=CSRF)
    assert empty.status_code == 422 and empty.json()["detail"] == "نام سرور را وارد کنید."
    long_name = env.post("/api/servers", json={"name": "x" * 81}, headers=CSRF)
    assert long_name.status_code == 422 and "حداکثر ۸۰ کاراکتر" in long_name.json()["detail"]

    created = create_server(env, "Germany", notes="main node")
    server = created["server"]
    assert server["name"] == "Germany" and server["notes"] == "main node"
    assert server["status"] == "pending"
    assert server["nodes"] == {"total": 0, "running": 0, "stopped": 0, "limited": 0, "missing": 0}
    assert server["traffic_used"] == 0 and server["traffic_rate"] == 0.0
    assert "agent_token_hash" not in server and "enroll_token_hash" not in server
    assert server["install_command"] is None
    token = created["enroll_token"]
    assert isinstance(token, str) and len(token) >= 32
    assert created["enroll_expires_at"] > int(time.time())
    assert created["install_command"] == (
        f"curl -fsSL http://testserver/install.sh | bash -s -- "
        f"--panel http://testserver --token {token}"
    )
    server_id = server["id"]

    listing = env.get("/api/servers").json()
    assert len(listing["servers"]) == 1 and listing["servers"][0]["id"] == server_id
    assert isinstance(listing["server_time"], int)

    detail = env.get(f"/api/servers/{server_id}").json()
    assert detail["server"]["id"] == server_id and detail["nodes"] == [] and detail["policies"] == {}

    empty_patch = env.patch(f"/api/servers/{server_id}", json={"name": "  "}, headers=CSRF)
    assert empty_patch.status_code == 422 and empty_patch.json()["detail"] == "نام سرور را وارد کنید."
    bad_long = env.patch(f"/api/servers/{server_id}", json={"name": "y" * 81}, headers=CSRF)
    assert bad_long.status_code == 422 and bad_long.json()["detail"] == "نام سرور حداکثر ۸۰ کاراکتر باشد."

    updated = env.patch(
        f"/api/servers/{server_id}", json={"name": "Germany-2", "notes": "updated"}, headers=CSRF
    )
    assert updated.status_code == 200
    assert updated.json()["server"]["name"] == "Germany-2"
    assert updated.json()["server"]["notes"] == "updated"

    assert env.patch("/api/servers/9999", json={"notes": "x"}, headers=CSRF).status_code == 404
    assert env.delete("/api/servers/9999", headers=CSRF).status_code == 404
    assert env.get("/api/servers/9999").status_code == 404

    # public_url from settings is preferred over the request host.
    assert env.put("/api/settings", json={"public_url": "https://panel.example.com/"}, headers=CSRF).status_code == 200
    another = create_server(env, "Behind proxy")
    assert another["install_command"].startswith(
        "curl -fsSL https://panel.example.com/install.sh | bash -s -- --panel https://panel.example.com --token "
    )
    assert "--insecure" not in another["install_command"]

    # Regenerating a token revokes the previous one; insecure adds -k and --insecure.
    old_token = another["enroll_token"]
    regen = env.post(f"/api/servers/{another['server']['id']}/enroll_token", headers=CSRF)
    assert regen.status_code == 200
    assert regen.json()["enroll_token"] != old_token
    assert env.post("/api/agent/register", json={"token": old_token}).status_code == 403
    regen_insecure = env.post(
        f"/api/servers/{another['server']['id']}/enroll_token", json={"insecure": True}, headers=CSRF
    )
    assert regen_insecure.status_code == 200
    cmd = regen_insecure.json()["install_command"]
    assert cmd.startswith("curl -kfsSL https://panel.example.com/install.sh | bash -s -- ")
    assert cmd.endswith(" --insecure")
    # The token from the previous regenerate call was revoked as well.
    assert env.post("/api/agent/register", json={"token": regen.json()["enroll_token"]}).status_code == 403

    # Expired enrollment tokens are rejected.
    exp = env.post(f"/api/servers/{another['server']['id']}/enroll_token", headers=CSRF).json()["enroll_token"]
    with db.transaction() as conn:
        conn.execute(
            "UPDATE servers SET enroll_expires_at = ? WHERE id = ?",
            (int(time.time()) - 5, another["server"]["id"]),
        )
    assert env.post("/api/agent/register", json={"token": exp}).status_code == 403

    deleted = env.delete(f"/api/servers/{server_id}", headers=CSRF)
    assert deleted.status_code == 200 and deleted.json() == {"ok": True}
    assert env.get(f"/api/servers/{server_id}").status_code == 404
    assert len(env.get("/api/servers").json()["servers"]) == 1


# --------------------------------------------------------------------------- #
# Agent enrollment + heartbeat lifecycle
# --------------------------------------------------------------------------- #


def test_agent_register_heartbeat_and_status(env):
    login_ok(env)
    created = create_server(env, "de-fra-1", notes="n")
    server_id = created["server"]["id"]
    token = created["enroll_token"]

    bad = env.post("/api/agent/register", json={"token": "not-a-real-token"})
    assert bad.status_code == 403
    assert "توکن نصب نامعتبر یا منقضی شده است" in bad.json()["detail"]

    reg = env.post(
        "/api/agent/register",
        json={
            "token": token,
            "agent_version": "1.0.0",
            "hostname": "node-host",
            "os": "Ubuntu 22.04",
            "kernel": "6.8.0-test",
            "arch": "x86_64",
            "local_ip": "10.0.0.5",
        },
    )
    assert reg.status_code == 200
    body = reg.json()
    assert body["ok"] is True and body["server_id"] == server_id and body["name"] == "de-fra-1"
    assert len(body["agent_token"]) >= 40
    assert body["push_interval"] == 10 and body["sample_interval"] == 3.0
    assert isinstance(body["server_time"], int)
    agent_token = body["agent_token"]

    replay = env.post("/api/agent/register", json={"token": token})
    assert replay.status_code == 403

    # Heartbeat auth failures
    payload = {"nodes": [make_node()], "server": server_metrics()}
    assert env.post("/api/agent/heartbeat", json=payload).status_code == 401
    wrong = env.post("/api/agent/heartbeat", json=payload, headers={"Authorization": "Bearer nope"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "توکن ایجنت نامعتبر است."

    hb = heartbeat(env, agent_token, hostname="node-host")
    assert hb["ok"] is True and hb["push_interval"] == 10 and hb["sample_interval"] == 3.0
    assert hb["commands"] == []
    assert hb["policies"] == {"pasarguard:pg-node": {"limit_at_total": None, "expires_at": None, "enabled": True}}

    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["status"] == "online"
    assert srv["hostname"] == "node-host" and srv["agent_version"] == "1.0.0"
    assert srv["os_name"] == "Ubuntu 22.04" and srv["kernel"] == "6.8.0-test"
    assert srv["arch"] == "x86_64" and srv["local_ip"] == "10.0.0.5"
    assert srv["ip"] == "10.0.0.5"
    assert srv["cpu_pct"] == 12.5
    assert srv["mem_pct"] == 50.0 and srv["disk_pct"] == 25.0 and srv["swap_pct"] == 10.0
    assert srv["data_disk_pct"] == 0.5
    assert srv["nodes"] == {"total": 1, "running": 1, "stopped": 0, "limited": 0, "missing": 0}
    assert srv["traffic_used"] == 0  # first sample: counter becomes the baseline
    assert srv["traffic_rate"] == 0.0
    assert "agent_token_hash" not in srv and "enroll_token_hash" not in srv

    node = get_node(env, server_id)
    assert node["node_key"] == "pasarguard:pg-node" and node["kind"] == "pasarguard"
    assert node["name"] == "pg-node" and node["display_name"] == "pg-node"
    assert node["mode"] == "docker" and node["container_name"] == "node"
    assert node["service_name"] == "pg-node-service.service"
    assert node["app_dir"] == "/opt/pg-node" and node["data_dir"] == "/var/lib/pg-node"
    assert node["version"] == "1.2.3" and node["xray_version"] == "25.1.1"
    assert node["state"] == "running" and node["present"] is True
    assert node["traffic_ok"] is True and node["traffic_source"] == "xray"
    assert node["traffic_total"] == 1000 and node["traffic_base"] == 1000 and node["traffic_used"] == 0
    assert node["traffic_rate"] == 0.0
    assert node["limit_state"] == "ok" and node["remaining_bytes"] is None
    assert node["expires_in"] is None and node["limit_at_total"] is None
    assert node["cpu_pct"] == 5.5 and node["mem_bytes"] == 1000 and node["pids"] == 3
    assert node["server_name"] == "de-fra-1" and node["server_status"] == "online"
    node_id = node["id"]

    overview = env.get("/api/overview").json()
    assert overview["panel_version"] == PANEL_VERSION
    stats = overview["stats"]
    assert stats["servers_total"] == 1 and stats["servers_online"] == 1
    assert stats["servers_offline"] == 0 and stats["servers_pending"] == 0
    assert stats["nodes_total"] == 1 and stats["nodes_running"] == 1
    assert stats["nodes_stopped"] == 0 and stats["nodes_limited"] == 0 and stats["nodes_missing"] == 0
    assert stats["nodes_with_limit"] == 0 and stats["traffic_used"] == 0
    assert len(overview["nodes"]) == 1 and overview["nodes"][0]["id"] == node_id
    assert env.get("/api/nodes").json()["nodes"][0]["id"] == node_id
    node_detail = env.get(f"/api/nodes/{node_id}").json()
    assert node_detail["node"]["id"] == node_id and node_detail["server"]["id"] == server_id

    # Second heartbeat updates traffic (used = total - baseline) and metrics.
    heartbeat(env, agent_token, nodes=[make_node(traffic_total=1500, traffic_rate=120.5)], server=server_metrics(cpu_pct=20.0))
    node = get_node(env, server_id)
    assert node["traffic_total"] == 1500 and node["traffic_used"] == 500
    assert node["traffic_rate"] == 120.5
    overview = env.get("/api/overview").json()
    assert overview["stats"]["traffic_used"] == 500 and overview["stats"]["traffic_rate"] == 120.5
    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["traffic_used"] == 500 and srv["traffic_rate"] == 120.5 and srv["cpu_pct"] == 20.0

    # Old heartbeat data makes the server go offline.
    with db.transaction() as conn:
        conn.execute("UPDATE servers SET last_seen = last_seen - 1000 WHERE id = ?", (server_id,))
    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["status"] == "offline"
    node = get_node(env, server_id)
    assert node["server_status"] == "offline"
    overview = env.get("/api/overview").json()
    assert overview["stats"]["servers_offline"] == 1 and overview["stats"]["servers_online"] == 0
    # Next heartbeat brings it back online.
    heartbeat(env, agent_token)
    assert env.get(f"/api/servers/{server_id}").json()["server"]["status"] == "online"


def test_heartbeat_missing_nodes_discovery_flag_and_invalid_items(env):
    login_ok(env)
    _, server_id, token = register_agent(env)

    rebecca = make_node(key="rebecca:rb", kind="rebecca", name="rb", mode="binary", container_name="", service_name="rb.service")
    hb = heartbeat(
        env,
        token,
        nodes=[
            make_node(),
            rebecca,
            {"key": "other:x", "kind": "unknown", "name": "x"},
            {"key": "   ", "kind": "pasarguard"},
            make_node(key="pasarguard:bad", name="bad", traffic_total="oops", traffic_rate=50),
        ],
    )
    assert set(hb["policies"]) == {"pasarguard:pg-node", "rebecca:rb", "pasarguard:bad"}
    nodes = {n["node_key"]: n for n in env.get("/api/servers/{0}".format(server_id)).json()["nodes"]}
    assert set(nodes) == {"pasarguard:pg-node", "rebecca:rb", "pasarguard:bad"}
    bad = nodes["pasarguard:bad"]
    assert bad["traffic_ok"] is False and bad["traffic_total"] == 0 and bad["traffic_base"] == 0
    assert bad["traffic_rate"] == 0.0 and bad["traffic_last_at"] == 0
    assert nodes["rebecca:rb"]["mode"] == "binary"

    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["nodes"] == {"total": 3, "running": 3, "stopped": 0, "limited": 0, "missing": 0}

    # discovery_ok=True and a node disappears -> marked missing, not counted as running/stopped.
    heartbeat(env, token, nodes=[make_node()])
    nodes = {n["node_key"]: n for n in env.get(f"/api/servers/{server_id}").json()["nodes"]}
    assert nodes["pasarguard:pg-node"]["present"] is True
    assert nodes["rebecca:rb"]["present"] is False and nodes["rebecca:rb"]["state"] == "missing"
    assert nodes["rebecca:rb"]["traffic_rate"] == 0.0
    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["nodes"] == {"total": 3, "running": 1, "stopped": 0, "limited": 0, "missing": 2}
    stats = env.get("/api/overview").json()["stats"]
    assert stats["nodes_missing"] == 2 and stats["nodes_running"] == 1

    # discovery_ok=False and an empty node list must not mark existing nodes missing.
    heartbeat(env, token, nodes=[], discovery_ok=False)
    nodes = {n["node_key"]: n for n in env.get(f"/api/servers/{server_id}").json()["nodes"]}
    assert nodes["pasarguard:pg-node"]["present"] is True and nodes["pasarguard:pg-node"]["state"] == "running"
    # The missing node comes back with the same id and keeps traffic history.
    missing_id = nodes["rebecca:rb"]["id"]
    old_base = nodes["rebecca:rb"]["traffic_base"]
    heartbeat(env, token, nodes=[make_node(), rebecca])
    nodes = {n["node_key"]: n for n in env.get(f"/api/servers/{server_id}").json()["nodes"]}
    assert nodes["rebecca:rb"]["present"] is True and nodes["rebecca:rb"]["id"] == missing_id
    assert nodes["rebecca:rb"]["traffic_base"] == old_base

    # Missing node cannot be controlled or have logs fetched.
    act = env.post(f"/api/nodes/{missing_id}/action", json={"action": "stop"}, headers=CSRF)
    # It is present again now; first make it missing once more.
    heartbeat(env, token, nodes=[make_node()])
    act = env.post(f"/api/nodes/{missing_id}/action", json={"action": "stop"}, headers=CSRF)
    assert act.status_code == 409 and act.json()["detail"] == "این نود روی سرور پیدا نشد."
    logs = env.post(f"/api/nodes/{missing_id}/logs", json={"lines": 50}, headers=CSRF)
    assert logs.status_code == 409 and logs.json()["detail"] == "این نود روی سرور پیدا نشد."


def test_heartbeat_traffic_ok_false_keeps_state(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token, nodes=[make_node(traffic_total=1000)])
    heartbeat(env, token, nodes=[make_node(traffic_total=1400)])
    node = get_node(env, server_id)
    assert node["traffic_used"] == 400 and node["traffic_ok"] is True
    last_at_before = node["traffic_last_at"]

    # Sampling failed on the agent: panel keeps counters and marks traffic as unavailable.
    heartbeat(env, token, nodes=[make_node(traffic_total=9999, traffic_ok=False, traffic_rate=777)])
    node = get_node(env, server_id)
    assert node["traffic_ok"] is False and node["traffic_rate"] == 0.0
    assert node["traffic_total"] == 1400 and node["traffic_used"] == 400
    assert node["traffic_last_at"] == last_at_before
    stats = env.get("/api/overview").json()["stats"]
    assert stats["traffic_used"] == 0 and stats["traffic_rate"] == 0.0

    heartbeat(env, token, nodes=[make_node(traffic_total=1500, traffic_ok=True, traffic_rate=10)])
    node = get_node(env, server_id)
    assert node["traffic_ok"] is True and node["traffic_total"] == 1500 and node["traffic_used"] == 500


# --------------------------------------------------------------------------- #
# Limits, reset, enforcement policies
# --------------------------------------------------------------------------- #


def test_limits_policy_reset_and_counter_regression(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token, nodes=[make_node(traffic_total=1000)])
    node = get_node(env, server_id)
    node_id = node["id"]

    updated = env.patch(
        f"/api/nodes/{node_id}",
        json={"alias": "نود تست", "limit_bytes": 1000},
        headers=CSRF,
    )
    assert updated.status_code == 200
    n = updated.json()["node"]
    assert n["alias"] == "نود تست" and n["display_name"] == "نود تست"
    assert n["limit_bytes"] == 1000 and n["enforce"] is True
    assert n["limit_state"] == "ok" and n["remaining_bytes"] == 1000
    assert n["limit_at_total"] == 2000 and n["expires_in"] is None

    hb = heartbeat(env, token, nodes=[make_node(traffic_total=1300)])
    assert hb["policies"]["pasarguard:pg-node"] == {
        "limit_at_total": 2000,
        "expires_at": None,
        "enabled": True,
    }
    n = get_node(env, server_id)
    assert n["traffic_used"] == 300 and n["remaining_bytes"] == 700 and n["limit_state"] == "ok"

    # Reaching the limit flags the node as exceeded and the policy stays enforced.
    hb = heartbeat(env, token, nodes=[make_node(traffic_total=2000)])
    assert hb["policies"]["pasarguard:pg-node"]["limit_at_total"] == 2000
    n = get_node(env, server_id)
    assert n["traffic_used"] == 1000 and n["remaining_bytes"] == 0 and n["limit_state"] == "exceeded"
    stats = env.get("/api/overview").json()["stats"]
    assert stats["traffic_used"] == 1000 and stats["nodes_with_limit"] == 1
    assert stats["nodes_limited"] == 0 and stats["nodes_running"] == 1

    # Agent auto-stopped the node: panel shows it as limited, not stopped.
    heartbeat(
        env,
        token,
        nodes=[make_node(traffic_total=2000, state="stopped", auto_stopped=True, stop_reason="traffic")],
    )
    n = get_node(env, server_id)
    assert n["auto_stopped"] is True and n["stop_reason"] == "traffic" and n["state"] == "stopped"
    stats = env.get("/api/overview").json()["stats"]
    assert stats["nodes_limited"] == 1 and stats["nodes_running"] == 0 and stats["nodes_stopped"] == 0
    srv = env.get(f"/api/servers/{server_id}").json()["server"]
    assert srv["nodes"] == {"total": 1, "running": 0, "stopped": 0, "limited": 1, "missing": 0}

    # Reset moves the baseline; the limit applies to traffic after the reset.
    reset = env.post(f"/api/nodes/{node_id}/reset_traffic", headers=CSRF)
    assert reset.status_code == 200
    n = reset.json()["node"]
    assert n["traffic_base"] == 2000 and n["traffic_total"] == 2000 and n["traffic_used"] == 0
    assert n["traffic_rate"] == 0.0 and n["limit_state"] == "ok" and n["remaining_bytes"] == 1000
    assert n["limit_at_total"] == 3000
    hb = heartbeat(env, token, nodes=[make_node(traffic_total=2200, state="running")])
    assert hb["policies"]["pasarguard:pg-node"]["limit_at_total"] == 3000
    assert get_node(env, server_id)["traffic_used"] == 200

    # Agent counter restarted (reinstall / state loss): panel keeps used traffic.
    hb = heartbeat(env, token, nodes=[make_node(traffic_total=100)])
    assert hb["policies"]["pasarguard:pg-node"]["limit_at_total"] == 900
    n = get_node(env, server_id)
    assert n["traffic_total"] == 100 and n["traffic_base"] == -100
    assert n["traffic_used"] == 200 and n["remaining_bytes"] == 800 and n["limit_state"] == "ok"
    assert n["limit_at_total"] == 900

    # Counter catches up with the old value: used grows from the preserved baseline.
    heartbeat(env, token, nodes=[make_node(traffic_total=450)])
    n = get_node(env, server_id)
    assert n["traffic_total"] == 450 and n["traffic_base"] == -100 and n["traffic_used"] == 550
    assert n["remaining_bytes"] == 450

    # Removing the limit disables limit_at_total in policies but keeps expiry settings.
    cleared = env.patch(f"/api/nodes/{node_id}", json={"limit_bytes": 0}, headers=CSRF)
    assert cleared.status_code == 200
    n = cleared.json()["node"]
    assert n["limit_bytes"] == 0 and n["limit_state"] == "ok"
    assert n["remaining_bytes"] is None and n["limit_at_total"] is None
    hb = heartbeat(env, token)
    assert hb["policies"]["pasarguard:pg-node"] == {"limit_at_total": None, "expires_at": None, "enabled": True}


def test_time_limit_enforce_toggle_and_compute_limit_state(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token)
    node_id = get_node(env, server_id)["id"]
    future = int(time.time()) + 3600

    r = env.patch(f"/api/nodes/{node_id}", json={"expires_at": future}, headers=CSRF)
    assert r.status_code == 200
    n = r.json()["node"]
    assert n["expires_at"] == future and n["limit_state"] == "ok"
    assert 3500 < n["expires_in"] <= 3600
    hb = heartbeat(env, token)
    assert hb["policies"]["pasarguard:pg-node"] == {"limit_at_total": None, "expires_at": future, "enabled": True}

    past = int(time.time()) - 10
    r = env.patch(f"/api/nodes/{node_id}", json={"expires_at": past}, headers=CSRF)
    n = r.json()["node"]
    assert n["limit_state"] == "expired" and n["expires_in"] < 0
    hb = heartbeat(env, token)
    assert hb["policies"]["pasarguard:pg-node"]["expires_at"] == past
    assert hb["policies"]["pasarguard:pg-node"]["enabled"] is True

    # enforce=False turns the whole policy off, including expiry.
    r = env.patch(f"/api/nodes/{node_id}", json={"enforce": False}, headers=CSRF)
    n = r.json()["node"]
    assert n["enforce"] is False and n["limit_state"] == "off"
    hb = heartbeat(env, token)
    assert hb["policies"]["pasarguard:pg-node"] == {"limit_at_total": None, "expires_at": None, "enabled": False}

    # Re-enable with a fresh limit; expiry still in the past keeps it expired until cleared.
    r = env.patch(f"/api/nodes/{node_id}", json={"enforce": True, "limit_bytes": 5000}, headers=CSRF)
    n = r.json()["node"]
    assert n["enforce"] is True and n["limit_state"] == "expired"
    r = env.patch(f"/api/nodes/{node_id}", json={"expires_at": 0}, headers=CSRF)
    n = r.json()["node"]
    assert n["expires_at"] == 0 and n["limit_state"] == "ok"
    assert n["limit_at_total"] == 6000 and n["remaining_bytes"] == 5000
    hb = heartbeat(env, token)
    assert hb["policies"]["pasarguard:pg-node"] == {
        "limit_at_total": 6000,
        "expires_at": None,
        "enabled": True,
    }

    assert store.compute_limit_state(0, 0, 0, False, 100) == "off"
    assert store.compute_limit_state(100, 100, 0, True, 100) == "exceeded"
    assert store.compute_limit_state(99, 100, 0, True, 100) == "ok"
    assert store.compute_limit_state(0, 0, 100, True, 100) == "expired"
    assert store.compute_limit_state(0, 0, 101, True, 100) == "ok"
    assert store.compute_limit_state(0, 0, 0, True, 100) == "ok"
    assert store.compute_limit_state(100, 100, 50, True, 100) == "exceeded"
    assert store.compute_limit_state(50, 100, 50, True, 100) == "expired"


def test_node_update_validation_and_defaults(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token)
    node_id = get_node(env, server_id)["id"]

    def patch(body):
        return env.patch(f"/api/nodes/{node_id}", json=body, headers=CSRF)

    r = patch({"limit_bytes": -1})
    assert r.status_code == 422 and "نمی‌تواند منفی باشد" in r.json()["detail"]
    r = patch({"limit_bytes": 10 ** 15 + 1})
    assert r.status_code == 422 and "بیش از حد بزرگ" in r.json()["detail"]
    r = patch({"expires_at": -5})
    assert r.status_code == 422 and r.json()["detail"] == "زمان انقضا نامعتبر است."
    r = patch({"alias": "a" * 81})
    assert r.status_code == 422 and "حداکثر ۸۰ کاراکتر" in r.json()["detail"]
    r = patch({})
    assert r.status_code == 422 and r.json()["detail"] == "هیچ تغییری ارسال نشد."
    r = patch({"alias": None})
    assert r.status_code == 422 and r.json()["detail"] == "هیچ تغییری ارسال نشد."

    r = patch({"alias": "  نود اصلی  "})
    assert r.status_code == 200
    n = r.json()["node"]
    assert n["alias"] == "نود اصلی" and n["display_name"] == "نود اصلی"
    r = patch({"alias": ""})
    n = r.json()["node"]
    assert n["alias"] == "" and n["display_name"] == "pg-node"
    r = patch({"limit_bytes": 10 ** 15})
    assert r.status_code == 200 and r.json()["node"]["limit_bytes"] == 10 ** 15
    r = patch({"limit_bytes": 0})
    assert r.status_code == 200 and r.json()["node"]["remaining_bytes"] is None

    for method, path, body in [
        ("get", "/api/nodes/9999", None),
        ("patch", "/api/nodes/9999", {"alias": "x"}),
        ("post", "/api/nodes/9999/reset_traffic", None),
        ("post", "/api/nodes/9999/action", {"action": "stop"}),
        ("post", "/api/nodes/9999/logs", {"lines": 10}),
        ("get", "/api/nodes/9999/history", None),
    ]:
        kwargs = {"headers": CSRF} if method != "get" else {}
        if body is not None:
            kwargs["json"] = body
        res = getattr(env, method)(path, **kwargs)
        assert res.status_code == 404, (method, path, res.status_code)
        assert res.json()["detail"] == "نود پیدا نشد."

    # Node settings changes are audited; reset without CSRF is blocked.
    assert env.post(f"/api/nodes/{node_id}/reset_traffic").status_code == 403
    actions = [e["action"] for e in env.get("/api/audit").json()["entries"]]
    assert "node.settings" in actions


# --------------------------------------------------------------------------- #
# Commands queue
# --------------------------------------------------------------------------- #


def test_commands_queue_and_results(env):
    login_ok(env)
    pending_payload = create_server(env, "srv-pending")
    pending_id = pending_payload["server"]["id"]
    _, server_id, token = register_agent(env, "srv-online")
    heartbeat(env, token)

    # Server without an enrolled/online agent cannot receive commands.
    blocked = env.post(
        f"/api/servers/{pending_id}/commands",
        json={"kind": "cmd.exec", "payload": {"command": "echo hi"}},
        headers=CSRF,
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "سرور آفلاین است یا هنوز ایجنت آن متصل نشده است."

    def send(kind, payload=None):
        return env.post(
            f"/api/servers/{server_id}/commands",
            json={"kind": kind, "payload": payload or {}},
            headers=CSRF,
        )

    assert env.post(f"/api/servers/{server_id}/commands", json={"kind": "discover"}).status_code == 403

    r = send("cmd.exec", {"command": "   "})
    assert r.status_code == 422 and r.json()["detail"] == "دستور خالی است."
    r = send("cmd.exec", {"command": "x" * 4001})
    assert r.status_code == 422 and "دستور طولانی است" in r.json()["detail"]
    r = send("node.stop", {})
    assert r.status_code == 400 and "این نوع دستور از این مسیر پشتیبانی نمی‌شود" in r.json()["detail"]
    r = send("weird", {})
    assert r.status_code == 400

    r = send("cmd.exec", {"command": "  uname -a  ", "timeout": 999})
    assert r.status_code == 200
    cmd = r.json()["command"]
    assert cmd["kind"] == "cmd.exec" and cmd["status"] == "pending"
    assert cmd["payload"] == {"command": "uname -a", "timeout": 60}
    assert cmd["output"] == "" and cmd["error"] == "" and cmd["server_name"] == "srv-online"
    cmd_id = cmd["id"]

    r = send("cmd.exec", {"command": "x", "timeout": -5})
    assert r.json()["command"]["payload"]["timeout"] == 1
    neg_id = r.json()["command"]["id"]
    r = send("cmd.exec", {"command": "x", "timeout": "bad"})
    assert r.json()["command"]["payload"]["timeout"] == 30
    bad_timeout_id = r.json()["command"]["id"]

    r = send("discover", {"ignored": True})
    assert r.status_code == 200 and r.json()["command"]["payload"] == {}
    discover_id = r.json()["command"]["id"]

    got = env.get(f"/api/commands/{cmd_id}").json()["command"]
    assert got["id"] == cmd_id and got["status"] == "pending" and got["sent_at"] == 0
    assert env.get("/api/commands/99999").status_code == 404

    hb = heartbeat(env, token)
    delivered = hb["commands"]
    assert [c["id"] for c in delivered] == [cmd_id, neg_id, bad_timeout_id, discover_id]
    first = {c["id"]: c for c in delivered}
    assert first[cmd_id]["kind"] == "cmd.exec" and first[cmd_id]["payload"] == {"command": "uname -a", "timeout": 60}
    assert first[discover_id]["kind"] == "discover" and first[discover_id]["payload"] == {}
    assert env.get(f"/api/commands/{cmd_id}").json()["command"]["status"] == "sent"
    assert env.get(f"/api/commands/{cmd_id}").json()["command"]["sent_at"] > 0
    # Commands are delivered only once.
    assert heartbeat(env, token)["commands"] == []

    # Command results require a valid agent token.
    res_body = {"id": cmd_id, "ok": True, "output": "Linux node-host 6.8.0", "error": ""}
    assert env.post("/api/agent/command_result", json=res_body).status_code == 401
    assert env.post(
        "/api/agent/command_result", json=res_body, headers={"Authorization": "Bearer nope"}
    ).status_code == 401
    res = env.post(
        "/api/agent/command_result", json=res_body, headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200 and res.json() == {"ok": True}
    done = env.get(f"/api/commands/{cmd_id}").json()["command"]
    assert done["status"] == "done" and done["output"] == "Linux node-host 6.8.0"
    assert done["error"] == "" and done["done_at"] > 0

    res = env.post(
        "/api/agent/command_result",
        json={"id": discover_id, "ok": False, "output": "partial", "error": "boom"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    failed = env.get(f"/api/commands/{discover_id}").json()["command"]
    assert failed["status"] == "failed" and failed["error"] == "boom" and failed["output"] == "partial"

    # Commands of another server cannot be completed with this agent's token.
    other_cmd_id = store.create_command(pending_id, "cmd.exec", {"command": "x", "timeout": 5})
    res = env.post(
        "/api/agent/command_result",
        json={"id": other_cmd_id, "ok": True, "output": "x", "error": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 404 and res.json()["detail"] == "دستور پیدا نشد."

    # Node actions and logs go through the same queue.
    node = get_node(env, server_id)
    node_id = node["id"]
    bad_action = env.post(f"/api/nodes/{node_id}/action", json={"action": "explode"}, headers=CSRF)
    assert bad_action.status_code == 422 and bad_action.json()["detail"] == "عملیات نامعتبر است."

    action = env.post(f"/api/nodes/{node_id}/action", json={"action": "stop"}, headers=CSRF)
    assert action.status_code == 200
    acmd = action.json()["command"]
    assert acmd["kind"] == "node.stop" and acmd["payload"] == {"key": "pasarguard:pg-node"}

    short_logs = env.post(f"/api/nodes/{node_id}/logs", json={"lines": 5}, headers=CSRF)
    assert short_logs.status_code == 200
    assert short_logs.json()["command"]["kind"] == "node.logs"
    assert short_logs.json()["command"]["payload"] == {"key": "pasarguard:pg-node", "lines": 20}
    big_logs = env.post(f"/api/nodes/{node_id}/logs", json={"lines": 5000}, headers=CSRF)
    assert big_logs.json()["command"]["payload"]["lines"] == 1000
    default_logs = env.post(f"/api/nodes/{node_id}/logs", json={}, headers=CSRF)
    assert default_logs.json()["command"]["payload"]["lines"] == 120

    for action_name in ("start", "restart"):
        res = env.post(f"/api/nodes/{node_id}/action", json={"action": action_name}, headers=CSRF)
        assert res.status_code == 200 and res.json()["command"]["kind"] == f"node.{action_name}"

    delivered = heartbeat(env, token)["commands"]
    assert [c["kind"] for c in delivered] == ["node.stop", "node.logs", "node.logs", "node.logs", "node.start", "node.restart"]

    # Offline server cannot receive node commands either.
    with db.transaction() as conn:
        conn.execute("UPDATE servers SET last_seen = last_seen - 1000 WHERE id = ?", (server_id,))
    offline = env.post(f"/api/nodes/{node_id}/action", json={"action": "stop"}, headers=CSRF)
    assert offline.status_code == 409
    offline_logs = env.post(f"/api/nodes/{node_id}/logs", json={"lines": 50}, headers=CSRF)
    assert offline_logs.status_code == 409


# --------------------------------------------------------------------------- #
# Settings and audit
# --------------------------------------------------------------------------- #


def test_settings_validation_and_effects(env):
    login_ok(env)
    initial = env.get("/api/settings").json()
    assert initial == {
        "public_url": "",
        "retention_days": 7,
        "push_interval": 10,
        "sample_interval": 3.0,
        "panel_version": PANEL_VERSION,
    }

    def put(body):
        return env.put("/api/settings", json=body, headers=CSRF)

    for bad_url in ("ftp://panel.example.com", "panel.example.com", "http://", "http://exa mple.com", "javascript:alert(1)"):
        r = put({"public_url": bad_url})
        assert r.status_code == 422, bad_url
        assert "آدرس عمومی پنل" in r.json()["detail"]
    r = put({"retention_days": 0})
    assert r.status_code == 422 and "بین ۱ تا ۹۰ روز" in r.json()["detail"]
    assert put({"retention_days": 91}).status_code == 422
    assert put({"push_interval": 1}).status_code == 422
    assert put({"push_interval": 61}).status_code == 422
    assert put({"sample_interval": 0.5}).status_code == 422
    assert put({"sample_interval": 11}).status_code == 422

    r = put({"public_url": " https://panel.example.com/sub/ ", "retention_days": 14, "push_interval": 10, "sample_interval": 5})
    assert r.status_code == 200
    saved = r.json()
    assert saved["public_url"] == "https://panel.example.com/sub"
    assert saved["retention_days"] == 14 and saved["push_interval"] == 10 and saved["sample_interval"] == 5.0
    assert env.get("/api/me").json()["public_url"] == "https://panel.example.com/sub"
    assert env.get("/api/me").json()["sample_interval"] == 5.0

    assert put({"retention_days": 1}).json()["retention_days"] == 1
    assert put({"retention_days": 90}).json()["retention_days"] == 90
    assert put({"push_interval": 2}).json()["push_interval"] == 2
    assert put({"push_interval": 60}).json()["push_interval"] == 60
    assert put({"push_interval": 10}).json()["push_interval"] == 10
    assert put({"sample_interval": 1}).json()["sample_interval"] == 1.0
    assert put({"sample_interval": 10}).json()["sample_interval"] == 10.0
    assert put({"sample_interval": 4}).json()["sample_interval"] == 4.0

    # New agents receive the configured push interval in register + heartbeat responses.
    reg_payload = create_server(env, "srv-push")
    reg = env.post("/api/agent/register", json={"token": reg_payload["enroll_token"]}).json()
    assert reg["push_interval"] == 10 and reg["sample_interval"] == 4.0
    hb = heartbeat(env, reg["agent_token"])
    assert hb["push_interval"] == 10 and hb["sample_interval"] == 4.0
    srv = env.get(f"/api/servers/{reg_payload['server']['id']}").json()["server"]
    assert srv["push_interval"] == 10
    # Server stays online within max(30, 10*4+10)=50 seconds of last_seen.
    with db.transaction() as conn:
        conn.execute(
            "UPDATE servers SET last_seen = ? WHERE id = ?",
            (int(time.time()) - 40, reg_payload["server"]["id"]),
        )
    assert env.get(f"/api/servers/{reg_payload['server']['id']}").json()["server"]["status"] == "online"
    with db.transaction() as conn:
        conn.execute(
            "UPDATE servers SET last_seen = ? WHERE id = ?",
            (int(time.time()) - 60, reg_payload["server"]["id"]),
        )
    assert env.get(f"/api/servers/{reg_payload['server']['id']}").json()["server"]["status"] == "offline"


def test_audit_log_contains_actions_without_secrets(env):
    login_ok(env)
    created = create_server(env, "audited")
    server_id = created["server"]["id"]
    env.post(
        f"/api/servers/{server_id}/enroll_token",
        json={"insecure": True},
        headers=CSRF,
    )
    env.put("/api/settings", json={"retention_days": 9}, headers=CSRF)
    env.delete(f"/api/servers/{server_id}", headers=CSRF)

    res = env.get("/api/audit?limit=50")
    assert res.status_code == 200
    entries = res.json()["entries"]
    actions = [e["action"] for e in entries]
    for expected in ("login", "server.created", "server.enroll_token", "settings.updated", "server.deleted"):
        assert expected in actions
    # Newest first.
    assert actions.index("server.deleted") < actions.index("server.created")
    assert entries[0]["username"] == "admin"
    assert all(isinstance(e["ts"], int) and isinstance(e["detail"], str) for e in entries)
    raw = json.dumps(entries, ensure_ascii=False)
    assert created["enroll_token"] not in raw
    assert "PASSWORD" not in raw and PASSWORD not in raw

    assert len(env.get("/api/audit?limit=0").json()["entries"]) == 1
    assert len(env.get("/api/audit?limit=9999").json()["entries"]) == len(entries)


# --------------------------------------------------------------------------- #
# History and maintenance
# --------------------------------------------------------------------------- #


def test_history_endpoints(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token)
    heartbeat(env, token, nodes=[make_node(traffic_total=1600, traffic_rate=50.0)], server=server_metrics(cpu_pct=25.0))
    node_id = get_node(env, server_id)["id"]

    sh = env.get(f"/api/servers/{server_id}/history?minutes=1")
    assert sh.status_code == 200
    data = sh.json()
    assert data["minutes"] == 5
    assert len(data["points"]) >= 1
    for point in data["points"]:
        assert set(point) == {"ts", "cpu", "mem_pct", "disk_pct", "net_rx_rate", "net_tx_rate", "load1"}
        assert point["mem_pct"] == 50.0 and point["disk_pct"] == 25.0

    nh = env.get(f"/api/nodes/{node_id}/history?minutes=60")
    ndata = nh.json()
    assert ndata["minutes"] == 60 and len(ndata["points"]) >= 1
    for point in ndata["points"]:
        assert set(point) == {"ts", "cpu_pct", "mem_bytes", "traffic_rate", "traffic_used", "traffic_ok"}

    assert env.get(f"/api/nodes/{node_id}/history?minutes=999999").json()["minutes"] == 7 * 24 * 60
    assert env.get("/api/servers/9999/history").status_code == 404
    assert env.get("/api/nodes/9999/history").status_code == 404


def test_maintenance_expires_commands_and_prunes_samples(env):
    login_ok(env)
    _, server_id, token = register_agent(env)
    heartbeat(env, token)
    node_id = get_node(env, server_id)["id"]

    now = int(time.time())
    # 1) Pending command that was never picked up.
    pending_id = store.create_command(server_id, "cmd.exec", {"command": "echo 1", "timeout": 5})
    with db.transaction() as conn:
        conn.execute("UPDATE commands SET created_at = ? WHERE id = ?", (now - store.PENDING_COMMAND_TTL - 10, pending_id))
    store.expire_commands()
    c1 = env.get(f"/api/commands/{pending_id}").json()["command"]
    assert c1["status"] == "timeout" and c1["error"] == "مهلت اجرای دستور تمام شد" and c1["done_at"] > 0

    # 2) Command delivered to an agent that never answered.
    sent_id = store.create_command(server_id, "cmd.exec", {"command": "echo 2", "timeout": 5})
    assert [c["id"] for c in heartbeat(env, token)["commands"]] == [sent_id]
    with db.transaction() as conn:
        conn.execute("UPDATE commands SET sent_at = ? WHERE id = ?", (now - store.SENT_COMMAND_TTL - 10, sent_id))
    # 3) Fresh pending command must survive.
    fresh_id = store.create_command(server_id, "cmd.exec", {"command": "echo 3", "timeout": 5})

    store.expire_commands()
    c2 = env.get(f"/api/commands/{sent_id}").json()["command"]
    assert c2["status"] == "timeout" and c2["error"] == "ایجنت پاسخی برنگرداند"
    c3 = env.get(f"/api/commands/{fresh_id}").json()["command"]
    assert c3["status"] == "pending"

    # Sample pruning respects retention_days.
    old_ts = now - 30 * 86400
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO server_samples (server_id, ts, cpu) VALUES (?, ?, ?)", (server_id, old_ts, 99.0)
        )
        conn.execute(
            "INSERT INTO node_samples (node_id, ts, traffic_used) VALUES (?, ?, ?)", (node_id, old_ts, 12345)
        )
    store.set_setting("retention_days", "7")
    store.prune_samples()
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM server_samples WHERE ts < ?", (now - 7 * 86400,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM node_samples WHERE ts < ?", (now - 7 * 86400,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM server_samples WHERE ts >= ?", (now - 7 * 86400,)).fetchone()[0] >= 1
        assert conn.execute("SELECT COUNT(*) FROM node_samples WHERE ts >= ?", (now - 7 * 86400,)).fetchone()[0] >= 1

    # Expired sessions are removed by maintenance().
    raw = store.create_session(1, 3600, "1.2.3.4")
    assert store.get_session(raw) is not None
    with db.transaction() as conn:
        conn.execute("UPDATE sessions SET expires_at = ? WHERE token_hash = ?", (now - 5, token_hash(raw)))
    store.maintenance()
    assert store.get_session(raw) is None
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions WHERE token_hash = ?", (token_hash(raw),)).fetchone()[0] == 0

    # reset_node_traffic_all moves every baseline on the server.
    store.reset_node_traffic_all(server_id)
    node = get_node(env, server_id)
    assert node["traffic_base"] == node["traffic_total"] and node["traffic_used"] == 0


# --------------------------------------------------------------------------- #
# Secret hygiene
# --------------------------------------------------------------------------- #


def test_no_secrets_leaked_in_responses(env):
    login_ok(env)
    created = create_server(env, "secret-check")
    enroll_token = created["enroll_token"]
    server_id = created["server"]["id"]
    reg = env.post("/api/agent/register", json={"token": enroll_token}).json()
    agent_token = reg["agent_token"]
    heartbeat(env, agent_token)
    node_id = get_node(env, server_id)["id"]

    secrets = [enroll_token, agent_token, token_hash(enroll_token), token_hash(agent_token)]
    urls = [
        "/api/overview",
        "/api/servers",
        f"/api/servers/{server_id}",
        f"/api/servers/{server_id}/history",
        "/api/nodes",
        f"/api/nodes/{node_id}",
        f"/api/nodes/{node_id}/history",
        "/api/settings",
        "/api/me",
        "/api/audit",
    ]
    for url in urls:
        res = env.get(url)
        assert res.status_code == 200, url
        assert res.headers.get("cache-control") == "no-store", url
        for secret in secrets:
            assert secret not in res.text, (url, secret)

    forbidden_keys = {"agent_token_hash", "enroll_token_hash", "agent_token", "enroll_token"}
    for url in ("/api/overview", "/api/servers", f"/api/servers/{server_id}"):
        data = env.get(url).json()
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                assert not (set(item) & forbidden_keys), (url, set(item) & forbidden_keys)
                stack.extend(item.values())
            elif isinstance(item, list):
                stack.extend(item)

    # The create response still exposes the one-time enroll token (needed for install), but never hashes.
    assert enroll_token in json.dumps(created)
    assert "enroll_token_hash" not in created["server"] and "agent_token_hash" not in created["server"]


# --------------------------------------------------------------------------- #
# Bootstrap CLI
# --------------------------------------------------------------------------- #


def test_bootstrap_cli(tmp_path):
    data_dir = tmp_path / "boot-data"
    # Equivalent to `python -m app.bootstrap ...` from the panel directory; the
    # explicit sys.path insert also works with embeddable Python builds.
    runner = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from app import bootstrap; raise SystemExit(bootstrap.main(sys.argv[2:]))"
    )
    cmd = [sys.executable, "-c", runner, str(PANEL_DIR), "--data-dir", str(data_dir), "--username", "admin"]

    first = subprocess.run(cmd, cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60)
    assert first.returncode == 0, first.stderr
    lines = first.stdout.strip().splitlines()
    assert lines[0] == "CREATED admin"
    assert lines[1].startswith("PASSWORD ")
    generated = lines[1].split(" ", 1)[1]
    assert len(generated) >= 8

    conn = sqlite3.connect(str(data_dir / "nodeguard.db"))
    try:
        row = conn.execute("SELECT username, password_hash FROM users WHERE username = 'admin'").fetchone()
    finally:
        conn.close()
    assert row is not None and row[0] == "admin" and verify_password(generated, row[1])

    second = subprocess.run(cmd, cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60)
    assert second.returncode == 0
    assert second.stdout.strip() == "USER_EXISTS admin"

    reset = subprocess.run(
        cmd + ["--reset-password", "--password", "NewPass12345!"],
        cwd=str(PANEL_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert reset.returncode == 0, reset.stderr
    assert reset.stdout.strip() == "RESET admin"
    conn = sqlite3.connect(str(data_dir / "nodeguard.db"))
    try:
        row = conn.execute("SELECT password_hash FROM users WHERE username = 'admin'").fetchone()
    finally:
        conn.close()
    assert verify_password("NewPass12345!", row[0]) is True
    assert verify_password(generated, row[0]) is False

    short = subprocess.run(
        cmd + ["--username", "bob", "--password", "short"],
        cwd=str(PANEL_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert short.returncode == 2 and "at least 8 characters" in short.stderr

    empty_user = subprocess.run(
        cmd + ["--username", "   ", "--password", "LongEnough1!"],
        cwd=str(PANEL_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert empty_user.returncode == 2 and "username is empty" in empty_user.stderr


# --------------------------------------------------------------------------- #
# First-run setup token flow
# --------------------------------------------------------------------------- #


def _issue_token(ttl=900):
    raw, expires_at = store.issue_setup_token(ttl)
    return raw, expires_at


def test_setup_status_and_complete_flow(fresh_env):
    # No admin yet: public status says setup is needed, without leaking anything.
    res = fresh_env.get("/api/setup/status")
    assert res.status_code == 200
    assert res.json() == {"needs_setup": True, "token_active": False, "token_expires_in": 0}
    assert res.headers["cache-control"] == "no-store"

    token, expires_at = _issue_token(900)
    status = fresh_env.get("/api/setup/status").json()
    assert status["needs_setup"] is True and status["token_active"] is True
    assert 890 <= status["token_expires_in"] <= 900
    assert token not in json.dumps(status)
    assert abs(expires_at - (store.now() + 900)) <= 2

    payload = {"token": token, "username": "boss", "password": "StrongPass123!"}

    # CSRF header is required for the mutating setup call.
    no_csrf = fresh_env.post("/api/setup", json=payload)
    assert no_csrf.status_code == 403 and no_csrf.json()["detail"] == "درخواست نامعتبر است."

    # Validation errors do not burn the token.
    bad_token = fresh_env.post("/api/setup", json={**payload, "token": "wrong"}, headers=CSRF)
    assert bad_token.status_code == 400 and "نامعتبر" in bad_token.json()["detail"]
    short = fresh_env.post("/api/setup", json={**payload, "password": "short"}, headers=CSRF)
    assert short.status_code == 422 and "حداقل ۸ کاراکتر" in short.json()["detail"]
    bad_user = fresh_env.post("/api/setup", json={**payload, "username": "a b!"}, headers=CSRF)
    assert bad_user.status_code == 422 and "نام کاربری" in bad_user.json()["detail"]
    assert fresh_env.get("/api/setup/status").json()["token_active"] is True

    ok = fresh_env.post("/api/setup", json=payload, headers=CSRF)
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"ok": True, "user": {"username": "boss"}}
    cookie = ok.headers["set-cookie"].lower()
    assert "ng_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie

    # Setup returns a valid session, so the panel is immediately usable.
    me = fresh_env.get("/api/me")
    assert me.status_code == 200 and me.json()["username"] == "boss"
    assert fresh_env.get("/api/setup/status").json() == {
        "needs_setup": False,
        "token_active": False,
        "token_expires_in": 0,
    }
    assert fresh_env.get("/api/overview").status_code == 200

    # Token was single-use and is no longer stored anywhere.
    again = fresh_env.post("/api/setup", json={**payload, "username": "other"}, headers=CSRF)
    assert again.status_code == 409 and "قبلاً راه‌اندازی شده" in again.json()["detail"]
    assert store.get_setting("setup_token_hash", "") == ""
    assert store.get_setting("setup_token_expires_at", "") == ""

    # The password is stored as a scrypt hash, not plaintext; audit has no token.
    row = store.get_user_by_username("boss")
    assert row is not None and verify_password("StrongPass123!", row["password_hash"])
    assert "StrongPass123!" not in row["password_hash"]
    audit = json.dumps(store.list_audit(50), ensure_ascii=False)
    assert "setup.completed" in audit
    assert token not in audit and "StrongPass123!" not in audit

    # Later logins use the credentials chosen during setup.
    fresh_env.post("/api/auth/logout", headers=CSRF)
    assert fresh_env.get("/api/me").status_code == 401
    assert login(fresh_env, "boss", "StrongPass123!").status_code == 200
    assert login(fresh_env, "boss", "wrong-password").status_code == 401


def test_setup_token_expiry_and_reissue(fresh_env):
    old_token, _ = _issue_token(900)
    new_token, _ = _issue_token(900)
    assert new_token != old_token
    # Re-issuing replaces the previous token.
    payload = {"token": old_token, "username": "admin", "password": "StrongPass123!"}
    res = fresh_env.post("/api/setup", json=payload, headers=CSRF)
    assert res.status_code == 400 and "نامعتبر" in res.json()["detail"]

    # Force the active token into the past.
    store.set_setting("setup_token_expires_at", str(store.now() - 5))
    status = fresh_env.get("/api/setup/status").json()
    assert status == {"needs_setup": True, "token_active": False, "token_expires_in": 0}
    payload["token"] = new_token
    expired = fresh_env.post("/api/setup", json=payload, headers=CSRF)
    assert expired.status_code == 410 and "منقضی" in expired.json()["detail"]
    assert fresh_env.get("/api/setup/status").json()["needs_setup"] is True

    # A fresh 15-minute token works and setup completes.
    fresh_token, fresh_expires = _issue_token(900)
    assert abs(fresh_expires - (store.now() + 900)) <= 2
    payload["token"] = fresh_token
    ok = fresh_env.post("/api/setup", json=payload, headers=CSRF)
    assert ok.status_code == 200
    assert store.count_users() == 1


def test_setup_without_username_creates_default_admin(fresh_env):
    token, _ = _issue_token(900)
    ok = fresh_env.post(
        "/api/setup",
        json={"token": token, "password": "StrongPass123!"},
        headers=CSRF,
    )
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"ok": True, "user": {"username": "admin"}}
    assert store.count_users() == 1
    assert store.get_user_by_username("admin") is not None
    assert fresh_env.get("/api/me").json()["username"] == "admin"
    fresh_env.post("/api/auth/logout", headers=CSRF)
    assert fresh_env.post("/api/auth/login", json={"password": "StrongPass123!"}).status_code == 200


def test_setup_refused_when_admin_exists(env):
    status = env.get("/api/setup/status").json()
    assert status == {"needs_setup": False, "token_active": False, "token_expires_in": 0}
    with pytest.raises(store.SetupError) as exc:
        store.issue_setup_token(900)
    assert exc.value.code == "already_setup"
    res = env.post(
        "/api/setup",
        json={"token": "x" * 20, "username": "boss", "password": "StrongPass123!"},
        headers=CSRF,
    )
    assert res.status_code == 409 and "قبلاً راه‌اندازی شده" in res.json()["detail"]
    assert store.count_users() == 1


def test_setup_api_is_rate_limited(fresh_env):
    token, _ = _issue_token(900)
    payload = {"token": "bad-token", "username": "admin", "password": "StrongPass123!"}
    for _ in range(10):
        res = fresh_env.post("/api/setup", json=payload, headers=CSRF)
        assert res.status_code == 400
    blocked = fresh_env.post("/api/setup", json={**payload, "token": token}, headers=CSRF)
    assert blocked.status_code == 429 and "زیاد" in blocked.json()["detail"]
    # Setup was not completed while throttled.
    assert fresh_env.get("/api/setup/status").json()["needs_setup"] is True


def test_bootstrap_setup_token_cli(tmp_path):
    data_dir = tmp_path / "setup-boot"
    runner = (
        "import sys; sys.path.insert(0, sys.argv[1]); "
        "from app import bootstrap; raise SystemExit(bootstrap.main(sys.argv[2:]))"
    )
    cmd = [sys.executable, "-c", runner, str(PANEL_DIR), "--data-dir", str(data_dir), "--issue-setup-token"]

    first = subprocess.run(cmd, cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60)
    assert first.returncode == 0, first.stderr
    lines = first.stdout.strip().splitlines()
    assert lines[0].startswith("SETUP_TOKEN ") and len(lines[0].split(" ", 1)[1]) >= 40
    token1 = lines[0].split(" ", 1)[1]
    assert lines[1].startswith("SETUP_EXPIRES_AT ")
    expires1 = int(lines[1].split(" ", 1)[1])
    assert 890 <= expires1 - store.now() <= 900
    assert lines[2] == "SETUP_URL"

    # Only the hash is stored; the raw token never touches SQLite.
    conn = sqlite3.connect(str(data_dir / "nodeguard.db"))
    try:
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        settings = dict(conn.execute("SELECT key, value FROM settings").fetchall())
        blob = "\n".join(conn.iterdump())
    finally:
        conn.close()
    assert users == 0
    assert settings["setup_token_hash"] == token_hash(token1)
    assert token1 not in blob

    # Re-running replaces the previous token.
    second = subprocess.run(
        cmd + ["--setup-ttl", "600"], cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60
    )
    assert second.returncode == 0, second.stderr
    lines2 = second.stdout.strip().splitlines()
    token2 = lines2[0].split(" ", 1)[1]
    expires2 = int(lines2[1].split(" ", 1)[1])
    assert token2 != token1 and 590 <= expires2 - store.now() <= 600
    db.set_data_dir(str(data_dir))
    db.init_db()
    assert store.get_setting("setup_token_hash") == token_hash(token2)

    # Invalid TTL is rejected before touching the stored token.
    bad_ttl = subprocess.run(
        cmd + ["--setup-ttl", "10"], cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60
    )
    assert bad_ttl.returncode == 2 and "between 60 and 3600" in bad_ttl.stderr

    # Once an admin exists the CLI reports USERS_EXIST and issues nothing.
    store.create_user("admin", hash_password(PASSWORD))
    third = subprocess.run(cmd, cwd=str(PANEL_DIR), capture_output=True, text=True, timeout=60)
    assert third.returncode == 0 and third.stdout.strip() == "USERS_EXIST"
    assert store.get_setting("setup_token_hash") == token_hash(token2)


# --------------------------------------------------------------------------- #
# Store-level helpers
# --------------------------------------------------------------------------- #


def test_server_status_thresholds(env):
    now = 1_000_000

    def row(**extra):
        data = {"agent_token_hash": "h", "last_seen": now, "push_interval": 5}
        data.update(extra)
        return data

    assert store.server_status({"agent_token_hash": None, "last_seen": 0, "push_interval": 5}, now) == "pending"
    assert store.server_status(row(last_seen=now - 30), now) == "online"
    assert store.server_status(row(last_seen=now - 31), now) == "offline"
    assert store.server_status(row(last_seen=0), now) == "offline"
    # interval 10 -> max(30, 10*4+10) = 50
    assert store.server_status(row(last_seen=now - 50, push_interval=10), now) == "online"
    assert store.server_status(row(last_seen=now - 51, push_interval=10), now) == "offline"


def test_store_serialize_helpers_do_not_expose_hashes(env):
    sid = store.create_server("direct", "notes")
    raw, _ = store.issue_enroll_token(sid)
    row_srv = store.fetch_server(sid)
    serialized = store.serialize_server(row_srv, [], store.now())
    assert "enroll_token_hash" not in serialized and "agent_token_hash" not in serialized
    assert serialized["install_command"] is None
    assert raw not in json.dumps(serialized)
    assert store.delete_server(sid) is True
    assert store.delete_server(sid) is False
    assert store.fetch_server(sid) is None


# --------------------------------------------------------------------------- #
# Node deletion
# --------------------------------------------------------------------------- #


def _sample_count(node_id):
    with db.connection() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM node_samples WHERE node_id = ?", (int(node_id),)
        ).fetchone()[0]


def _node_delete_payload(node_id, **overrides):
    payload = {
        "node_id": int(node_id),
        "key": "pasarguard:pg-node",
        "kind": "pasarguard",
        "name": "pg-node",
        "mode": "docker",
        "service_name": "pg-node-service.service",
        "container_name": "node",
        "app_dir": "/opt/pg-node",
        "data_dir": "/var/lib/pg-node",
    }
    payload.update(overrides)
    return payload


def test_delete_node_authorization_validation_queue_and_duplicate_guard(env):
    login_ok(env)
    _, server_id, token = register_agent(env, "srv-del")
    heartbeat(env, token)
    node = get_node(env, server_id)
    node_id = node["id"]

    # Must be signed in and send the CSRF header.
    env.cookies.clear()
    anon = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    assert anon.status_code == 401 and anon.json()["detail"] == "ابتدا وارد شوید."
    login_ok(env)
    assert env.delete(f"/api/nodes/{node_id}").status_code == 403
    assert env.delete("/api/nodes/9999", headers=CSRF).status_code == 404

    # node.delete is only accepted through the dedicated node route.
    raw_cmd = env.post(
        f"/api/servers/{server_id}/commands",
        json={"kind": "node.delete", "payload": {}},
        headers=CSRF,
    )
    assert raw_cmd.status_code == 400
    assert "این نوع دستور از این مسیر پشتیبانی نمی‌شود" in raw_cmd.json()["detail"]

    res = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    assert res.status_code == 200, res.text
    cmd = res.json()["command"]
    assert cmd["kind"] == "node.delete" and cmd["status"] == "pending"
    assert cmd["server_id"] == server_id
    assert cmd["payload"] == _node_delete_payload(node_id)
    cmd_id = cmd["id"]

    # Audit records the queued command under the original user.
    entries = env.get("/api/audit?limit=50").json()["entries"]
    queued = [e for e in entries if e["action"] == "command.node.delete"]
    assert len(queued) == 1 and queued[0]["username"] == "admin"
    assert f"command_id={cmd_id}" in queued[0]["detail"]

    # While pending, duplicate deletes and node actions/logs are rejected.
    dup = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    assert dup.status_code == 409 and dup.json()["detail"] == "حذف این نود در حال انجام است."
    act = env.post(f"/api/nodes/{node_id}/action", json={"action": "stop"}, headers=CSRF)
    assert act.status_code == 409 and act.json()["detail"] == "حذف این نود در حال انجام است."
    logs = env.post(f"/api/nodes/{node_id}/logs", json={"lines": 20}, headers=CSRF)
    assert logs.status_code == 409 and logs.json()["detail"] == "حذف این نود در حال انجام است."

    # The command is delivered exactly once with the snapshot payload.
    delivered = heartbeat(env, token)["commands"]
    assert [c["id"] for c in delivered] == [cmd_id]
    assert delivered[0]["kind"] == "node.delete"
    assert delivered[0]["payload"] == _node_delete_payload(node_id)
    assert env.get(f"/api/commands/{cmd_id}").json()["command"]["status"] == "sent"
    assert heartbeat(env, token)["commands"] == []

    # Still blocked while sent and waiting for the agent result.
    dup2 = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    assert dup2.status_code == 409 and dup2.json()["detail"] == "حذف این نود در حال انجام است."
    actions = [e["action"] for e in env.get("/api/audit?limit=50").json()["entries"]]
    assert "node.deleted" not in actions


def test_delete_node_offline_rejected_and_missing_node_allowed(env):
    login_ok(env)
    _, server_id, token = register_agent(env, "srv-missing")
    rb = make_node(
        key="rebecca:rb", kind="rebecca", name="rb", mode="binary",
        service_name="rb.service", container_name="", app_dir="/opt/rb", data_dir="/var/lib/rb",
    )
    heartbeat(env, token, nodes=[make_node(), rb])
    listed = {n["node_key"]: n for n in env.get(f"/api/servers/{server_id}").json()["nodes"]}
    missing_id = listed["rebecca:rb"]["id"]
    pg_id = listed["pasarguard:pg-node"]["id"]

    # Second discovery omits the Rebecca node: it is marked missing.
    heartbeat(env, token, nodes=[make_node()])
    missing = env.get(f"/api/nodes/{missing_id}").json()["node"]
    assert missing["present"] is False and missing["state"] == "missing"

    # A missing node cannot be controlled or read logs, but can be deleted.
    act = env.post(f"/api/nodes/{missing_id}/action", json={"action": "stop"}, headers=CSRF)
    assert act.status_code == 409 and act.json()["detail"] == "این نود روی سرور پیدا نشد."
    logs = env.post(f"/api/nodes/{missing_id}/logs", json={"lines": 20}, headers=CSRF)
    assert logs.status_code == 409 and logs.json()["detail"] == "این نود روی سرور پیدا نشد."
    res = env.delete(f"/api/nodes/{missing_id}", headers=CSRF)
    assert res.status_code == 200, res.text
    cmd = res.json()["command"]
    assert cmd["kind"] == "node.delete"
    assert cmd["payload"] == {
        "node_id": missing_id,
        "key": "rebecca:rb",
        "kind": "rebecca",
        "name": "rb",
        "mode": "binary",
        "service_name": "rb.service",
        "container_name": "",
        "app_dir": "/opt/rb",
        "data_dir": "/var/lib/rb",
    }

    # An offline server rejects deletion.
    with db.transaction() as conn:
        conn.execute("UPDATE servers SET last_seen = last_seen - 1000 WHERE id = ?", (server_id,))
    offline = env.delete(f"/api/nodes/{pg_id}", headers=CSRF)
    assert offline.status_code == 409
    assert offline.json()["detail"] == "سرور آفلاین است یا هنوز ایجنت آن متصل نشده است."

    # The queued missing-node command is delivered once and deletes the row.
    cmd_id = cmd["id"]
    delivered = heartbeat(env, token)["commands"]
    assert [c["id"] for c in delivered] == [cmd_id]
    done = env.post(
        "/api/agent/command_result",
        json={"id": cmd_id, "ok": True, "output": "removed", "error": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert done.status_code == 200
    assert env.get(f"/api/nodes/{missing_id}").status_code == 404
    remaining = env.get(f"/api/servers/{server_id}").json()["nodes"]
    assert [n["node_key"] for n in remaining] == ["pasarguard:pg-node"]


def test_delete_node_result_failure_keeps_row_and_success_removes_all(env):
    login_ok(env)
    _, server_id, token = register_agent(env, "srv-result")
    heartbeat(env, token)
    node = get_node(env, server_id)
    node_id = node["id"]
    assert _sample_count(node_id) >= 1

    # A failed result keeps the node row, samples and deletion audit clean.
    res = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    cmd = res.json()["command"]
    heartbeat(env, token)
    failed = env.post(
        "/api/agent/command_result",
        json={"id": cmd["id"], "ok": False, "output": "stop failed", "error": "boom"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert failed.status_code == 200
    got = env.get(f"/api/commands/{cmd['id']}").json()["command"]
    assert got["status"] == "failed" and got["error"] == "boom" and got["output"] == "stop failed"
    assert env.get(f"/api/nodes/{node_id}").status_code == 200
    assert _sample_count(node_id) >= 1
    entries = env.get("/api/audit?limit=100").json()["entries"]
    assert "node.deleted" not in [e["action"] for e in entries]

    # After a failure the node is not blocked: retry and succeed.
    retry = env.delete(f"/api/nodes/{node_id}", headers=CSRF)
    assert retry.status_code == 200
    cmd2 = retry.json()["command"]
    assert cmd2["id"] != cmd["id"]
    delivered = heartbeat(env, token)["commands"]
    assert [c["id"] for c in delivered] == [cmd2["id"]]
    done = env.post(
        "/api/agent/command_result",
        json={"id": cmd2["id"], "ok": True, "output": "deleted node pasarguard:pg-node", "error": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert done.status_code == 200
    got2 = env.get(f"/api/commands/{cmd2['id']}").json()["command"]
    assert got2["status"] == "done" and got2["output"].startswith("deleted node")

    # On success the node row and its samples are gone.
    assert env.get(f"/api/nodes/{node_id}").status_code == 404
    assert env.get(f"/api/servers/{server_id}").json()["nodes"] == []
    assert env.get("/api/nodes").json()["nodes"] == []
    assert _sample_count(node_id) == 0
    assert env.get("/api/overview").json()["stats"]["nodes_total"] == 0

    # node.deleted audit keeps the original user and the command reference.
    entries = env.get("/api/audit?limit=100").json()["entries"]
    deleted = [e for e in entries if e["action"] == "node.deleted"]
    assert len(deleted) == 1 and deleted[0]["username"] == "admin"
    assert "node=pasarguard:pg-node" in deleted[0]["detail"]
    assert f"({node_id})" in deleted[0]["detail"]
    assert f"command_id={cmd2['id']}" in deleted[0]["detail"]

    # Duplicate delete is now 404 and a later heartbeat cannot resurrect it.
    assert env.delete(f"/api/nodes/{node_id}", headers=CSRF).status_code == 404
    heartbeat(env, token, nodes=[])
    assert env.get("/api/nodes").json()["nodes"] == []


def test_delete_node_late_success_and_key_mismatch_guard(env):
    login_ok(env)
    _, server_id, token = register_agent(env, "srv-late")
    heartbeat(env, token)
    node_id = get_node(env, server_id)["id"]
    cmd_id = env.delete(f"/api/nodes/{node_id}", headers=CSRF).json()["command"]["id"]
    heartbeat(env, token)
    now = int(time.time())
    with db.transaction() as conn:
        conn.execute(
            "UPDATE commands SET status = 'timeout', sent_at = ?, error = ? WHERE id = ?",
            (now - 9999, "ایجنت پاسخی برنگرداند", cmd_id),
        )

    # Even if the command was already marked timed out, a late success still
    # marks it done and removes the node row.
    late = env.post(
        "/api/agent/command_result",
        json={"id": cmd_id, "ok": True, "output": "late success", "error": ""},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert late.status_code == 200
    got = env.get(f"/api/commands/{cmd_id}").json()["command"]
    assert got["status"] == "done" and got["output"] == "late success"
    assert env.get(f"/api/nodes/{node_id}").status_code == 404

    # Recreate the node; a node.delete result whose snapshot key does not match
    # the row must not delete the node.
    heartbeat(env, token)
    node2 = get_node(env, server_id)
    assert node2["id"] != node_id
    before = [e for e in env.get("/api/audit?limit=100").json()["entries"] if e["action"] == "node.deleted"]
    wrong_id = store.create_command(
        server_id, "node.delete", _node_delete_payload(node2["id"], key="pasarguard:other")
    )
    assert store.finish_command(wrong_id, server_id, True, "removed", "") is True
    assert env.get(f"/api/nodes/{node2['id']}").status_code == 200
    after = [e for e in env.get("/api/audit?limit=100").json()["entries"] if e["action"] == "node.deleted"]
    assert len(after) == len(before)
    assert all(f"({node2['id']})" not in e["detail"] for e in after)


def test_node_delete_ui_controls_and_translations(env):
    js = env.get("/assets/app.js").text
    catalog = _en_catalog(js)
    assert len(catalog) >= 470
    assert "function actDeleteNode(el)" in js
    assert "'node-delete': actDeleteNode," in js
    assert 'data-action=\\"node-delete\\"' in js

    row_btn = '<button type="button" class="btn btn-xs btn-danger" data-action="node-delete" data-node-id="{0}" title="حذف نود">{1} حذف</button>'
    assert row_btn in catalog
    assert catalog[row_btn] == '<button type="button" class="btn btn-xs btn-danger" data-action="node-delete" data-node-id="{0}" title="Delete node">{1} Delete</button>'
    detail_btn = '<button type="button" class="btn btn-sm btn-danger" data-action="node-delete" data-node-id="{0}">{1} حذف نود</button>'
    assert detail_btn in catalog
    assert catalog[detail_btn] == '<button type="button" class="btn btn-sm btn-danger" data-action="node-delete" data-node-id="{0}">{1} Delete node</button>'

    # The node detail header carries a 12th placeholder for the delete button.
    head_keys = [k for k in catalog if "open-node-limits" in k and "Host server:" in catalog[k]]
    assert len(head_keys) == 1
    assert "{12}" in head_keys[0] and "{12}" in catalog[head_keys[0]]

    fn_start = js.index("function actDeleteNode(el)")
    fn_end = js.index("function actResetTraffic(el)", fn_start)
    fn = js[fn_start:fn_end]
    assert 'title: t("حذف نود"),' in fn
    assert 'confirmLabel: t("حذف نود"),' in fn
    assert "danger: true," in fn
    assert "api(`/nodes/${nodeId}`, { method: 'DELETE' })" in fn
    assert "waitCommand(res.command.id, { timeoutMs: 120000 })" in fn
    assert 'toast(t("نود «{0}» حذف شد.", name), \'ok\');' in fn
    assert "state.route.name === 'node' && state.route.params.id === nodeId" in fn
    assert "goto('#/nodes')" in fn
    confirm_keys = [k for k in catalog if "این عملیات برگشت‌پذیر نیست" in k and "systemd" in k]
    assert len(confirm_keys) == 1
    assert "irreversible" in catalog[confirm_keys[0]]
    assert "systemd" in catalog[confirm_keys[0]] and "Docker" in catalog[confirm_keys[0]]

    expected = {
        "حذف نود": "Delete node",
        "حذف نود از سرور": "Node deleted",
        "حذف این نود در حال انجام است.": "Deletion of this node is already in progress.",
        "اطلاعات نود برای حذف معتبر نیست.": "Node deletion details are invalid.",
        "منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد.": "This node's resources are shared with another node; deletion was not performed.",
        "سرویس systemd این نود متوقف نشد؛ حذف انجام نشد.": "The node's systemd service could not be stopped; deletion was not performed.",
    }
    for fa, en in expected.items():
        assert catalog.get(fa) == en
    assert "'command.node.delete': 'حذف نود از سرور'," in js
    assert "'node.deleted': 'حذف نود از سرور'," in js
    for rule in (
        "[/^حذف این نود در حال انجام است\\.$/, 'Deletion of this node is already in progress.'],",
        "[/^اطلاعات نود برای حذف معتبر نیست\\.$/, 'Node deletion details are invalid.'],",
        "[/^منابع این نود با نود دیگری مشترک است؛ حذف انجام نشد\\.$/, \"This node's resources are shared with another node; deletion was not performed.\"],",
        "[/^سرویس systemd این نود متوقف نشد؛ حذف انجام نشد\\.$/, \"The node's systemd service could not be stopped; deletion was not performed.\"],",
    ):
        assert rule in js
