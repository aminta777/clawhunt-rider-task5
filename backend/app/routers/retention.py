"""Retention endpoints.

POST /api/v1/retention/run     run one retention pass (admin; optional
                               {"now": ISO} for test fast-forward)
GET  /api/v1/retention/config  current per-field retention periods
PUT  /api/v1/retention/config  update periods (admin, audited)
GET  /api/v1/retention/deletions  deletion records (proof of deletion)
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..database import get_db
from ..models import DeletionRecord, RetentionConfig
from ..rbac import CurrentUser, require_role
from ..retention import DEFAULT_CONFIG, get_config, run_retention
from ..schemas import (
    DeletionListResponse,
    DeletionRow,
    RetentionConfigResponse,
    RetentionConfigUpdate,
    RetentionRunRequest,
    RetentionRunResponse,
)

router = APIRouter(prefix="/api/v1/retention", tags=["retention"])


@router.post("/run", response_model=RetentionRunResponse)
def run_retention_job(
    body: RetentionRunRequest | None = None,
    user: CurrentUser = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    now = None
    if body is not None and body.now:
        try:
            now = datetime.fromisoformat(body.now)
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid now format") from None
    counts = run_retention(db, now=now)
    db.commit()
    return RetentionRunResponse(**counts)


@router.get("/config", response_model=RetentionConfigResponse)
def get_retention_config(
    user: CurrentUser = Depends(require_role("admin", "auditor", "operator")),
    db: Session = Depends(get_db),
):
    return RetentionConfigResponse(config=get_config(db))


@router.put("/config", response_model=RetentionConfigResponse)
def update_retention_config(
    body: RetentionConfigUpdate,
    user: CurrentUser = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    for key, value in body.config.items():
        if key not in DEFAULT_CONFIG:
            raise HTTPException(status_code=400, detail=f"unknown key: {key}")
        if not isinstance(value, int) or value < 0:
            raise HTTPException(status_code=400, detail=f"bad value for {key}")
        row = db.query(RetentionConfig).filter(RetentionConfig.key == key).first()
        if row is None:
            row = RetentionConfig(key=key, value=value, updated_at=now)
            db.add(row)
        else:
            row.value = value
            row.updated_at = now
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="config_change",
        resource_type="retention_config",
        detail={"config": body.config},
    )
    db.commit()
    return RetentionConfigResponse(config=get_config(db))


@router.get("/deletions", response_model=DeletionListResponse)
def list_deletions(
    user: CurrentUser = Depends(require_role("admin", "auditor", "operator")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(DeletionRecord)
        .order_by(DeletionRecord.created_at.desc())
        .limit(200)
        .all()
    )
    return DeletionListResponse(
        records=[
            DeletionRow(
                id=r.id,
                candidate_id=r.candidate_id,
                reason=r.reason,
                action=r.action,
                fields=r.fields,
                created_at=r.created_at.isoformat(),
            )
            for r in rows
        ],
        total=len(rows),
    )
