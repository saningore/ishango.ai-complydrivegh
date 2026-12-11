from complydrive.services import auth as auth_mod
from complydrive.services.audit import list_audit_events, log_event
from complydrive.services.auth import hash_api_key, set_school_api_key, verify_request_api_key
from complydrive.store.compliance_store import ComplianceStore


def test_api_key_roundtrip(reference_date, temp_db, monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_DISABLED", False)
    monkeypatch.setattr(auth_mod, "API_KEY", "")

    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        raw = set_school_api_key(store.session, store.school_id)
        store.session.commit()
        assert verify_request_api_key(store.session, store.school_id, raw)
        assert not verify_request_api_key(store.session, store.school_id, "wrong")
        assert len(hash_api_key(raw)) == 64
    finally:
        store.close()


def test_auth_disabled_allows_missing_key(reference_date, temp_db, monkeypatch):
    monkeypatch.setattr(auth_mod, "AUTH_DISABLED", True)
    monkeypatch.setattr(auth_mod, "API_KEY", "")
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        assert verify_request_api_key(store.session, store.school_id, None) is True
    finally:
        store.close()


def test_audit_log(reference_date, temp_db):
    store = ComplianceStore(today=reference_date, database_url=temp_db, bootstrap=True)
    try:
        log_event(store.session, school_id=store.school_id, action="test_action", detail="hello")
        store.session.commit()
        events = list_audit_events(store.session, store.school_id, limit=10)
        assert any(e.action == "test_action" for e in events)
    finally:
        store.close()
