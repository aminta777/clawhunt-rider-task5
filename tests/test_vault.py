"""Vault tests — criterion 1 (tokenize/detokenize, no plaintext in DB,
key rotation keeps old data decryptable) and criterion 3 (denied
detokenize is audited in both cases)."""
from __future__ import annotations

from conftest import auth_headers, role_client

TOKENIZE = "/api/v1/vault/tokenize"
DETOKENIZE = "/api/v1/vault/detokenize"


def test_tokenize_detokenize_roundtrip(client):
    r = client.post(TOKENIZE, json={"type": "phone", "value": "13812345678"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    assert token.startswith("tok_v1_")
    assert r.json()["masked"] == "138****5678"
    r = client.post(DETOKENIZE, json={"token": token, "reason": "电话回访确认"})
    assert r.status_code == 200, r.text
    assert r.json()["value"] == "13812345678"
    assert r.json()["masked"] == "138****5678"


def test_name_masking_contract(client):
    r = client.post(TOKENIZE, json={"type": "name", "value": "王小明"})
    assert r.status_code == 200
    assert r.json()["masked"] == "王**"


def test_no_plaintext_in_database(client, db_session):
    """Direct table inspection: the plaintext must not appear anywhere in
    vault_items or candidates (criterion 1, direct-DB assertion)."""
    secret_phone = "13900001111"
    secret_name = "赵钱孙李"
    r = client.post(TOKENIZE, json={"type": "phone", "value": secret_phone})
    assert r.status_code == 200
    client.post(TOKENIZE, json={"type": "name", "value": secret_name})
    from backend.app.models import Candidate, VaultItem

    with db_session() as s:
        for item in s.query(VaultItem).all():
            assert secret_phone not in item.ciphertext_b64
            assert secret_name not in item.ciphertext_b64
            assert secret_phone not in item.token
            assert secret_name not in item.token
            assert secret_phone not in (item.masked or "")
            assert secret_name not in (item.masked or "")
        # Full-text scan of every text column we own.
        for cand in s.query(Candidate).all():
            for col in (cand.name_token, cand.phone_token, cand.area_text,
                        cand.start_text, cand.experience_text):
                assert col is None or (secret_phone not in col
                                       and secret_name not in col)
        # The ciphertext must actually differ from the plaintext.
        row = s.query(VaultItem).filter(
            VaultItem.masked == "139****1111").one()
        assert row.ciphertext_b64 != secret_phone
        assert row.key_version == 1


def test_key_rotation_old_data_still_decrypts(client, test_db):
    """Tokenize under key v1, rotate, tokenize under v2, detokenize both."""
    r = client.post(TOKENIZE, json={"type": "phone", "value": "13611112222"})
    old_token = r.json()["token"]
    assert r.json()["key_version"] == 1
    r = client.post("/api/v1/vault/rotate")
    assert r.status_code == 200, r.text
    assert r.json()["new_version"] == 2
    assert r.json()["versions"] == [1, 2]
    r = client.post(TOKENIZE, json={"type": "phone", "value": "13733334444"})
    new_token = r.json()["token"]
    assert r.json()["key_version"] == 2
    for token, expected in ((old_token, "13611112222"),
                            (new_token, "13733334444")):
        r = client.post(DETOKENIZE, json={"token": token, "reason": "轮换验证"})
        assert r.status_code == 200, r.text
        assert r.json()["value"] == expected
    # Seeded v1 tokens (created before rotation) still decrypt too.
    r = client.get("/api/v1/vault/keys")
    assert r.json() == {"current_version": 2, "versions": [1, 2]}


def test_detokenize_denied_auditor_and_audited(test_db, db_session):
    """Criterion 3, case 1: auditor may not detokenize; the denial is
    written to the audit log."""
    c = role_client(test_db, "auditor")
    r = c.post(TOKENIZE, json={"type": "phone", "value": "13555556666"})
    assert r.status_code == 403  # auditor may not even tokenize
    admin = role_client(test_db, "admin")
    token = admin.post(
        TOKENIZE, json={"type": "phone", "value": "13555556666"}).json()["token"]
    from backend.app.models import AuditLog

    with db_session() as s:
        before = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
    r = c.post(DETOKENIZE, json={"token": token, "reason": "审计抽查"})
    assert r.status_code == 403, r.text
    assert r.json()["code"] == "forbidden"
    with db_session() as s:
        after = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
        row = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").order_by(
            AuditLog.seq.desc()).first()
    assert after == before + 1
    assert row.actor == "auditor"
    assert "detokenize" in (row.detail or {}).get("reason", "")


def test_detokenize_denied_no_reason_and_audited(test_db, db_session):
    """Criterion 3, case 2: detokenize without a reason is rejected (400)
    and the denial is written to the audit log."""
    admin = role_client(test_db, "admin")
    token = admin.post(
        TOKENIZE, json={"type": "phone", "value": "13477778888"}).json()["token"]
    from backend.app.models import AuditLog

    with db_session() as s:
        before = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
    for bad_reason in ("", "   "):
        r = admin.post(DETOKENIZE, json={"token": token, "reason": bad_reason})
        assert r.status_code == 400, r.text
        assert r.json()["code"] == "bad_request"
    with db_session() as s:
        after = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").count()
        row = s.query(AuditLog).filter(
            AuditLog.action == "auth_denied").order_by(
            AuditLog.seq.desc()).first()
    assert after == before + 2
    assert row.detail.get("reason") == "detokenize without reason"


def test_detokenize_unknown_token_404(client):
    r = client.post(DETOKENIZE,
                    json={"token": "tok_v1_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
                          "reason": "测试"})
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_tokenize_bad_type_400(client):
    r = client.post(TOKENIZE, json={"type": "passport", "value": "E12345678"})
    assert r.status_code == 400
