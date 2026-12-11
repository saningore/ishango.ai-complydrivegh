"""Seed MST Driving School and peer Ghana demo tenants."""

from __future__ import annotations

import json

from complydrive.db.seed_tenants import DEMO_ORG_PASSWORD, list_demo_accounts, seed_demo_tenants
from complydrive.db.session import get_session_factory


def main() -> None:
    factory = get_session_factory()
    session = factory()
    try:
        result = seed_demo_tenants(session)
        session.commit()
        print(json.dumps(result, indent=2))
        print("\nDemo logins (password for all org/staff):", DEMO_ORG_PASSWORD)
        for row in list_demo_accounts():
            print(f"  {row['role']:9} {row['email']:28} → {row['school']}")
    finally:
        session.close()


if __name__ == "__main__":
    main()
