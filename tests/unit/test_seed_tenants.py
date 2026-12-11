from complydrive.db.seed_tenants import DEMO_ORG_PASSWORD, list_demo_accounts, seed_demo_tenants
from complydrive.services.identity import authenticate_user
from complydrive.store.compliance_store import ComplianceStore


def test_seed_mst_and_peer_schools(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        result = seed_demo_tenants(store.session)
        store.session.commit()
        assert "mst-driving-accra" in result["tenants"]
        assert result["tenants"]["mst-driving-accra"]["name"] == "MST Driving School"
        assert result["tenants"]["allied-motors-kumasi"]["fleet"]["drivers"] >= 1

        mst = ComplianceStore(
            today=reference_date,
            database_url=temp_db,
            school_id="mst-driving-accra",
            bootstrap=True,
        )
        try:
            drivers = mst.list_drivers()
            assert any(d.driver_id == "mst-d01" for d in drivers)
            assert len(mst.list_drivers()) >= 4
        finally:
            mst.close()

        admin = authenticate_user(store.session, "admin@mstdriving.gh", DEMO_ORG_PASSWORD)
        assert admin is not None
        assert admin.full_name == "Efua Mensah"

        accounts = list_demo_accounts()
        assert any(a["email"] == "admin@mstdriving.gh" for a in accounts)
    finally:
        store.close()


def test_change_password_and_rate_limit_helpers(reference_date, temp_db):
    from complydrive.services.identity import change_password, ensure_super_admin, me_payload
    from complydrive.services.security import LoginRateLimiter

    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        user = ensure_super_admin(store.session)
        assert me_payload(store.session, user)["must_change_password"] is True
        change_password(store.session, user, current="ChangeMe123!", new_password="NewSecure9!")
        store.session.commit()
        assert me_payload(store.session, user)["must_change_password"] is False

        limiter = LoginRateLimiter(limit=2, window_sec=60)
        assert limiter.allow("t")
        assert limiter.allow("t")
        assert limiter.allow("t") is False
    finally:
        store.close()
