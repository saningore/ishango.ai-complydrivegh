from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from complydrive.api.deps import get_db, resolve_auth
from complydrive.config import COOKIE_SAMESITE, COOKIE_SECURE, SESSION_COOKIE, SESSION_DAYS
from complydrive.services.audit import log_event
from complydrive.services.identity import (
    AuthContext,
    accept_invite,
    authenticate_user,
    change_password,
    create_session,
    me_payload,
    revoke_session,
)
from complydrive.services.security import client_ip, login_limiter

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class AcceptInviteRequest(BaseModel):
    token: str
    password: str = Field(min_length=8)
    full_name: str = ""


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


def _set_session_cookie(response: Response, raw: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,  # type: ignore[arg-type]
        max_age=SESSION_DAYS * 24 * 3600,
        path="/",
    )


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, session: Session = Depends(get_db)) -> dict:
    ip = client_ip(dict(request.headers), fallback=request.client.host if request.client else "unknown")
    if not login_limiter.allow(f"login:{ip}"):
        raise HTTPException(status_code=429, detail="Too many login attempts. Try again shortly.")
    user = authenticate_user(session, body.email, body.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    raw = create_session(session, user)
    log_event(session, school_id="platform", action="login", actor=user.email)
    session.commit()
    login_limiter.reset(f"login:{ip}")
    _set_session_cookie(response, raw)
    return me_payload(session, user)


@router.post("/logout")
def logout(request: Request, response: Response, session: Session = Depends(get_db)) -> dict:
    raw = request.cookies.get(SESSION_COOKIE)
    revoke_session(session, raw)
    session.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(auth: AuthContext = Depends(resolve_auth), session: Session = Depends(get_db)) -> dict:
    if auth.user:
        return {**me_payload(session, auth.user), "via": auth.via}
    return {
        "id": None,
        "email": auth.actor,
        "full_name": auth.actor,
        "is_super_admin": auth.is_super_admin,
        "schools": [
            {
                "school_id": auth.school_id,
                "school_name": auth.school_id,
                "role": auth.role,
                "modules": auth.modules,
            }
        ],
        "via": auth.via,
        "must_change_password": False,
    }


@router.post("/change-password")
def change_password_route(
    body: ChangePasswordRequest,
    auth: AuthContext = Depends(resolve_auth),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.user:
        raise HTTPException(status_code=401, detail="Session login required")
    try:
        change_password(
            session,
            auth.user,
            current=body.current_password,
            new_password=body.new_password,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log_event(session, school_id="platform", action="change_password", actor=auth.user.email)
    session.commit()
    return {"ok": True}


@router.post("/accept-invite")
def accept_invite_route(
    body: AcceptInviteRequest,
    response: Response,
    session: Session = Depends(get_db),
) -> dict:
    try:
        user = accept_invite(
            session,
            raw_token=body.token,
            password=body.password,
            full_name=body.full_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raw = create_session(session, user)
    log_event(session, school_id="platform", action="accept_invite", actor=user.email)
    session.commit()
    _set_session_cookie(response, raw)
    return me_payload(session, user)
