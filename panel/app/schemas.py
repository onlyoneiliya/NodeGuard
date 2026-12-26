"""Pydantic request models for the panel HTTP API."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# --- agent side ----------------------------------------------------------- #


class RegisterIn(BaseModel):
    token: str
    agent_version: str = ""
    hostname: str = ""
    os: str = ""
    kernel: str = ""
    arch: str = ""
    local_ip: str = ""


class HeartbeatIn(BaseModel):
    agent_version: str = ""
    hostname: str = ""
    os: str = ""
    kernel: str = ""
    arch: str = ""
    local_ip: str = ""
    discovery_ok: bool = True
    server: dict[str, Any] = Field(default_factory=dict)
    nodes: list[dict[str, Any]] = Field(default_factory=list)


class CommandResultIn(BaseModel):
    id: int
    ok: bool
    output: str = ""
    error: str = ""


# --- admin side ----------------------------------------------------------- #


class LoginIn(BaseModel):
    # Password-only login: ``username`` is optional and kept for API compatibility.
    password: str
    username: Optional[str] = None


class SetupIn(BaseModel):
    token: str
    password: str
    # Optional: when omitted the first admin account is created as "admin".
    username: Optional[str] = None


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class ServerCreateIn(BaseModel):
    name: str
    notes: str = ""
    insecure: bool = False


class ServerUpdateIn(BaseModel):
    name: Optional[str] = None
    notes: Optional[str] = None


class EnrollTokenIn(BaseModel):
    insecure: bool = False


class CommandIn(BaseModel):
    kind: str
    payload: dict[str, Any] = Field(default_factory=dict)


class NodeUpdateIn(BaseModel):
    alias: Optional[str] = None
    limit_bytes: Optional[int] = None
    expires_at: Optional[int] = None
    enforce: Optional[bool] = None


class NodeActionIn(BaseModel):
    action: str


class NodeLogsIn(BaseModel):
    lines: int = 120


class SettingsIn(BaseModel):
    public_url: Optional[str] = None
    retention_days: Optional[int] = None
    push_interval: Optional[int] = None
    sample_interval: Optional[float] = None
