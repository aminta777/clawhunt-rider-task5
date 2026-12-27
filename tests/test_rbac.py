"""RBAC + data-scope tests — criterion 6.

Every role gets a use case: each non-admin role must be denied the
other city / station, and allowed its own scope. Admin and auditor see
all scopes (auditor read-only).
"""
from __future__ import annotations

from conftest import role_client

LIST = "/api/v1/candidates"


def _first_candidate_in_city(db_session, city):
    from backend.app.models import Candidate

    with db_session() as s:
        row = s.query(Candidate).filter(Candidate.city == city).first()
        return row.id, row.station_id, row.city


def test_recruiter_denied_other_city(test_db, db_session):
    c = role_client(test_db, "recruiter")  # 成都, ST-001/ST-002
    r = c.get(LIST, params={"city": "重庆"})
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "forbidden"
    cid, _, _ = _first_candidate_in_city(db_session, "重庆")
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 403, r.text


def test_recruiter_denied_other_station_same_city(test_db, db_session):
    c = role_client(test_db, "recruiter")
    from backend.app.models import Candidate

    with db_session() as s:
        row = (
            s.query(Candidate)
            .filter(Candidate.city == "成都")
            .filter(Candidate.station_id == "ST-003")
            .first()
        )
        assert row is not None
        cid = row.id
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 403, r.text


def test_recruiter_allowed_own_scope(test_db, db_session):
    c = role_client(test_db, "recruiter")
    r = c.get(LIST, params={"city": "成都"})
    assert r.status_code == 200, r.text
    assert all(row["city"] == "成都" for row in r.json()["candidates"])
    cid, _, _ = _first_candidate_in_city(db_session, "成都")
    # The first 成都 candidate may be at ST-003 (out of scope) — pick one
    # that is in scope instead.
    from backend.app.models import Candidate

    with db_session() as s:
        row = (
            s.query(Candidate)
            .filter(Candidate.station_id.in_(["ST-001", "ST-002"]))
            .first()
        )
        assert row is not None
        cid = row.id
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 200, r.text


def test_station_manager_denied_other_station(test_db, db_session):
    c = role_client(test_db, "station_manager")  # ST-001 only
    from backend.app.models import Candidate

    with db_session() as s:
        row = (
            s.query(Candidate)
            .filter(Candidate.station_id == "ST-002")
            .first()
        )
        assert row is not None
        cid = row.id
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 403, r.text
    r = c.get(LIST, params={"station_id": "ST-002"})
    assert r.status_code == 403, r.text


def test_operator_denied_other_city(test_db, db_session):
    c = role_client(test_db, "operator")  # 成都 only
    r = c.get(LIST, params={"city": "武汉"})
    assert r.status_code == 403, r.text
    cid, _, _ = _first_candidate_in_city(db_session, "武汉")
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 403, r.text
    r = c.get(LIST, params={"city": "成都"})
    assert r.status_code == 200, r.text


def test_admin_and_auditor_see_all_scopes(test_db, db_session):
    for role in ("admin", "auditor"):
        c = role_client(test_db, role)
        r = c.get(LIST, params={"city": "重庆"})
        assert r.status_code == 200, (role, r.text)
        cid, _, _ = _first_candidate_in_city(db_session, "郑州")
        r = c.get(f"{LIST}/{cid}")
        assert r.status_code == 200, (role, r.text)


def test_cross_city_recruiter_cq(test_db, db_session):
    """The 重庆 recruiter is denied 成都 and allowed 重庆 ST-004."""
    c = role_client(test_db, "recruiter_cq")
    r = c.get(LIST, params={"city": "成都"})
    assert r.status_code == 403, r.text
    from backend.app.models import Candidate

    with db_session() as s:
        row = (
            s.query(Candidate)
            .filter(Candidate.station_id == "ST-004")
            .first()
        )
        assert row is not None
        cid = row.id
    r = c.get(f"{LIST}/{cid}")
    assert r.status_code == 200, r.text


def test_scope_denial_is_audited(test_db, db_session):
    from backend.app.models import AuditLog

    c = role_client(test_db, "recruiter")
    with db_session() as s:
        before = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
    c.get(LIST, params={"city": "重庆"})
    with db_session() as s:
        after = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
    assert after == before + 1


def test_detokenize_out_of_scope_denied(test_db, db_session):
    """A recruiter may not detokenize a token belonging to a candidate
    in another city (criterion 6, vault path)."""
    from backend.app.models import Candidate

    admin = role_client(test_db, "admin")
    with db_session() as s:
        row = s.query(Candidate).filter(Candidate.city == "重庆").first()
        assert row is not None and row.phone_token
        token = row.phone_token
    c = role_client(test_db, "recruiter")
    r = c.post("/api/v1/vault/detokenize",
               json={"token": token, "reason": "越权测试"})
    assert r.status_code == 403, r.text
