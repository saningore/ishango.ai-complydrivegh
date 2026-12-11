from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.config import (
    ALL_MODULES,
    DEFAULT_SCHOOL_ID,
    INVITE_DAYS,
    ORG_ADMIN_MODULES,
    SESSION_COOKIE,
    SESSION_DAYS,
    SUPER_EMAIL,
    SUPER_NAME,
    SUPER_PASSWORD,
)
from complydrive.db.models import AuthSession, Invite, Membership, School, Subscription, User
from complydrive.services.billing import get_subscription
from complydrive.utils.time import utc_now

__all__ = ["SESSION_COOKIE", "AuthContext"]


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_password(password: str, *, salt: str | None = None) -> str:
    salt_bytes = bytes.fromhex(salt) if salt else secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt_bytes.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_hex, digest_hex = stored.split("$", 2)
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    check = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
    return hmac.compare_digest(check.hex(), digest_hex)


def normalize_modules(modules: list[str] | str | None, *, role: str = "staff") -> list[str]:
    if role == "org_admin":
        return list(ORG_ADMIN_MODULES)
    if modules is None:
        return []
    if isinstance(modules, str):
        raw = [m.strip() for m in modules.replace(";", ",").split(",") if m.strip()]
    else:
        raw = [str(m).strip() for m in modules if str(m).strip()]
    allowed = set(ALL_MODULES)
    seen: list[str] = []
    for m in raw:
        if m in allowed and m not in seen:
            seen.append(m)
    return seen


def modules_to_storage(modules: list[str]) -> str:
    return ",".join(modules)


def modules_from_storage(raw: str | None) -> list[str]:
    return normalize_modules(raw or "", role="staff")


@dataclass
class AuthContext:
    school_id: str
    actor: str = "system"
    user: User | None = None
    is_super_admin: bool = False
    role: str | None = None
    modules: list[str] = field(default_factory=list)
    via: str = "anonymous"  # session | api_key | disabled

    def has_module(self, module: str) -> bool:
        if self.is_super_admin:
            return True
        if self.role == "org_admin":
            return True
        return module in self.modules

    def require_module(self, module: str) -> None:
        if not self.has_module(module):
            raise PermissionError(f"Missing module permission: {module}")


def ensure_super_admin(session: Session) -> User:
    user = session.scalar(select(User).where(User.email == SUPER_EMAIL))
    if user:
        user.is_super_admin = True
        user.active = True
        if not user.password_hash:
            user.password_hash = hash_password(SUPER_PASSWORD)
        session.flush()
        _ensure_demo_membership(session, user)
        return user

    user = User(
        email=SUPER_EMAIL,
        full_name=SUPER_NAME,
        password_hash=hash_password(SUPER_PASSWORD),
        is_super_admin=True,
        active=True,
    )
    session.add(user)
    session.flush()
    _ensure_demo_membership(session, user)
    return user


def _ensure_demo_membership(session: Session, user: User) -> None:
    """Attach super admin to default school as org_admin for quick local demos."""
    school = session.get(School, DEFAULT_SCHOOL_ID)
    if not school:
        return
    existing = session.scalar(
        select(Membership).where(Membership.user_id == user.id, Membership.school_id == DEFAULT_SCHOOL_ID)
    )
    if existing:
        existing.role = "org_admin"
        existing.modules = modules_to_storage(list(ORG_ADMIN_MODULES))
        existing.active = True
        return
    session.add(
        Membership(
            user_id=user.id,
            school_id=DEFAULT_SCHOOL_ID,
            role="org_admin",
            modules=modules_to_storage(list(ORG_ADMIN_MODULES)),
            active=True,
        )
    )


def get_user_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.strip().lower()))


def authenticate_user(session: Session, email: str, password: str) -> User | None:
    user = get_user_by_email(session, email)
    if not user or not user.active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def create_session(session: Session, user: User) -> str:
    raw = secrets.token_urlsafe(32)
    session.add(
        AuthSession(
            token_hash=_hash_token(raw),
            user_id=user.id,
            expires_at=utc_now() + timedelta(days=SESSION_DAYS),
        )
    )
    session.flush()
    return raw


def revoke_session(session: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    row = session.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(raw_token)))
    if row:
        session.delete(row)
        session.flush()


def user_from_session_token(session: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    row = session.scalar(select(AuthSession).where(AuthSession.token_hash == _hash_token(raw_token)))
    if not row or row.expires_at < utc_now():
        if row:
            session.delete(row)
            session.flush()
        return None
    user = session.get(User, row.user_id)
    if not user or not user.active:
        return None
    return user


def list_memberships(session: Session, user_id: int) -> list[Membership]:
    return list(
        session.scalars(
            select(Membership).where(Membership.user_id == user_id, Membership.active.is_(True))
        ).all()
    )


def get_membership(session: Session, user_id: int, school_id: str) -> Membership | None:
    return session.scalar(
        select(Membership).where(
            Membership.user_id == user_id,
            Membership.school_id == school_id,
            Membership.active.is_(True),
        )
    )


def school_allows_mutations(session: Session, school_id: str) -> bool:
    school = session.get(School, school_id)
    if not school or not school.active:
        return False
    sub = get_subscription(session, school_id)
    if not sub:
        return True
    return sub.status in {"active", "trialing"}


def create_invite(
    session: Session,
    *,
    email: str,
    school_id: str | None,
    role: str,
    modules: list[str] | None,
    invited_by: str,
) -> tuple[Invite, str]:
    email_n = email.strip().lower()
    role_n = role if role in {"org_admin", "staff"} else "staff"
    mods = normalize_modules(modules, role=role_n)
    raw = secrets.token_urlsafe(24)
    invite = Invite(
        token_hash=_hash_token(raw),
        email=email_n,
        school_id=school_id,
        role=role_n,
        modules=modules_to_storage(mods),
        invited_by=invited_by,
        expires_at=utc_now() + timedelta(days=INVITE_DAYS),
    )
    session.add(invite)
    session.flush()
    return invite, raw


def accept_invite(
    session: Session,
    *,
    raw_token: str,
    password: str,
    full_name: str,
) -> User:
    invite = session.scalar(select(Invite).where(Invite.token_hash == _hash_token(raw_token)))
    if not invite or invite.accepted_at is not None:
        raise ValueError("Invalid or already used invite")
    if invite.expires_at < utc_now():
        raise ValueError("Invite has expired")
    if not invite.school_id:
        raise ValueError("Invite is missing school")
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters")

    user = get_user_by_email(session, invite.email)
    if not user:
        user = User(
            email=invite.email,
            full_name=full_name.strip() or invite.email.split("@")[0],
            password_hash=hash_password(password),
            is_super_admin=False,
            active=True,
        )
        session.add(user)
        session.flush()
    else:
        user.password_hash = hash_password(password)
        user.full_name = full_name.strip() or user.full_name
        user.active = True

    membership = get_membership(session, user.id, invite.school_id)
    mods = modules_from_storage(invite.modules) if invite.role == "staff" else list(ORG_ADMIN_MODULES)
    if membership:
        membership.role = invite.role
        membership.modules = modules_to_storage(mods)
        membership.active = True
    else:
        session.add(
            Membership(
                user_id=user.id,
                school_id=invite.school_id,
                role=invite.role,
                modules=modules_to_storage(mods),
                active=True,
            )
        )
    invite.accepted_at = utc_now()
    session.flush()
    return user


def upsert_membership(
    session: Session,
    *,
    user_id: int,
    school_id: str,
    role: str,
    modules: list[str] | None,
    active: bool = True,
) -> Membership:
    role_n = role if role in {"org_admin", "staff"} else "staff"
    mods = normalize_modules(modules, role=role_n)
    row = session.scalar(
        select(Membership).where(Membership.user_id == user_id, Membership.school_id == school_id)
    )
    if row:
        row.role = role_n
        row.modules = modules_to_storage(mods)
        row.active = active
        session.flush()
        return row
    row = Membership(
        user_id=user_id,
        school_id=school_id,
        role=role_n,
        modules=modules_to_storage(mods),
        active=active,
    )
    session.add(row)
    session.flush()
    return row


def uses_default_super_password(user: User) -> bool:
    return bool(user.is_super_admin and verify_password(SUPER_PASSWORD, user.password_hash))


def change_password(session: Session, user: User, *, current: str, new_password: str) -> None:
    if not verify_password(current, user.password_hash):
        raise ValueError("Current password is incorrect")
    if not new_password or len(new_password) < 8:
        raise ValueError("New password must be at least 8 characters")
    if current == new_password:
        raise ValueError("New password must differ from the current password")
    user.password_hash = hash_password(new_password)
    session.flush()


def me_payload(session: Session, user: User) -> dict:
    memberships = list_memberships(session, user.id)
    schools = []
    for m in memberships:
        school = session.get(School, m.school_id)
        schools.append(
            {
                "school_id": m.school_id,
                "school_name": school.name if school else m.school_id,
                "role": m.role,
                "modules": modules_from_storage(m.modules)
                if m.role == "staff"
                else list(ORG_ADMIN_MODULES),
            }
        )
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "is_super_admin": user.is_super_admin,
        "schools": schools,
        "must_change_password": uses_default_super_password(user),
    }


def subscription_snapshot(session: Session, school_id: str) -> dict | None:
    sub: Subscription | None = get_subscription(session, school_id)
    if not sub:
        return None
    return {
        "plan": sub.plan,
        "status": sub.status,
        "amount_ghs": sub.amount_ghs,
        "provider": sub.provider,
    }


def invite_public_url(raw_token: str, base: str = "") -> str:
    path = f"/accept-invite?token={raw_token}"
    return f"{base.rstrip('/')}{path}" if base else path


def dump_modules(modules: list[str]) -> str:
    return json.dumps(modules)
