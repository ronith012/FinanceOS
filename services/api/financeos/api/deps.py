"""Auth and per-app-state dependencies (06-security-testing.md: loopback-only,
ephemeral per-launch token, never in URL/logs)."""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request

from ..config import Settings


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def verify_token(
    request: Request,
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    if authorization is None or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer session token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != settings.session_token:
        raise HTTPException(status_code=401, detail="invalid session token")
