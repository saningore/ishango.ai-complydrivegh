from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.api.deps import get_db, require_module, require_super_admin
from complydrive.config import ALL_MODULES, ORG_ADMIN_MODULES
from complydrive.db.bootstrap import ensure_school
from complydrive.db.models import Invite, Membership, School, User
from complydrive.services.audit import log_event
from complydrive.services.billing import PLAN_PRICES_GHS, get_subscription, upsert_subscription
from complydrive.services.identity import (
    AuthContext,
    create_invite,
    invite_public_url,
    modules_from_storage,
    subscription_snapshot,
    upsert_membership,
)

router = APIRouter(tags=["admin"])


class CreateSchoolRequest(BaseModel):
    school_id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=255)
    plan: str = "starter"


class PatchSchoolRequest(BaseModel):
    name: str | None = None
    active: bool | None = None
    plan: str | None = None
    subscription_status: str | None = None


class InviteAdminRequest(BaseModel):
    email: str
    full_name_hint: str = ""


class InviteStaffRequest(BaseModel):
    email: str
    role: str = "staff"
    modules: list[str] = Field(default_factory=list)


class PatchMemberRequest(BaseModel):
    role: str | None = None
    modules: list[str] | None = None
    active: bool | None = None


@router.get("/admin/demo-accounts")
def demo_accounts(auth: AuthContext = Depends(require_super_admin)) -> dict:
    from complydrive.db.seed_tenants import DEMO_ORG_PASSWORD, list_demo_accounts

    return {
        "password": DEMO_ORG_PASSWORD,
        "accounts": list_demo_accounts(),
        "disclaimer": "Demo tenants only — not affiliated with named brands.",
    }


@router.get("/admin/schools")
def list_schools(auth: AuthContext = Depends(require_super_admin), session: Session = Depends(get_db)) -> dict:
    schools = list(session.scalars(select(School).order_by(School.created_at.desc())).all())
    items = []
    for s in schools:
        member_count = len(
            list(
                session.scalars(
                    select(Membership).where(Membership.school_id == s.id, Membership.active.is_(True))
                ).all()
            )
        )
        items.append(
            {
                "id": s.id,
                "name": s.name,
                "plan": s.plan,
                "active": s.active,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "subscription": subscription_snapshot(session, s.id),
                "member_count": member_count,
            }
        )
    return {"count": len(items), "items": items, "plans": PLAN_PRICES_GHS}


@router.post("/admin/schools")
def create_school(
    body: CreateSchoolRequest,
    auth: AuthContext = Depends(require_super_admin),
    session: Session = Depends(get_db),
) -> dict:
    school_id = body.school_id.strip().lower().replace(" ", "-")
    if session.get(School, school_id):
        raise HTTPException(status_code=409, detail="School already exists")
    if body.plan not in PLAN_PRICES_GHS:
        raise HTTPException(status_code=400, detail="Unknown plan")
    school = ensure_school(session, school_id=school_id, name=body.name.strip())
    upsert_subscription(session, school_id, plan=body.plan, status="trialing")
    school.plan = body.plan
    log_event(session, school_id=school_id, action="school_create", actor=auth.actor, detail=body.name)
    session.commit()
    return {"id": school.id, "name": school.name, "plan": school.plan, "active": school.active}


@router.patch("/admin/schools/{school_id}")
def patch_school(
    school_id: str,
    body: PatchSchoolRequest,
    auth: AuthContext = Depends(require_super_admin),
    session: Session = Depends(get_db),
) -> dict:
    school = session.get(School, school_id)
    if not school:
        raise HTTPException(status_code=404, detail="School not found")
    if body.name is not None:
        school.name = body.name.strip()
    if body.active is not None:
        school.active = body.active
    if body.plan is not None:
        if body.plan not in PLAN_PRICES_GHS:
            raise HTTPException(status_code=400, detail="Unknown plan")
        status = body.subscription_status or (get_subscription(session, school_id).status if get_subscription(session, school_id) else "trialing")
        upsert_subscription(session, school_id, plan=body.plan, status=status)
    elif body.subscription_status is not None:
        sub = get_subscription(session, school_id)
        plan = sub.plan if sub else school.plan
        upsert_subscription(session, school_id, plan=plan, status=body.subscription_status)
    log_event(session, school_id=school_id, action="school_patch", actor=auth.actor, detail=body.model_dump_json())
    session.commit()
    return {
        "id": school.id,
        "name": school.name,
        "plan": school.plan,
        "active": school.active,
        "subscription": subscription_snapshot(session, school_id),
    }


@router.post("/admin/schools/{school_id}/invite-admin")
def invite_org_admin(
    school_id: str,
    body: InviteAdminRequest,
    auth: AuthContext = Depends(require_super_admin),
    session: Session = Depends(get_db),
) -> dict:
    if not session.get(School, school_id):
        raise HTTPException(status_code=404, detail="School not found")
    invite, raw = create_invite(
        session,
        email=body.email,
        school_id=school_id,
        role="org_admin",
        modules=list(ORG_ADMIN_MODULES),
        invited_by=auth.actor,
    )
    log_event(
        session,
        school_id=school_id,
        action="invite_org_admin",
        actor=auth.actor,
        detail=body.email.strip().lower(),
    )
    session.commit()
    return {
        "email": invite.email,
        "role": invite.role,
        "expires_at": invite.expires_at.isoformat(),
        "invite_token": raw,
        "invite_url": invite_public_url(raw),
    }


@router.get("/schools/{school_id}/members")
def list_members(
    school_id: str,
    auth: AuthContext = Depends(require_module("team")),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.is_super_admin and auth.school_id != school_id:
        raise HTTPException(status_code=403, detail="Wrong school")
    rows = list(session.scalars(select(Membership).where(Membership.school_id == school_id)).all())
    items = []
    for m in rows:
        user = session.get(User, m.user_id)
        items.append(
            {
                "user_id": m.user_id,
                "email": user.email if user else None,
                "full_name": user.full_name if user else None,
                "role": m.role,
                "modules": list(ORG_ADMIN_MODULES) if m.role == "org_admin" else modules_from_storage(m.modules),
                "active": m.active,
            }
        )
    return {"count": len(items), "items": items, "all_modules": list(ALL_MODULES)}


@router.post("/schools/{school_id}/invites")
def invite_staff(
    school_id: str,
    body: InviteStaffRequest,
    auth: AuthContext = Depends(require_module("team", mutate=True)),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.is_super_admin and auth.school_id != school_id:
        raise HTTPException(status_code=403, detail="Wrong school")
    if not session.get(School, school_id):
        raise HTTPException(status_code=404, detail="School not found")
    role = body.role if body.role in {"org_admin", "staff"} else "staff"
    invite, raw = create_invite(
        session,
        email=body.email,
        school_id=school_id,
        role=role,
        modules=body.modules,
        invited_by=auth.actor,
    )
    log_event(session, school_id=school_id, action="invite_staff", actor=auth.actor, detail=invite.email)
    session.commit()
    return {
        "email": invite.email,
        "role": invite.role,
        "modules": modules_from_storage(invite.modules),
        "expires_at": invite.expires_at.isoformat(),
        "invite_token": raw,
        "invite_url": invite_public_url(raw),
    }


@router.patch("/schools/{school_id}/members/{user_id}")
def patch_member(
    school_id: str,
    user_id: int,
    body: PatchMemberRequest,
    auth: AuthContext = Depends(require_module("team", mutate=True)),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.is_super_admin and auth.school_id != school_id:
        raise HTTPException(status_code=403, detail="Wrong school")
    m = session.scalar(
        select(Membership).where(Membership.school_id == school_id, Membership.user_id == user_id)
    )
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    role = body.role if body.role is not None else m.role
    modules = body.modules if body.modules is not None else modules_from_storage(m.modules)
    active = m.active if body.active is None else body.active
    m = upsert_membership(
        session,
        user_id=user_id,
        school_id=school_id,
        role=role,
        modules=modules,
        active=active,
    )
    log_event(
        session,
        school_id=school_id,
        action="member_patch",
        actor=auth.actor,
        entity_type="user",
        entity_id=str(user_id),
    )
    session.commit()
    return {
        "user_id": m.user_id,
        "role": m.role,
        "modules": modules_from_storage(m.modules) if m.role == "staff" else list(ORG_ADMIN_MODULES),
        "active": m.active,
    }


@router.delete("/schools/{school_id}/members/{user_id}")
def deactivate_member(
    school_id: str,
    user_id: int,
    auth: AuthContext = Depends(require_module("team", mutate=True)),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.is_super_admin and auth.school_id != school_id:
        raise HTTPException(status_code=403, detail="Wrong school")
    m = session.scalar(
        select(Membership).where(Membership.school_id == school_id, Membership.user_id == user_id)
    )
    if not m:
        raise HTTPException(status_code=404, detail="Membership not found")
    m.active = False
    log_event(
        session,
        school_id=school_id,
        action="member_deactivate",
        actor=auth.actor,
        entity_type="user",
        entity_id=str(user_id),
    )
    session.commit()
    return {"ok": True}


@router.get("/schools/{school_id}/invites")
def list_invites(
    school_id: str,
    auth: AuthContext = Depends(require_module("team")),
    session: Session = Depends(get_db),
) -> dict:
    if not auth.is_super_admin and auth.school_id != school_id:
        raise HTTPException(status_code=403, detail="Wrong school")
    rows = list(
        session.scalars(
            select(Invite).where(Invite.school_id == school_id).order_by(Invite.created_at.desc())
        ).all()
    )
    return {
        "count": len(rows),
        "items": [
            {
                "email": i.email,
                "role": i.role,
                "modules": modules_from_storage(i.modules),
                "expires_at": i.expires_at.isoformat(),
                "accepted_at": i.accepted_at.isoformat() if i.accepted_at else None,
                "invited_by": i.invited_by,
            }
            for i in rows
        ],
    }
