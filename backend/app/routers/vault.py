"""Vault endpoints (contract task 5/5 item 1).

POST /api/v1/vault/tokenize   {type, value, candidate_id?} -> {token}
POST /api/v1/vault/detokenize {token, reason} -> {value, ...} (audited)
POST /api/v1/vault/rotate     admin only — new key version, old keys kept
GET  /api/v1/vault/keys       key versions (admin / auditor)
GET  /api/v1/vault/stats      token counts by type + key versions

Detokenize rules (criterion 3):
- auditor role: forbidden (403) — and the denial is audited.
- missing/blank reason: rejected (400) — and the denial is audited.
- token whose candidate is outside the caller's city/station scope:
  forbidden (403) — audited.
Every successful detokenize is audited with the reason (never the value).
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..database import get_db
from ..deps import get_vault
from ..models import VaultItem
from ..rbac import CurrentUser, check_scope_or_403, get_current_user, require_role
from ..schemas import (
    DetokenizeRequest,
    DetokenizeResponse,
    KeyInfoResponse,
    RotateResponse,
    TokenizeRequest,
    TokenizeResponse,
    VaultStatsResponse,
)
from ..vault import FIELD_TYPES, Vault, mask_value

router = APIRouter(prefix="/api/v1/vault", tags=["vault"])

DETOKENIZE_ROLES = ("recruiter", "station_manager", "operator", "admin")


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/tokenize", response_model=TokenizeResponse)
def tokenize(
    body: TokenizeRequest,
    user: CurrentUser = Depends(require_role(*DETOKENIZE_ROLES)),
    db: Session = Depends(get_db),
    vault: Vault = Depends(get_vault),
):
    if body.type not in FIELD_TYPES:
        raise HTTPException(status_code=400, detail=f"unsupported field type: {body.type}")
    if not body.value:
        raise HTTPException(status_code=400, detail="value must not be empty")
    token, ciphertext_b64, version = vault.tokenize(body.type, body.value)
    masked = mask_value(body.type, body.value)
    item = VaultItem(
        token=token,
        field_type=body.type,
        ciphertext_b64=ciphertext_b64,
        masked=masked,
        key_version=version,
        candidate_id=body.candidate_id,
        created_at=_utcnow(),
    )
    db.add(item)
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="tokenize",
        resource_type="vault_item",
        resource_id=token[:24] + "…",
        detail={"field_type": body.type, "key_version": version},
    )
    db.commit()
    return TokenizeResponse(token=token, key_version=version, masked=masked)


@router.post("/detokenize", response_model=DetokenizeResponse)
def detokenize(
    body: DetokenizeRequest,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    vault: Vault = Depends(get_vault),
):
    # 1. Role gate — auditor may never detokenize. Audited denial.
    if user.role not in DETOKENIZE_ROLES:
        write_audit(
            db,
            actor=user.username,
            role=user.role,
            action="auth_denied",
            resource_type="vault_item",
            detail={"reason": f"role {user.role} may not detokenize"},
        )
        db.commit()
        raise HTTPException(status_code=403, detail="forbidden: role not allowed")
    # 2. Reason is mandatory. Audited denial.
    if not body.reason or not body.reason.strip():
        write_audit(
            db,
            actor=user.username,
            role=user.role,
            action="auth_denied",
            resource_type="vault_item",
            detail={"reason": "detokenize without reason"},
        )
        db.commit()
        raise HTTPException(status_code=400, detail="reason is required")
    item = db.query(VaultItem).filter(VaultItem.token == body.token).first()
    if item is None:
        raise HTTPException(status_code=404, detail="token not found")
    # 3. Data-scope gate when the token belongs to a candidate.
    if item.candidate_id is not None:
        from ..models import Candidate

        cand = db.query(Candidate).filter(Candidate.id == item.candidate_id).first()
        if cand is not None:
            check_scope_or_403(db, user, cand.city, cand.station_id)
    try:
        value, version = vault.detokenize(body.token)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="detokenize",
        resource_type="vault_item",
        resource_id=body.token[:24] + "…",
        detail={
            "field_type": item.field_type,
            "key_version": version,
            "reason": body.reason.strip(),
        },
    )
    db.commit()
    return DetokenizeResponse(
        value=value,
        field_type=item.field_type,
        key_version=version,
        masked=item.masked,
    )


@router.post("/rotate", response_model=RotateResponse)
def rotate_key(
    user: CurrentUser = Depends(require_role("admin")),
    db: Session = Depends(get_db),
    vault: Vault = Depends(get_vault),
):
    new_version = vault.rotate_key()
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="config_change",
        resource_type="kms_key",
        detail={"new_version": new_version},
    )
    db.commit()
    return RotateResponse(
        new_version=new_version, versions=vault.kms.list_versions()
    )


@router.get("/keys", response_model=KeyInfoResponse)
def key_info(
    user: CurrentUser = Depends(require_role("admin", "auditor")),
    vault: Vault = Depends(get_vault),
):
    return KeyInfoResponse(
        current_version=vault.kms.current_version(),
        versions=vault.kms.list_versions(),
    )


@router.get("/stats", response_model=VaultStatsResponse)
def vault_stats(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    vault: Vault = Depends(get_vault),
):
    rows = (
        db.query(VaultItem.field_type, func.count())
        .group_by(VaultItem.field_type)
        .all()
    )
    by_type = {ft: n for ft, n in rows}
    return VaultStatsResponse(
        total_tokens=sum(by_type.values()),
        by_type=by_type,
        key_versions=vault.kms.list_versions(),
        current_key_version=vault.kms.current_version(),
    )
