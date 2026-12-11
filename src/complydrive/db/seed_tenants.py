from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from complydrive.config import DEFAULT_SCHOOL_ID, ORG_ADMIN_MODULES
from complydrive.db.bootstrap import ensure_school, seed_from_csv
from complydrive.db.models import Driver, Membership, School, User, Vehicle
from complydrive.services.billing import upsert_subscription
from complydrive.services.identity import hash_password, modules_to_storage

# Realistic Ghana driving-school demo tenants (not affiliated; sample data only).
DEMO_TENANTS: list[dict] = [
    {
        "id": "mst-driving-accra",
        "name": "MST Driving School",
        "plan": "fleet",
        "status": "active",
        "admin_email": "admin@mstdriving.gh",
        "admin_name": "Efua Mensah",
        "staff_email": "ops@mstdriving.gh",
        "staff_name": "Kofi Asante",
        "staff_modules": ["drivers", "vehicles", "renewals", "reminders"],
        "drivers": [
            ("mst-d01", "Nana Adjei", "233244100101", "B", "2026-06-12"),
            ("mst-d02", "Akosua Frimpong", "233200200202", "B", "2026-11-30"),
            ("mst-d03", "Emmanuel Tetteh", "233501300303", "C", "2025-12-05"),
            ("mst-d04", "Ama Darko", "233244400404", "B", "2027-02-18"),
            ("mst-d05", "Yaw Oppong", "233555500505", "B", "2026-09-22"),
            ("mst-d06", "Grace Amoah", "233209600606", "B", "2026-04-01"),
        ],
        "vehicles": [
            ("mst-v01", "GR-2145-22", "Sedan", "2026-08-10", "2026-12-01"),
            ("mst-v02", "GR-3388-23", "Hatchback", "2026-11-20", "2027-01-15"),
            ("mst-v03", "GR-5521-21", "SUV", "2025-11-02", "2026-10-18"),
            ("mst-v04", "GR-7710-24", "Sedan", "2027-03-01", "2027-03-01"),
        ],
    },
    {
        "id": "allied-motors-kumasi",
        "name": "Allied Motors Driving School",
        "plan": "growth",
        "status": "active",
        "admin_email": "admin@alliedmotors.gh",
        "admin_name": "Kwaku Boateng",
        "staff_email": "fleet@alliedmotors.gh",
        "staff_name": "Abena Sarpong",
        "staff_modules": ["drivers", "vehicles", "renewals"],
        "drivers": [
            ("all-d01", "Ibrahim Fuseini", "233244700701", "B", "2026-07-19"),
            ("all-d02", "Patricia Owusu", "233201800802", "B", "2026-12-08"),
            ("all-d03", "Samuel Osei", "233555900903", "C", "2026-01-14"),
            ("all-d04", "Rita Adomako", "233209010104", "B", "2027-04-22"),
        ],
        "vehicles": [
            ("all-v01", "AS-1022-22", "Sedan", "2026-09-05", "2026-11-28"),
            ("all-v02", "AS-4481-23", "SUV", "2026-05-16", "2026-06-01"),
            ("all-v03", "AS-9003-20", "Sedan", "2025-10-20", "2026-09-09"),
        ],
    },
    {
        "id": "prestige-drive-tema",
        "name": "Prestige Drive Academy",
        "plan": "growth",
        "status": "trialing",
        "admin_email": "admin@prestigedrive.gh",
        "admin_name": "Linda Quartey",
        "staff_email": "desk@prestigedrive.gh",
        "staff_name": "Daniel Lamptey",
        "staff_modules": ["drivers", "renewals", "assistant"],
        "drivers": [
            ("pre-d01", "Josephine Addo", "233244111211", "B", "2026-10-03"),
            ("pre-d02", "Michael Nkrumah", "233200222312", "B", "2027-01-27"),
            ("pre-d03", "Esi Baidoo", "233501333413", "B", "2025-11-18"),
        ],
        "vehicles": [
            ("pre-v01", "GT-2210-23", "Sedan", "2026-12-12", "2027-02-02"),
            ("pre-v02", "GT-8844-22", "Hatchback", "2026-03-08", "2026-04-30"),
        ],
    },
    {
        "id": "highway-academy-takoradi",
        "name": "Highway Academy",
        "plan": "starter",
        "status": "active",
        "admin_email": "admin@highwayacademy.gh",
        "admin_name": "Francis Cobbinah",
        "staff_email": "office@highwayacademy.gh",
        "staff_name": "Mavis Essuman",
        "staff_modules": ["drivers", "vehicles", "reminders"],
        "drivers": [
            ("hwy-d01", "Eric Mensah", "233244555615", "B", "2026-08-28"),
            ("hwy-d02", "Comfort Appiah", "233200666716", "B", "2026-11-11"),
            ("hwy-d03", "Prince Afful", "233555777817", "C", "2026-02-09"),
            ("hwy-d04", "Deborah Eshun", "233209888918", "B", "2027-05-05"),
            ("hwy-d05", "Isaac Blay", "233244999019", "B", "2025-12-20"),
        ],
        "vehicles": [
            ("hwy-v01", "WR-3301-21", "Sedan", "2026-07-07", "2026-10-10"),
            ("hwy-v02", "WR-6612-23", "SUV", "2026-12-25", "2027-01-01"),
            ("hwy-v03", "WR-1190-20", "Sedan", "2025-11-15", "2026-08-08"),
        ],
    },
]

DEMO_ORG_PASSWORD = "SchoolAdmin1!"


def _parse(d: str) -> date:
    y, m, day = (int(x) for x in d.split("-"))
    return date(y, m, day)


def _ensure_user(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    school_id: str,
    role: str,
    modules: list[str],
) -> User:
    email_n = email.strip().lower()
    user = session.scalar(select(User).where(User.email == email_n))
    if not user:
        user = User(
            email=email_n,
            full_name=full_name,
            password_hash=hash_password(password),
            is_super_admin=False,
            active=True,
        )
        session.add(user)
        session.flush()
    else:
        user.full_name = full_name
        user.active = True

    membership = session.scalar(
        select(Membership).where(Membership.user_id == user.id, Membership.school_id == school_id)
    )
    mods = list(ORG_ADMIN_MODULES) if role == "org_admin" else modules
    if membership:
        membership.role = role
        membership.modules = modules_to_storage(mods)
        membership.active = True
    else:
        session.add(
            Membership(
                user_id=user.id,
                school_id=school_id,
                role=role,
                modules=modules_to_storage(mods),
                active=True,
            )
        )
    session.flush()
    return user


def _seed_fleet(session: Session, tenant: dict) -> dict[str, int]:
    school_id = tenant["id"]
    existing = session.scalar(select(Driver).where(Driver.school_id == school_id).limit(1))
    if existing:
        drivers = int(
            session.scalar(select(func.count()).select_from(Driver).where(Driver.school_id == school_id)) or 0
        )
        vehicles = int(
            session.scalar(select(func.count()).select_from(Vehicle).where(Vehicle.school_id == school_id)) or 0
        )
        return {"drivers": drivers, "vehicles": vehicles, "skipped": 1}

    for driver_id, name, phone, klass, expiry in tenant["drivers"]:
        session.add(
            Driver(
                school_id=school_id,
                driver_id=driver_id,
                full_name=name,
                phone=phone,
                licence_class=klass,
                licence_expiry=_parse(expiry),
            )
        )
    for vehicle_id, plate, vtype, rw, ins in tenant["vehicles"]:
        session.add(
            Vehicle(
                school_id=school_id,
                vehicle_id=vehicle_id,
                plate_number=plate,
                vehicle_type=vtype,
                roadworthy_expiry=_parse(rw),
                insurance_expiry=_parse(ins),
            )
        )
    session.flush()
    return {
        "drivers": len(tenant["drivers"]),
        "vehicles": len(tenant["vehicles"]),
        "skipped": 0,
    }


def seed_demo_tenants(session: Session, *, password: str = DEMO_ORG_PASSWORD) -> dict:
    """Provision MST + peer schools with fleet rows and org/staff logins."""
    # Polish default demo school display name
    default = session.get(School, DEFAULT_SCHOOL_ID)
    if default and default.name.startswith("School "):
        default.name = "San Drive Academy"

    results: dict[str, dict] = {}
    for tenant in DEMO_TENANTS:
        school = ensure_school(session, school_id=tenant["id"], name=tenant["name"])
        school.name = tenant["name"]
        school.active = True
        upsert_subscription(session, tenant["id"], plan=tenant["plan"], status=tenant["status"])
        school.plan = tenant["plan"]
        fleet = _seed_fleet(session, tenant)
        admin = _ensure_user(
            session,
            email=tenant["admin_email"],
            full_name=tenant["admin_name"],
            password=password,
            school_id=tenant["id"],
            role="org_admin",
            modules=list(ORG_ADMIN_MODULES),
        )
        staff = _ensure_user(
            session,
            email=tenant["staff_email"],
            full_name=tenant["staff_name"],
            password=password,
            school_id=tenant["id"],
            role="staff",
            modules=tenant["staff_modules"],
        )
        results[tenant["id"]] = {
            "name": tenant["name"],
            "plan": tenant["plan"],
            "status": tenant["status"],
            "fleet": fleet,
            "admin": admin.email,
            "staff": staff.email,
        }

    # Ensure default school CSV seed exists for lab/demo continuity
    if DEFAULT_SCHOOL_ID not in results:
        ensure_school(session, school_id=DEFAULT_SCHOOL_ID, name="San Drive Academy")
        seed_from_csv(session, school_id=DEFAULT_SCHOOL_ID)

    session.flush()
    return {
        "tenants": results,
        "demo_password": password,
        "note": "Sample schools for demos only — not affiliated with named brands.",
        "generated_on": date.today().isoformat(),
        "reference_horizon_days": 30,
        "stale_after": (date.today() + timedelta(days=365)).isoformat(),
    }


def list_demo_accounts() -> list[dict]:
    rows = [
        {
            "school": t["name"],
            "school_id": t["id"],
            "role": "org_admin",
            "email": t["admin_email"],
            "password": DEMO_ORG_PASSWORD,
        }
        for t in DEMO_TENANTS
    ]
    rows.extend(
        {
            "school": t["name"],
            "school_id": t["id"],
            "role": "staff",
            "email": t["staff_email"],
            "password": DEMO_ORG_PASSWORD,
            "modules": t["staff_modules"],
        }
        for t in DEMO_TENANTS
    )
    return rows
