"""Contract tests — criterion 0/8: health, {code, message} error shape,
OpenAPI, no plaintext PII in candidate list responses, dashboard summary.
"""
from __future__ import annotations

import re

from conftest import auth_headers

MOBILE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def test_health_no_auth(anon_client):
    r = anon_client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_unauthorized_error_shape(anon_client):
    r = anon_client.get("/api/v1/candidates")
    assert r.status_code == 401
    assert r.json() == {"code": "unauthorized", "message": "unauthorized"}


def test_wrong_token_401(anon_client):
    r = anon_client.get(
        "/api/v1/candidates",
        headers={"Authorization": "Bearer wrong-token"})
    assert r.status_code == 401
    assert r.json()["code"] == "unauthorized"


def test_not_found_error_shape(client):
    r = client.get("/api/v1/candidates/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404
    assert r.json() == {"code": "not_found",
                        "message": "candidate not found"}


def test_openapi_lists_contract_endpoints(client):
    r = client.get("/openapi.json")
    assert r.status_code == 200, r.text
    paths = r.json()["paths"]
    for p in (
        "/api/v1/vault/tokenize",
        "/api/v1/vault/detokenize",
        "/api/v1/vault/rotate",
        "/api/v1/vault/keys",
        "/api/v1/vault/stats",
        "/api/v1/redact",
        "/api/v1/redact/refill",
        "/api/v1/candidates",
        "/api/v1/audit",
        "/api/v1/audit/verify",
        "/api/v1/audit/alerts",
        "/api/v1/retention/run",
        "/api/v1/retention/config",
        "/api/v1/retention/deletions",
        "/api/v1/rights-requests",
        "/api/v1/dashboard/summary",
    ):
        assert p in paths, f"missing OpenAPI path: {p}"


def test_candidate_list_has_no_plaintext_pii(client, db_session, test_db):
    """Decrypt every seeded vault value, then assert none of them appears
    in any candidate-list response body (masked values only)."""
    vault = test_db["vault"]
    from backend.app.models import VaultItem

    plaintexts = set()
    with db_session() as s:
        for item in s.query(VaultItem).all():
            value, _ = vault.detokenize(item.token)
            plaintexts.add(value)
    assert len(plaintexts) > 0
    for params in ({}, {"city": "成都"}, {"city": "重庆"},
                   {"station_id": "ST-001"}):
        r = client.get("/api/v1/candidates", params=params)
        assert r.status_code == 200, r.text
        body = r.text
        assert not MOBILE_RE.search(body), f"mobile in response: {params}"
        for value in plaintexts:
            assert value not in body, f"plaintext {value!r} leaked"
        for row in r.json()["candidates"]:
            assert row["name_token"] is None or row["name_token"].startswith("tok_v")
            if row["phone_masked"]:
                assert "****" in row["phone_masked"]


def test_dashboard_summary(client, test_db):
    r = client.get("/api/v1/dashboard/summary")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["vault"]["total_tokens"] == test_db["summary"]["vault_items"]
    assert body["candidates_total"] == test_db["summary"]["candidates"]
    assert body["retention_config"]["rejected_days"] == 90
    assert body["audit_total"] >= 1


def test_vault_stats(client, test_db):
    r = client.get("/api/v1/vault/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["total_tokens"] >= test_db["summary"]["vault_items"]
    assert body["by_type"]["name"] >= 40
    assert body["by_type"]["phone"] >= 40
    assert body["current_key_version"] >= 1
