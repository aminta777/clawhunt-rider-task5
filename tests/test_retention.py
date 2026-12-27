"""Retention & deletion tests — criterion 5.

- Fast-forward with an injected `now`: a rejected candidate is kept at
  +89 days and anonymized at +91 days (90-day rule).
- Minors are deleted within 24h; transcripts after 30 days.
- Consent withdrawal deletes immediately.
- Every deletion leaves a DeletionRecord.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from conftest import auth_headers

BASE = datetime(2026, 1, 1, 12, 0, 0)


def _make_candidate(db_session, *, status="rejected", is_minor=False,
                    created_at=None, updated_at=None, with_transcript=False):
    from backend.app.models import Candidate, Transcript

    created_at = created_at or BASE
    updated_at = updated_at or created_at
    with db_session() as s:
        cand = Candidate(
            station_id="ST-001", city="成都", status=status,
            is_minor=is_minor, created_at=created_at, updated_at=updated_at,
        )
        s.add(cand)
        s.commit()
        cid = cand.id
        if with_transcript:
            s.add(Transcript(candidate_id=cid, session_id="sess-test",
                             text_redacted="〔姓名_1〕你好。",
                             created_at=created_at))
            s.commit()
    return cid


def _get_candidate(db_session, cid):
    from backend.app.models import Candidate

    with db_session() as s:
        row = s.query(Candidate).filter(Candidate.id == cid).first()
        if row is None:
            return None
        return {"status": row.status, "name_token": row.name_token,
                "phone_token": row.phone_token}


def _deletion_records(db_session, cid):
    from backend.app.models import DeletionRecord

    with db_session() as s:
        rows = s.query(DeletionRecord).filter(
            DeletionRecord.candidate_id == cid).all()
        return [{"reason": r.reason, "action": r.action,
                 "fields": r.fields} for r in rows]


def test_retention_fast_forward_rejected_90_days(client, db_session):
    cid = _make_candidate(db_session, status="rejected",
                          created_at=BASE, updated_at=BASE)
    # +89 days: not yet expired.
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(days=89)).isoformat()})
    assert r.status_code == 200, r.text
    assert _get_candidate(db_session, cid)["status"] == "rejected"
    assert _deletion_records(db_session, cid) == []
    # +91 days: expired -> anonymized, deletion record left.
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(days=91)).isoformat()})
    assert r.status_code == 200, r.text
    assert r.json()["rejected"] >= 1
    got = _get_candidate(db_session, cid)
    assert got["status"] == "anonymized"
    assert got["name_token"] is None and got["phone_token"] is None
    recs = _deletion_records(db_session, cid)
    assert len(recs) == 1
    assert recs[0]["reason"] == "retention_expired"


def test_retention_minor_24h(client, db_session):
    cid = _make_candidate(db_session, status="collecting", is_minor=True,
                          created_at=BASE, updated_at=BASE)
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(hours=23)).isoformat()})
    assert r.status_code == 200
    assert _get_candidate(db_session, cid)["status"] == "collecting"
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(hours=25)).isoformat()})
    assert r.status_code == 200
    assert r.json()["minor"] >= 1
    assert _get_candidate(db_session, cid)["status"] == "anonymized"
    recs = _deletion_records(db_session, cid)
    assert recs and recs[0]["reason"] == "minor_24h"


def test_retention_transcript_30_days(client, db_session):
    cid = _make_candidate(db_session, status="complete",
                          created_at=BASE, updated_at=BASE,
                          with_transcript=True)
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(days=29)).isoformat()})
    assert r.status_code == 200
    from backend.app.models import Transcript

    with db_session() as s:
        assert s.query(Transcript).filter(
            Transcript.candidate_id == cid).count() == 1
    r = client.post("/api/v1/retention/run",
                    json={"now": (BASE + timedelta(days=31)).isoformat()})
    assert r.status_code == 200
    assert r.json()["transcript"] >= 1
    with db_session() as s:
        assert s.query(Transcript).filter(
            Transcript.candidate_id == cid).count() == 0


def test_consent_withdraw_deletes_immediately(client, db_session, test_db):
    """Withdraw consent -> vault items + PII gone at once, deletion record
    with reason consent_withdrawn."""
    from fastapi.testclient import TestClient

    from backend.app.models import Candidate, VaultItem

    admin = TestClient(test_db["app"], headers=auth_headers("admin"))
    # Build a candidate with vault items through the API.
    r = admin.post("/api/v1/vault/tokenize",
                   json={"type": "name", "value": "测试撤回"})
    name_token = r.json()["token"]
    r = admin.post("/api/v1/vault/tokenize",
                   json={"type": "phone", "value": "13899998888"})
    phone_token = r.json()["token"]
    with db_session() as s:
        cand = Candidate(station_id="ST-001", city="成都", status="complete",
                         name_token=name_token, phone_token=phone_token,
                         created_at=BASE, updated_at=BASE)
        s.add(cand)
        s.commit()
        cid = cand.id
        for token in (name_token, phone_token):
            item = s.query(VaultItem).filter(VaultItem.token == token).one()
            item.candidate_id = cid
        s.commit()
    r = admin.post(f"/api/v1/consent/{cid}/withdraw")
    assert r.status_code == 200, r.text
    assert r.json()["candidate_id"] == cid
    with db_session() as s:
        assert s.query(VaultItem).filter(
            VaultItem.candidate_id == cid).count() == 0
        row = s.query(Candidate).filter(Candidate.id == cid).one()
        assert row.status == "anonymized"
        assert row.name_token is None and row.phone_token is None
    recs = _deletion_records(db_session, cid)
    assert recs and recs[0]["reason"] == "consent_withdrawn"


def test_rights_request_delete_flow(client, db_session, test_db):
    """A delete rights request, completed by an operator, deletes the
    candidate's PII; due_at is created + 30 days."""
    from fastapi.testclient import TestClient

    from backend.app.models import Candidate

    operator = TestClient(test_db["app"], headers=auth_headers("operator"))
    with db_session() as s:
        cand = Candidate(station_id="ST-001", city="成都", status="complete",
                         created_at=BASE, updated_at=BASE)
        s.add(cand)
        s.commit()
        cid = cand.id
    r = operator.post("/api/v1/rights-requests", json={
        "candidate_id": cid, "request_type": "delete", "channel": "h5"})
    assert r.status_code == 201 or r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending"
    due = datetime.fromisoformat(body["due_at"])
    created = datetime.fromisoformat(body["created_at"])
    assert (due - created).days == 30
    rid = body["id"]
    r = operator.patch(f"/api/v1/rights-requests/{rid}",
                       json={"status": "done"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "done"
    assert _get_candidate(db_session, cid)["status"] == "anonymized"
    recs = _deletion_records(db_session, cid)
    assert recs and recs[0]["reason"] == "consent_withdrawn"


def test_retention_run_requires_admin(test_db):
    from fastapi.testclient import TestClient

    c = TestClient(test_db["app"], headers=auth_headers("operator"))
    r = c.post("/api/v1/retention/run", json={})
    assert r.status_code == 403


def test_retention_config_get_put(client):
    r = client.get("/api/v1/retention/config")
    assert r.status_code == 200
    assert r.json()["config"]["rejected_days"] == 90
    assert r.json()["config"]["transcript_days"] == 30
    assert r.json()["config"]["minor_hours"] == 24
    r = client.put("/api/v1/retention/config",
                   json={"config": {"rejected_days": 60}})
    assert r.status_code == 200, r.text
    assert r.json()["config"]["rejected_days"] == 60
    # Restore the default so other tests see the documented values.
    client.put("/api/v1/retention/config",
               json={"config": {"rejected_days": 90}})
