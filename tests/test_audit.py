"""Audit-log tests — criterion 4 (tamper detection points at the row)
and the anomaly alerts endpoint."""
from __future__ import annotations

from conftest import auth_headers


def test_verify_endpoint_ok(client):
    r = client.get("/api/v1/audit/verify")
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True
    assert r.json()["checked"] >= 1
    assert r.json()["first_bad_seq"] is None


def test_tamper_one_row_verify_points_at_it(client, db_session):
    """Tamper with exactly one audit row (direct SQL, as an attacker
    would); the verify endpoint must name that row's seq."""
    from backend.app.models import AuditLog

    with db_session() as s:
        row = s.query(AuditLog).order_by(AuditLog.seq.desc()).first()
        assert row is not None
        target_seq = row.seq
        original_detail = dict(row.detail or {})
        # Tamper: change the detail JSON of that one row (ORM update,
        # exactly what an attacker with DB write access could do).
        row.detail = {"tampered": True}
        s.commit()
    try:
        r = client.get("/api/v1/audit/verify")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is False
        assert body["first_bad_seq"] == target_seq
        assert body["reason"]
    finally:
        # Restore the row so later tests see a valid chain again.
        with db_session() as s:
            row = s.query(AuditLog).filter(AuditLog.seq == target_seq).one()
            row.detail = original_detail
            s.commit()
    r = client.get("/api/v1/audit/verify")
    assert r.json()["ok"] is True


def test_audit_list_and_filters(client):
    r = client.get("/api/v1/audit", params={"limit": 5})
    assert r.status_code == 200, r.text
    assert r.json()["total"] >= 1
    assert len(r.json()["entries"]) <= 5
    r = client.get("/api/v1/audit", params={"action": "auth_denied"})
    assert r.status_code == 200
    assert all(e["action"] == "auth_denied" for e in r.json()["entries"])


def test_audit_alerts_endpoint(client):
    r = client.get("/api/v1/audit/alerts")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["threshold"] == 20
    assert body["window_hours"] == 1
    assert isinstance(body["alerts"], list)


def test_audit_requires_role(test_db):
    from fastapi.testclient import TestClient

    c = TestClient(test_db["app"], headers=auth_headers("recruiter"))
    r = c.get("/api/v1/audit")
    assert r.status_code == 403
