"""HTTP endpoints called by NodeGuard agents, plus the agent install files."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse

from . import db, store
from .schemas import CommandResultIn, HeartbeatIn, RegisterIn

router = APIRouter()

AGENT_DIR = Path(__file__).resolve().parents[2] / "agent"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _bearer(authorization: Optional[str]) -> str:
    if not authorization:
        return ""
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def _require_agent(authorization: Optional[str] = Header(default=None)):
    server = store.get_server_by_agent_token(_bearer(authorization))
    if server is None:
        raise HTTPException(status_code=401, detail="توکن ایجنت نامعتبر است.")
    return server


@router.post("/api/agent/register")
def agent_register(body: RegisterIn, request: Request):
    server = store.get_server_by_enroll_token(body.token)
    if server is None:
        raise HTTPException(
            status_code=403,
            detail="توکن نصب نامعتبر یا منقضی شده است؛ از پنل توکن جدید بگیرید.",
        )
    info = body.model_dump(exclude={"token"})
    info["agent_ip"] = _client_ip(request)
    try:
        agent_token = store.enroll_server(int(server["id"]), info)
    except LookupError:
        raise HTTPException(status_code=409, detail="این توکن نصب قبلاً استفاده شده است.")
    store.add_audit("server.enrolled", f"server={server['name']} ({server['id']})")
    push_interval = _push_interval()
    return {
        "ok": True,
        "server_id": int(server["id"]),
        "agent_token": agent_token,
        "name": server["name"],
        "push_interval": push_interval,
        "sample_interval": _sample_interval(),
        "server_time": store.now(),
    }


def _push_interval() -> int:
    return store.push_interval()


def _sample_interval() -> float:
    return store.sample_interval()


@router.post("/api/agent/heartbeat")
def agent_heartbeat(
    body: HeartbeatIn,
    request: Request,
    authorization: Optional[str] = Header(default=None),
):
    server = _require_agent(authorization)
    server_id = int(server["id"])
    payload = body.model_dump()
    store.apply_heartbeat(dict(server), payload, _client_ip(request))

    interval = _push_interval()
    if int(server["push_interval"] or 0) != interval:
        store.set_server_push_interval(server_id, interval)

    return {
        "ok": True,
        "server_time": store.now(),
        "push_interval": interval,
        "sample_interval": _sample_interval(),
        "policies": store.policies_for_server(server_id),
        "commands": store.take_pending_commands(server_id),
    }


@router.post("/api/agent/command_result")
def agent_command_result(
    body: CommandResultIn,
    authorization: Optional[str] = Header(default=None),
):
    server = _require_agent(authorization)
    ok = store.finish_command(body.id, int(server["id"]), body.ok, body.output, body.error)
    if not ok:
        raise HTTPException(status_code=404, detail="دستور پیدا نشد.")
    return {"ok": True}


@router.get("/install.sh", response_class=PlainTextResponse)
def agent_install_script():
    path = AGENT_DIR / "install-agent.sh"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="فایل نصب ایجنت پیدا نشد.")
    return PlainTextResponse(
        path.read_text(encoding="utf-8"),
        media_type="text/x-shellscript; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@router.get("/agent.py", response_class=PlainTextResponse)
def agent_source():
    path = AGENT_DIR / "agent.py"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="فایل ایجنت پیدا نشد.")
    return PlainTextResponse(
        path.read_text(encoding="utf-8"),
        media_type="text/x-python; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )
