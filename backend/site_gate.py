"""Site-wide HTTP Basic Auth gate.

Blocks every /api/* call (except the gate's own endpoints) until the visitor
proves knowledge of a shared site password via browser-native Basic Auth.

On success a signed HttpOnly cookie is issued so subsequent /api/* calls pass
without re-prompting.
"""
from __future__ import annotations

import base64
import binascii
import hmac
import hashlib
import os
import time
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware


COOKIE_NAME = "hm_site_gate"
COOKIE_MAX_AGE = 7 * 24 * 3600  # 7 days
REALM = "HARDIK MEDITECH"

# Paths that are always reachable without a valid gate cookie / basic auth.
BYPASS_PATHS = {
    "/api/gate/enter",
    "/api/gate/status",
    "/api/gate/logout",
}


def _cfg_user() -> str:
    return os.environ.get("SITE_ACCESS_USER", "hardik").strip()


def _cfg_password() -> str:
    return os.environ.get("SITE_ACCESS_PASSWORD", "").strip()


def _cfg_secret() -> str:
    # Fall back to JWT_SECRET so we don't require yet another env var to be set.
    return (os.environ.get("SITE_GATE_SECRET")
            or os.environ.get("JWT_SECRET")
            or "hm-gate-secret").strip()


def gate_enabled() -> bool:
    return bool(_cfg_password())


def _sign(payload: str) -> str:
    mac = hmac.new(_cfg_secret().encode(), payload.encode(), hashlib.sha256).hexdigest()
    return mac


def _make_cookie_value() -> str:
    ts = str(int(time.time()))
    return f"{ts}.{_sign(ts)}"


def _cookie_is_valid(value: Optional[str]) -> bool:
    if not value or "." not in value:
        return False
    ts_str, sig = value.split(".", 1)
    if not ts_str.isdigit():
        return False
    if not hmac.compare_digest(sig, _sign(ts_str)):
        return False
    return (int(time.time()) - int(ts_str)) <= COOKIE_MAX_AGE


def _basic_auth_ok(header_value: Optional[str]) -> bool:
    if not header_value or not header_value.lower().startswith("basic "):
        return False
    try:
        raw = base64.b64decode(header_value.split(" ", 1)[1]).decode("utf-8", errors="ignore")
    except (binascii.Error, ValueError):
        return False
    if ":" not in raw:
        return False
    user, pwd = raw.split(":", 1)
    exp_user = _cfg_user()
    exp_pwd = _cfg_password()
    if not exp_pwd:
        return False
    return hmac.compare_digest(user, exp_user) and hmac.compare_digest(pwd, exp_pwd)


def _safe_next(request: Request, raw: Optional[str]) -> str:
    """Only allow same-origin relative paths as redirect target."""
    if not raw:
        return "/"
    if raw.startswith("/") and not raw.startswith("//"):
        return raw
    return "/"


class SiteGateMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not gate_enabled():
            return await call_next(request)

        path = request.url.path
        # Only gate the API surface — frontend static assets are served by CRA on :3000.
        if not path.startswith("/api/"):
            return await call_next(request)
        if path in BYPASS_PATHS:
            return await call_next(request)

        cookie_val = request.cookies.get(COOKIE_NAME)
        if _cookie_is_valid(cookie_val):
            return await call_next(request)
        if _basic_auth_ok(request.headers.get("authorization")):
            return await call_next(request)

        return JSONResponse(
            status_code=401,
            content={"detail": "Site access required. Please enter the site password."},
            headers={"X-Site-Gate": "required"},
        )


router = APIRouter(prefix="/gate", tags=["gate"])


@router.get("/status")
async def gate_status(request: Request):
    if not gate_enabled():
        return {"passed": True, "enabled": False}
    cookie_val = request.cookies.get(COOKIE_NAME)
    return {"passed": _cookie_is_valid(cookie_val), "enabled": True}


@router.get("/enter")
async def gate_enter(request: Request, next: Optional[str] = "/"):
    """Trigger the browser-native Basic Auth popup and set the gate cookie on success."""
    if not gate_enabled():
        return RedirectResponse(url=_safe_next(request, next), status_code=302)

    dest = _safe_next(request, next)

    if _basic_auth_ok(request.headers.get("authorization")):
        resp = RedirectResponse(url=dest, status_code=302)
        resp.set_cookie(
            key=COOKIE_NAME,
            value=_make_cookie_value(),
            max_age=COOKIE_MAX_AGE,
            httponly=True,
            secure=True,
            samesite="lax",
            path="/",
        )
        return resp

    # No / bad Basic Auth → send 401 with WWW-Authenticate so the browser shows its native popup.
    body = (
        "<!doctype html><html><body style='font-family:system-ui;padding:2rem;color:#334155'>"
        "<h3>HARDIK MEDITECH — Access Restricted</h3>"
        "<p>This site is private. Enter the access password in the browser prompt.</p>"
        f"<p><a href='/api/gate/enter?next={quote(dest)}'>Retry</a></p>"
        "</body></html>"
    )
    return HTMLResponse(
        content=body,
        status_code=401,
        headers={"WWW-Authenticate": f'Basic realm="{REALM}"'},
    )


@router.post("/logout")
async def gate_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp
