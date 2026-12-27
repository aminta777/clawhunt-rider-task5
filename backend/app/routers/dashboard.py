"""Dashboard summary for the vault panel (single call for the frontend)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_vault
from ..models import AuditLog, Candidate, RightsRequest
from ..rbac import CurrentUser, get_current_user
from ..retention import get_config
from ..schemas import DashboardSummary, VaultStatsResponse
from ..vault import Vault

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    vault: Vault = Depends(get_vault),
):
    from ..models import VaultItem

    rows = (
        db.query(VaultItem.field_type, func.count())
        .group_by(VaultItem.field_type)
        .all()
    )
    by_type = {ft: n for ft, n in rows}
    vault_stats = VaultStatsResponse(
        total_tokens=sum(by_type.values()),
        by_type=by_type,
        key_versions=vault.kms.list_versions(),
        current_key_version=vault.kms.current_version(),
    )
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    audit_total = db.query(func.count(AuditLog.seq)).scalar() or 0
    audit_last_24h = (
        db.query(func.count(AuditLog.seq))
        .filter(AuditLog.created_at >= now - timedelta(hours=24))
        .scalar()
        or 0
    )
    rights_pending = (
        db.query(func.count(RightsRequest.id))
        .filter(RightsRequest.status.in_(("pending", "in_progress")))
        .scalar()
        or 0
    )
    rights_overdue = (
        db.query(func.count(RightsRequest.id))
        .filter(RightsRequest.status.in_(("pending", "in_progress")))
        .filter(RightsRequest.due_at < now)
        .scalar()
        or 0
    )
    candidates_total = db.query(func.count(Candidate.id)).scalar() or 0
    candidates_anonymized = (
        db.query(func.count(Candidate.id))
        .filter(Candidate.status == "anonymized")
        .scalar()
        or 0
    )
    return DashboardSummary(
        vault=vault_stats,
        audit_total=audit_total,
        audit_last_24h=audit_last_24h,
        retention_config=get_config(db),
        pending_deletions=0,
        rights_pending=rights_pending,
        rights_overdue=rights_overdue,
        candidates_total=candidates_total,
        candidates_anonymized=candidates_anonymized,
    )
