from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from complydrive.db.models import School, Subscription
from complydrive.utils.time import utc_now

PLAN_PRICES_GHS = {
    "starter": 150.0,
    "growth": 250.0,
    "fleet": 450.0,
}


def get_subscription(session: Session, school_id: str) -> Subscription | None:
    return session.scalar(select(Subscription).where(Subscription.school_id == school_id))


def upsert_subscription(
    session: Session,
    school_id: str,
    plan: str = "starter",
    status: str = "trialing",
) -> Subscription:
    if plan not in PLAN_PRICES_GHS:
        raise ValueError(f"Unknown plan: {plan}")
    school = session.get(School, school_id)
    if not school:
        raise ValueError(f"Unknown school: {school_id}")
    sub = get_subscription(session, school_id)
    if not sub:
        sub = Subscription(
            school_id=school_id,
            plan=plan,
            amount_ghs=PLAN_PRICES_GHS[plan],
            status=status,
            provider="paystack_stub",
        )
        session.add(sub)
    else:
        sub.plan = plan
        sub.amount_ghs = PLAN_PRICES_GHS[plan]
        sub.status = status
        sub.updated_at = utc_now()
    school.plan = plan
    session.flush()
    return sub


def start_checkout(session: Session, school_id: str, plan: str = "growth") -> dict:
    """Open a Paystack checkout when PAYSTACK_SECRET_KEY is set. Otherwise charge nothing."""
    import os

    import httpx

    sub = upsert_subscription(session, school_id, plan=plan, status="pending_payment")
    secret = os.environ.get("PAYSTACK_SECRET_KEY", "").strip()
    if not secret:
        sub.status = "unconfigured"
        session.flush()
        return {
            "provider": "paystack",
            "configured": False,
            "school_id": school_id,
            "plan": sub.plan,
            "amount_ghs": sub.amount_ghs,
            "checkout_url": None,
            "status": sub.status,
            "message": (
                "Paystack is not configured. Set PAYSTACK_SECRET_KEY before charging a school. "
                "No charge was created."
            ),
        }
    email = os.environ.get("COMPLYDRIVE_BILLING_EMAIL", f"billing+{school_id}@complydrive.local")
    response = httpx.post(
        "https://api.paystack.co/transaction/initialize",
        headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
        json={
            "email": email,
            "amount": int(round(sub.amount_ghs * 100)),
            "currency": "GHS",
            "metadata": {"school_id": school_id, "plan": sub.plan},
        },
        timeout=15,
    )
    if response.status_code >= 400:
        sub.status = "payment_failed"
        session.flush()
        return {
            "provider": "paystack",
            "configured": True,
            "school_id": school_id,
            "plan": sub.plan,
            "amount_ghs": sub.amount_ghs,
            "checkout_url": None,
            "status": sub.status,
            "message": response.text[:300],
        }
    data = (response.json() or {}).get("data") or {}
    sub.provider = "paystack"
    sub.status = "pending_payment"
    session.flush()
    return {
        "provider": "paystack",
        "configured": True,
        "school_id": school_id,
        "plan": sub.plan,
        "amount_ghs": sub.amount_ghs,
        "checkout_url": data.get("authorization_url"),
        "status": sub.status,
        "message": "Paystack checkout created.",
    }


def create_checkout_stub(session: Session, school_id: str, plan: str = "growth") -> dict:
    """Phase 5 billing stub — returns Paystack-like checkout payload without calling Paystack."""
    sub = upsert_subscription(session, school_id, plan=plan, status="pending_payment")
    return {
        "provider": "paystack_stub",
        "school_id": school_id,
        "plan": sub.plan,
        "amount_ghs": sub.amount_ghs,
        "checkout_url": f"https://checkout.paystack.stub/complydrive/{school_id}/{plan}",
        "status": sub.status,
    }
