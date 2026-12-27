"""Audit endpoints.

GET /api/v1/audit              list (admin / auditor / operator)
GET /api/v1/audit/verify       recompute the hash chain (criterion 4)
GET /api/v1/audit/alerts       anomaly flags: one actor doing a lot of
                               view/detokenize/export in a short window
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..audit import verify_chain
from ..database import get_db
from ..models import AuditLog
from ..rbac import CurrentUser, require_role
from ..schemas import (
    AuditAlertsResponse,
    AuditAlert,
    AuditListResponse,
    AuditRow,
    AuditVerifyResponse,
)

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])

ALERT_THRESHOLD = 20  # actions in the window by one actor
ALERT_WINDOW_HOURS = 1
ALERT_ACTIONS = ("view", "detokenize", "export")


@router.get("", response_model=AuditListResponse)
def list_audit(
    action: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    limit: int = Query(default=100, le=500),
    user: CurrentUser = Depends(require_role("admin", "auditor", "operator")),
    db: Session = Depends(get_db),
):
    q = db.query(AuditLog)
    if action is not None:
        q = q.filter(AuditLog.action == action)
    if actor is not None:
        q = q.filter(AuditLog.actor == actor)
    total = q.count()
    rows = q.order_by(AuditLog.seq.desc()).limit(limit).all()
    return AuditListResponse(
        entries=[
            AuditRow(
                seq=r.seq,
                actor=r.actor,
                role=r.role,
                action=r.action,
                resource_type=r.resource_type,
                resource_id=r.resource_id,
                detail=r.detail,
                created_at=r.created_at.isoformat(),
            )
            for r in rows
        ],
        total=total,
    )


@router.get("/verify", response_model=AuditVerifyResponse)
def verify_audit(
    user: CurrentUser = Depends(require_role("admin", "auditor")),
    db: Session = Depends(get_db),
):
    result = verify_chain(db)
    return AuditVerifyResponse(**result)


@router.get("/alerts", response_model=AuditAlertsResponse)
def audit_alerts(
    user: CurrentUser = Depends(require_role("admin", "auditor", "operator")),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    since = now - timedelta(hours=ALERT_WINDOW_HOURS)
    rows = (
        db.query(AuditLog.actor, AuditLog.action, func.count())
        .filter(AuditLog.created_at >= since)
        .filter(AuditLog.action.in_(ALERT_ACTIONS))
        .group_by(AuditLog.actor, AuditLog.action)
        .all()
    )
    alerts = [
        AuditAlert(
            actor=actor,
            action=action,
            count_last_hour=count,
            threshold=ALERT_THRESHOLD,
            flagged=count >= ALERT_THRESHOLD,
        )
        for actor, action, count in rows
    ]
    return AuditAlertsResponse(
        alerts=alerts,
        threshold=ALERT_THRESHOLD,
        window_hours=ALERT_WINDOW_HOURS,
    )
