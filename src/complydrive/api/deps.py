from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from complydrive.config import AUTH_DISABLED, DEFAULT_SCHOOL_ID, ORG_ADMIN_MODULES, SESSION_COOKIE
from complydrive.db.session import get_session_factory
from complydrive.services.auth import verify_request_api_key
from complydrive.services.identity import (
    AuthContext,
    get_membership,
    list_memberships,
    modules_from_storage,
    school_allows_mutations,
    user_from_session_token,
)


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def _resolve_school_for_user(session: Session, user, requested: str | None) -> tuple[str, str | None, list[str]]:
    memberships = list_memberships(session, user.id)
    if user.is_super_admin:
        school_id = requested or (memberships[0].school_id if memberships else DEFAULT_SCHOOL_ID)
        return school_id, "super_admin", list(ORG_ADMIN_MODULES)

    if not memberships:
        raise HTTPException(status_code=403, detail="No school membership")

    if requested:
        m = get_membership(session, user.id, requested)
        if not m:
            raise HTTPException(status_code=403, detail="No access to this school")
        mods = list(ORG_ADMIN_MODULES) if m.role == "org_admin" else modules_from_storage(m.modules)
        return requested, m.role, mods

    m = memberships[0]
    mods = list(ORG_ADMIN_MODULES) if m.role == "org_admin" else modules_from_storage(m.modules)
    return m.school_id, m.role, mods


def resolve_auth(
    request: Request,
    session: Session = Depends(get_db),
    x_school_id: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None),
) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE)
    user = user_from_session_token(session, token)
    if user:
        school_id, role, modules = _resolve_school_for_user(session, user, x_school_id)
        return AuthContext(
            school_id=school_id,
            actor=user.email,
            user=user,
            is_super_admin=bool(user.is_super_admin),
            role=role,
            modules=modules,
            via="session",
        )

    school_id = x_school_id or DEFAULT_SCHOOL_ID
    if verify_request_api_key(session, school_id, x_api_key):
        # API-key or auth-disabled path (machine / legacy tests)
        via = "disabled" if AUTH_DISABLED and not x_api_key else "api_key"
        return AuthContext(
            school_id=school_id,
            actor="api-key" if via == "api_key" else "system",
            user=None,
            is_super_admin=False,
            role="org_admin",
            modules=list(ORG_ADMIN_MODULES),
            via=via,
        )

    raise HTTPException(status_code=401, detail="Authentication required")


def require_api_key(
    auth: AuthContext = Depends(resolve_auth),
) -> str:
    """Backward-compatible school_id dependency used by existing routes."""
    return auth.school_id


def require_module(module: str, *, mutate: bool = False):
    def _dep(auth: AuthContext = Depends(resolve_auth), session: Session = Depends(get_db)) -> AuthContext:
        try:
            auth.require_module(module)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if mutate and not auth.is_super_admin and not school_allows_mutations(session, auth.school_id):
            raise HTTPException(status_code=403, detail="School subscription inactive")
        return auth

    return _dep


def require_super_admin(auth: AuthContext = Depends(resolve_auth)) -> AuthContext:
    if not auth.is_super_admin:
        raise HTTPException(status_code=403, detail="Super admin required")
    return auth


def optional_session_user(request: Request, session: Session = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    return user_from_session_token(session, token)


def with_school(auth: AuthContext, school_id: str) -> AuthContext:
    return replace(auth, school_id=school_id)
