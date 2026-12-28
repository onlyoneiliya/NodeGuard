"""Admin-facing JSON API for the NodeGuard web panel."""

from __future__ import annotations

import json
import os
import re
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from . import store
from .basepath import base_path_from_scope
from .schemas import (
    CommandIn,
    EnrollTokenIn,
    LoginIn,
    NodeActionIn,
    NodeLogsIn,
    NodeUpdateIn,
    PasswordIn,
    ServerCreateIn,
    ServerUpdateIn,
    SettingsIn,
    SetupIn,
)
from .security import SESSION_COOKIE, LoginThrottle, hash_password, verify_password
from .version import PANEL_VERSION

router = APIRouter(prefix="/api")
throttle = LoginThrottle()

SESSION_HOURS = int(os.environ.get("NODEGUARD_SESSION_HOURS", str(24 * 7)))
_URL_RE = re.compile(r"^https?://[^\s/]+(?:/[^\s]*)?$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_.@-]{3,64}$")


# --------------------------------------------------------------------------- #
# Auth helpers
# --------------------------------------------------------------------------- #


def current_user(request: Request) -> dict:
    token = request.cookies.get(SESSION_COOKIE, "")
    session = store.get_session(token)
    if session is None:
        raise HTTPException(status_code=401, detail="ابتدا وارد شوید.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        # CSRF guard: custom header cannot be sent cross-site without CORS approval.
        if request.headers.get("x-requested-with") != "nodeguard":
            raise HTTPException(status_code=403, detail="درخواست نامعتبر است.")
    return {"uid": int(session["user_id"]), "username": session["username"], "token": token}


def _request_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _is_https(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return proto.split(",")[0].strip() == "https"


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )


# --------------------------------------------------------------------------- #
# First-run setup (public while no admin user exists; token-gated)
# --------------------------------------------------------------------------- #


@router.get("/setup/status")
def setup_status():
    return store.setup_status()


@router.post("/setup")
def complete_setup(body: SetupIn, request: Request, response: Response):
    if request.headers.get("x-requested-with") != "nodeguard":
        raise HTTPException(status_code=403, detail="درخواست نامعتبر است.")
    ip = _request_ip(request)
    key = f"setup|{ip}"
    if throttle.blocked(key):
        raise HTTPException(status_code=429, detail="تلاش‌های ناموفق زیاد بود؛ چند دقیقه دیگر امتحان کنید.")
    token = (body.token or "").strip()
    username = (body.username or "").strip() or "admin"
    password = body.password or ""
    if not token:
        raise HTTPException(status_code=422, detail="توکن راه‌اندازی را وارد کنید.")
    if not _USERNAME_RE.fullmatch(username):
        raise HTTPException(
            status_code=422,
            detail="نام کاربری باید ۳ تا ۶۴ کاراکتر و شامل حروف انگلیسی، عدد و . _ - @ باشد.",
        )
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="رمز عبور باید حداقل ۸ کاراکتر باشد.")
    if len(password) > 256:
        raise HTTPException(status_code=422, detail="رمز عبور طولانی‌تر از حد مجاز است.")
    try:
        uid = store.create_admin_from_setup(token, username, hash_password(password))
    except store.SetupError as exc:
        if exc.code in ("invalid_token", "expired_token"):
            throttle.failure(key)
        status_code = {"already_setup": 409, "expired_token": 410, "invalid_token": 400}.get(exc.code, 400)
        raise HTTPException(status_code=status_code, detail=exc.message)
    throttle.success(key)
    session_token = store.create_session(uid, SESSION_HOURS * 3600, ip)
    _set_session_cookie(request, response, session_token)
    store.add_audit("setup.completed", f"ip={ip}", {"uid": uid, "username": username})
    return {"ok": True, "user": {"username": username}}


# --------------------------------------------------------------------------- #
# Auth routes
# --------------------------------------------------------------------------- #


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    ip = _request_ip(request)
    # Password-only login: throttle per client IP so variants of the optional
    # username field cannot be used to bypass the limiter.
    key = f"login|{ip}"
    if throttle.blocked(key):
        raise HTTPException(status_code=429, detail="تلاش‌های ناموفق زیاد بود؛ چند دقیقه دیگر امتحان کنید.")
    password = body.password or ""
    username = (body.username or "").strip()
    user = None
    if password:
        if username:
            candidate = store.get_user_by_username(username)
            if candidate is not None and verify_password(password, candidate["password_hash"]):
                user = candidate
        else:
            for candidate in store.list_users():
                if verify_password(password, candidate["password_hash"]):
                    user = candidate
                    break
    if user is None:
        throttle.failure(key)
        store.add_audit("login_failed", f"username={username[:60]} ip={ip}")
        raise HTTPException(status_code=401, detail="رمز عبور اشتباه است.")
    throttle.success(key)
    token = store.create_session(int(user["id"]), SESSION_HOURS * 3600, ip)
    _set_session_cookie(request, response, token)
    store.add_audit("login", f"ip={ip}", {"uid": int(user["id"]), "username": user["username"]})
    return {"ok": True, "user": {"username": user["username"]}}


@router.post("/auth/logout")
def logout(request: Request, response: Response, user: dict = Depends(current_user)):
    store.delete_session(user["token"])
    response.delete_cookie(SESSION_COOKIE, path="/")
    store.add_audit("logout", "", user)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {
        "username": user["username"],
        "panel_version": PANEL_VERSION,
        "session_hours": SESSION_HOURS,
        "retention_days": store.retention_days(),
        "push_interval": _push_interval(),
        "sample_interval": _sample_interval(),
        "public_url": store.get_setting("public_url", ""),
    }


@router.post("/auth/password")
def change_password(body: PasswordIn, user: dict = Depends(current_user)):
    if len(body.new_password or "") < 8:
        raise HTTPException(status_code=422, detail="رمز عبور جدید باید حداقل ۸ کاراکتر باشد.")
    row = store.get_user(user["uid"])
    if row is None or not verify_password(body.current_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="رمز عبور فعلی اشتباه است.")
    store.update_user_password(user["uid"], hash_password(body.new_password))
    store.add_audit("password.changed", "", user)
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Panel URL / install command helpers
# --------------------------------------------------------------------------- #


def _panel_base_url(request: Request) -> str:
    bp = base_path_from_scope(request.scope)
    configured = store.get_setting("public_url", "").strip().rstrip("/")
    if configured:
        # Generated agent install commands must always include the secret path.
        if bp:
            try:
                path_part = urlsplit(configured).path.rstrip("/")
            except ValueError:
                path_part = ""
            if not (path_part == bp or path_part.endswith(bp)):
                configured = configured + bp
        return configured
    scheme = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host}{bp}".rstrip("/")


def _install_command(base_url: str, token: str, insecure: bool = False) -> str:
    curl_flags = "-kfsSL" if insecure else "-fsSL"
    insecure_arg = " --insecure" if insecure else ""
    return (
        f"curl {curl_flags} {base_url}/install.sh | bash -s -- "
        f"--panel {base_url} --token {token}{insecure_arg}"
    )


def _push_interval() -> int:
    return store.push_interval()


def _sample_interval() -> float:
    return store.sample_interval()


def _enroll_payload(request: Request, server_id: int, insecure: bool) -> dict:
    raw, expires_at = store.issue_enroll_token(server_id)
    row = store.fetch_server(server_id)
    base = _panel_base_url(request)
    return {
        "server": store.serialize_server(row, [], store.now()),
        "enroll_token": raw,
        "enroll_expires_at": expires_at,
        "install_command": _install_command(base, raw, insecure),
    }


def _server_or_404(server_id: int):
    row = store.fetch_server(server_id)
    if row is None:
        raise HTTPException(status_code=404, detail="سرور پیدا نشد.")
    return row


def _node_or_404(node_id: int):
    row = store.fetch_node(node_id)
    if row is None:
        raise HTTPException(status_code=404, detail="نود پیدا نشد.")
    return row


def _require_online(server_row) -> None:
    if store.server_status(server_row) != "online":
        raise HTTPException(status_code=409, detail="سرور آفلاین است یا هنوز ایجنت آن متصل نشده است.")


def _create_command(server_row, kind: str, payload: dict, user: dict) -> dict:
    _require_online(server_row)
    command_id = store.create_command(int(server_row["id"]), kind, payload, user["uid"])
    store.add_audit(f"command.{kind}", f"server={server_row['name']} command_id={command_id}", user)
    return store.get_command(command_id)


# --------------------------------------------------------------------------- #
# Overview / servers
# --------------------------------------------------------------------------- #


@router.get("/overview")
def overview(user: dict = Depends(current_user)):
    data = store.build_overview()
    data["panel_version"] = PANEL_VERSION
    return data


@router.get("/servers")
def list_servers(user: dict = Depends(current_user)):
    data = store.build_overview()
    return {"server_time": data["server_time"], "servers": data["servers"]}


@router.post("/servers")
def create_server(body: ServerCreateIn, request: Request, user: dict = Depends(current_user)):
    name = (body.name or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="نام سرور را وارد کنید.")
    if len(name) > 80:
        raise HTTPException(status_code=422, detail="نام سرور حداکثر ۸۰ کاراکتر باشد.")
    server_id = store.create_server(name, body.notes or "")
    store.add_audit("server.created", f"server={name} ({server_id})", user)
    return _enroll_payload(request, server_id, body.insecure)


@router.get("/servers/{server_id}")
def get_server(server_id: int, user: dict = Depends(current_user)):
    row = _server_or_404(server_id)
    all_nodes = store.fetch_nodes()
    srv_nodes = [n for n in all_nodes if int(n["server_id"]) == int(server_id)]
    now_ts = store.now()
    server = store.serialize_server(row, srv_nodes, now_ts)
    nodes = [store.serialize_node(n, now_ts) for n in srv_nodes]
    return {
        "server": server,
        "nodes": nodes,
        "policies": store.policies_for_server(server_id),
        "server_time": now_ts,
    }


@router.patch("/servers/{server_id}")
def update_server(server_id: int, body: ServerUpdateIn, user: dict = Depends(current_user)):
    _server_or_404(server_id)
    if body.name is not None:
        if not body.name.strip():
            raise HTTPException(status_code=422, detail="نام سرور را وارد کنید.")
        if len(body.name.strip()) > 80:
            raise HTTPException(status_code=422, detail="نام سرور حداکثر ۸۰ کاراکتر باشد.")
    try:
        store.update_server(server_id, name=body.name, notes=body.notes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    row = store.fetch_server(server_id)
    nodes = [n for n in store.fetch_nodes() if int(n["server_id"]) == int(server_id)]
    store.add_audit("server.updated", f"server={row['name']} ({server_id})", user)
    return {"server": store.serialize_server(row, nodes, store.now())}


@router.post("/servers/{server_id}/enroll_token")
def regenerate_enroll_token(
    server_id: int,
    request: Request,
    body: Optional[EnrollTokenIn] = None,
    user: dict = Depends(current_user),
):
    row = _server_or_404(server_id)
    insecure = bool(body.insecure) if body is not None else False
    payload = _enroll_payload(request, server_id, insecure)
    store.add_audit("server.enroll_token", f"server={row['name']} ({server_id})", user)
    return payload


@router.delete("/servers/{server_id}")
def delete_server(server_id: int, user: dict = Depends(current_user)):
    row = _server_or_404(server_id)
    store.delete_server(server_id)
    store.add_audit("server.deleted", f"server={row['name']} ({server_id})", user)
    return {"ok": True}


# --------------------------------------------------------------------------- #
# Server commands (discover / shell / history)
# --------------------------------------------------------------------------- #


@router.post("/servers/{server_id}/commands")
def create_server_command(server_id: int, body: CommandIn, user: dict = Depends(current_user)):
    server = _server_or_404(server_id)
    kind = (body.kind or "").strip()
    payload = dict(body.payload or {})
    if kind == "cmd.exec":
        command = str(payload.get("command") or "").strip()
        if not command:
            raise HTTPException(status_code=422, detail="دستور خالی است.")
        if len(command) > 4000:
            raise HTTPException(status_code=422, detail="دستور طولانی است (حداکثر ۴۰۰۰ کاراکتر).")
        try:
            timeout = int(payload.get("timeout") or 30)
        except (TypeError, ValueError):
            timeout = 30
        clean_payload = {"command": command, "timeout": max(1, min(60, timeout))}
    elif kind in ("discover", "agent.update"):
        clean_payload = {}
    else:
        raise HTTPException(
            status_code=400,
            detail="این نوع دستور از این مسیر پشتیبانی نمی‌شود؛ برای نودها از مسیر نود استفاده کنید.",
        )
    command = _create_command(server, kind, clean_payload, user)
    return {"command": command}


@router.get("/commands/{command_id}")
def get_command(command_id: int, user: dict = Depends(current_user)):
    command = store.get_command(command_id)
    if command is None:
        raise HTTPException(status_code=404, detail="دستور پیدا نشد.")
    return {"command": command}


@router.get("/servers/{server_id}/history")
def server_history(server_id: int, minutes: int = 60, user: dict = Depends(current_user)):
    _server_or_404(server_id)
    minutes = max(5, min(7 * 24 * 60, int(minutes)))
    return {"minutes": minutes, "points": store.server_history(server_id, minutes)}


# --------------------------------------------------------------------------- #
# Nodes
# --------------------------------------------------------------------------- #


@router.get("/nodes")
def list_nodes(user: dict = Depends(current_user)):
    data = store.build_overview()
    return {"server_time": data["server_time"], "nodes": data["nodes"]}


@router.get("/nodes/{node_id}")
def get_node(node_id: int, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    server = store.fetch_server(int(row["server_id"]))
    now_ts = store.now()
    return {
        "node": store.serialize_node(row, now_ts),
        "server": store.serialize_server(server, [], now_ts),
        "server_time": now_ts,
    }


@router.patch("/nodes/{node_id}")
def update_node(node_id: int, body: NodeUpdateIn, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    fields = body.model_dump(exclude_unset=True, exclude_none=True)
    if "alias" in fields and len(str(fields["alias"]).strip()) > 80:
        raise HTTPException(status_code=422, detail="نام نمایشی حداکثر ۸۰ کاراکتر باشد.")
    if "limit_bytes" in fields and int(fields["limit_bytes"]) < 0:
        raise HTTPException(status_code=422, detail="سقف ترافیک نمی‌تواند منفی باشد.")
    if "limit_bytes" in fields and int(fields["limit_bytes"]) > 10 ** 15:
        raise HTTPException(status_code=422, detail="سقف ترافیک بیش از حد بزرگ است.")
    if "expires_at" in fields and int(fields["expires_at"]) < 0:
        raise HTTPException(status_code=422, detail="زمان انقضا نامعتبر است.")
    if "enforce" in fields:
        fields["enforce"] = bool(fields["enforce"])
    if not fields:
        raise HTTPException(status_code=422, detail="هیچ تغییری ارسال نشد.")
    try:
        ok = store.update_node_settings(
            node_id,
            alias=fields.get("alias") if "alias" in fields else None,
            limit_bytes=fields.get("limit_bytes") if "limit_bytes" in fields else None,
            expires_at=fields.get("expires_at") if "expires_at" in fields else None,
            enforce=fields.get("enforce") if "enforce" in fields else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if not ok:
        raise HTTPException(status_code=404, detail="نود پیدا نشد.")
    audit_fields = {k: v for k, v in fields.items() if k != "alias"}
    store.add_audit("node.settings", f"node={row['node_key']} ({node_id}) {json.dumps(audit_fields, ensure_ascii=False)}", user)
    return {"node": store.serialize_node(store.fetch_node(node_id), store.now())}


@router.post("/nodes/{node_id}/reset_traffic")
def reset_traffic(node_id: int, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    store.reset_node_traffic(node_id)
    store.add_audit("node.traffic_reset", f"node={row['node_key']} ({node_id})", user)
    return {"node": store.serialize_node(store.fetch_node(node_id), store.now())}


def _ensure_not_deleting(node_id: int) -> None:
    if store.pending_node_delete(node_id):
        raise HTTPException(status_code=409, detail="حذف این نود در حال انجام است.")


@router.delete("/nodes/{node_id}")
def delete_node(node_id: int, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    _ensure_not_deleting(node_id)
    server = _server_or_404(int(row["server_id"]))
    payload = {
        "node_id": int(row["id"]),
        "key": row["node_key"],
        "kind": row["kind"],
        "name": row["name"],
        "mode": row["mode"],
        "service_name": row["service_name"] or "",
        "container_name": row["container_name"] or "",
        "app_dir": row["app_dir"] or "",
        "data_dir": row["data_dir"] or "",
    }
    command = _create_command(server, "node.delete", payload, user)
    return {"command": command}


@router.post("/nodes/{node_id}/action")
def node_action(node_id: int, body: NodeActionIn, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    action = (body.action or "").strip().lower()
    if action not in ("start", "stop", "restart"):
        raise HTTPException(status_code=422, detail="عملیات نامعتبر است.")
    if not row["present"]:
        raise HTTPException(status_code=409, detail="این نود روی سرور پیدا نشد.")
    _ensure_not_deleting(node_id)
    server = _server_or_404(int(row["server_id"]))
    command = _create_command(server, f"node.{action}", {"key": row["node_key"]}, user)
    return {"command": command}


@router.post("/nodes/{node_id}/logs")
def node_logs(node_id: int, body: NodeLogsIn, user: dict = Depends(current_user)):
    row = _node_or_404(node_id)
    if not row["present"]:
        raise HTTPException(status_code=409, detail="این نود روی سرور پیدا نشد.")
    _ensure_not_deleting(node_id)
    lines = max(20, min(1000, int(body.lines or 120)))
    server = _server_or_404(int(row["server_id"]))
    command = _create_command(server, "node.logs", {"key": row["node_key"], "lines": lines}, user)
    return {"command": command}


@router.get("/nodes/{node_id}/history")
def node_history(node_id: int, minutes: int = 60, user: dict = Depends(current_user)):
    _node_or_404(node_id)
    minutes = max(5, min(7 * 24 * 60, int(minutes)))
    return {"minutes": minutes, "points": store.node_history(node_id, minutes)}


# --------------------------------------------------------------------------- #
# Settings and audit
# --------------------------------------------------------------------------- #


@router.get("/settings")
def get_settings(user: dict = Depends(current_user)):
    return {
        "public_url": store.get_setting("public_url", ""),
        "retention_days": store.retention_days(),
        "push_interval": _push_interval(),
        "sample_interval": _sample_interval(),
        "panel_version": PANEL_VERSION,
    }


@router.put("/settings")
def put_settings(body: SettingsIn, user: dict = Depends(current_user)):
    if body.public_url is not None:
        url = body.public_url.strip().rstrip("/")
        if url:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.netloc or not _URL_RE.match(url):
                raise HTTPException(status_code=422, detail="آدرس عمومی پنل باید با http:// یا https:// کامل باشد.")
        store.set_setting("public_url", url)
    if body.retention_days is not None:
        if not 1 <= int(body.retention_days) <= 90:
            raise HTTPException(status_code=422, detail="مدت نگهداری تاریخچه بین ۱ تا ۹۰ روز است.")
        store.set_setting("retention_days", str(int(body.retention_days)))
    if body.push_interval is not None:
        if not 2 <= int(body.push_interval) <= 60:
            raise HTTPException(status_code=422, detail="بازه ارسال ایجنت بین ۲ تا ۶۰ ثانیه است.")
        store.set_setting("push_interval", str(int(body.push_interval)))
    if body.sample_interval is not None:
        sample = float(body.sample_interval)
        if not 1.0 <= sample <= 10.0:
            raise HTTPException(status_code=422, detail="بازه نمونه‌برداری ترافیک بین ۱ تا ۱۰ ثانیه است.")
        store.set_setting("sample_interval", f"{sample:g}")
    store.add_audit(
        "settings.updated",
        json.dumps(body.model_dump(exclude_none=True), ensure_ascii=False),
        user,
    )
    return get_settings(user)


@router.get("/audit")
def audit_log(limit: int = 100, user: dict = Depends(current_user)):
    return {"entries": store.list_audit(limit)}
