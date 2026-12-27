"""Consent & rights-request endpoints (task 5/5 item 6).

POST /api/v1/consent/{candidate_id}/withdraw
    Withdraw consent -> immediate PII deletion (criterion 5).
GET  /api/v1/consent/{candidate_id}
    Consent version / time / channel history.
POST /api/v1/rights-requests
    view | correct | delete | export request; due_at = created + 30 days
    (SLA tracking). A `delete` request completed via PATCH triggers the
    same immediate deletion as consent withdrawal.
GET  /api/v1/rights-requests   list (scope-filtered by candidate)
PATCH /api/v1/rights-requests/{id}  {status: in_progress | done | rejected}
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..database import get_db
from ..models import Candidate, Consent, RightsRequest
from ..rbac import CurrentUser, check_scope_or_403, get_current_user, require_role
from ..retention import withdraw_consent
from ..schemas import (
    ConsentRow,
    RightsRequestCreate,
    RightsRequestRow,
    RightsRequestUpdate,
    WithdrawResponse,
)

router = APIRouter(tags=["consent"])

REQUEST_TYPES = ("view", "correct", "delete", "export")
SLA_DAYS = 30


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _overdue(row: RightsRequest, now: datetime) -> bool:
    return row.status in ("pending", "in_progress") and row.due_at < now


@router.get("/api/v1/consent/{candidate_id}", response_model=list[ConsentRow])
def get_consent(
    candidate_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if cand is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    check_scope_or_403(db, user, cand.city, cand.station_id)
    rows = (
        db.query(Consent)
        .filter(Consent.candidate_id == candidate_id)
        .order_by(Consent.granted_at.desc())
        .all()
    )
    return [
        ConsentRow(
            id=r.id,
            candidate_id=r.candidate_id,
            version=r.version,
            channel=r.channel,
            granted_at=r.granted_at.isoformat(),
            withdrawn_at=r.withdrawn_at.isoformat() if r.withdrawn_at else None,
        )
        for r in rows
    ]


@router.post(
    "/api/v1/consent/{candidate_id}/withdraw", response_model=WithdrawResponse
)
def withdraw(
    candidate_id: str,
    user: CurrentUser = Depends(
        require_role("recruiter", "station_manager", "operator", "admin")
    ),
    db: Session = Depends(get_db),
):
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if cand is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    check_scope_or_403(db, user, cand.city, cand.station_id)
    now = _utcnow()
    record = withdraw_consent(db, cand, now=now, actor=user.username)
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="consent_withdraw",
        resource_type="candidate",
        resource_id=candidate_id,
        detail={"deletion_record_id": record.id},
        created_at=now,
    )
    db.commit()
    return WithdrawResponse(
        candidate_id=candidate_id,
        deleted_fields=record.fields,
        deletion_record_id=record.id,
    )


@router.post("/api/v1/rights-requests", response_model=RightsRequestRow)
def create_rights_request(
    body: RightsRequestCreate,
    user: CurrentUser = Depends(
        require_role("recruiter", "station_manager", "operator", "admin")
    ),
    db: Session = Depends(get_db),
):
    if body.request_type not in REQUEST_TYPES:
        raise HTTPException(
            status_code=400, detail=f"unknown request type: {body.request_type}"
        )
    cand = db.query(Candidate).filter(Candidate.id == body.candidate_id).first()
    if cand is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    check_scope_or_403(db, user, cand.city, cand.station_id)
    now = _utcnow()
    row = RightsRequest(
        candidate_id=body.candidate_id,
        request_type=body.request_type,
        status="pending",
        channel=body.channel,
        detail=body.detail,
        created_at=now,
        due_at=now + timedelta(days=SLA_DAYS),
    )
    db.add(row)
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="create",
        resource_type="rights_request",
        resource_id=row.id,
        detail={"request_type": body.request_type},
        created_at=now,
    )
    db.commit()
    return RightsRequestRow(
        id=row.id,
        candidate_id=row.candidate_id,
        request_type=row.request_type,
        status=row.status,
        channel=row.channel,
        created_at=row.created_at.isoformat(),
        due_at=row.due_at.isoformat(),
        completed_at=None,
        overdue=False,
    )


@router.get("/api/v1/rights-requests", response_model=list[RightsRequestRow])
def list_rights_requests(
    status: str | None = None,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(RightsRequest)
    if status is not None:
        q = q.filter(RightsRequest.status == status)
    rows = q.order_by(RightsRequest.created_at.desc()).limit(200).all()
    now = _utcnow()
    out = []
    for r in rows:
        cand = db.query(Candidate).filter(Candidate.id == r.candidate_id).first()
        if cand is not None and not user.can_access(cand.city, cand.station_id):
            continue
        out.append(
            RightsRequestRow(
                id=r.id,
                candidate_id=r.candidate_id,
                request_type=r.request_type,
                status=r.status,
                channel=r.channel,
                created_at=r.created_at.isoformat(),
                due_at=r.due_at.isoformat(),
                completed_at=r.completed_at.isoformat() if r.completed_at else None,
                overdue=_overdue(r, now),
            )
        )
    return out


@router.patch("/api/v1/rights-requests/{request_id}", response_model=RightsRequestRow)
def update_rights_request(
    request_id: str,
    body: RightsRequestUpdate,
    user: CurrentUser = Depends(
        require_role("operator", "admin")
    ),
    db: Session = Depends(get_db),
):
    if body.status not in ("in_progress", "done", "rejected"):
        raise HTTPException(status_code=400, detail="unknown status")
    row = db.query(RightsRequest).filter(RightsRequest.id == request_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="request not found")
    cand = db.query(Candidate).filter(Candidate.id == row.candidate_id).first()
    if cand is not None:
        check_scope_or_403(db, user, cand.city, cand.station_id)
    now = _utcnow()
    row.status = body.status
    if body.status == "done":
        row.completed_at = now
        if row.request_type == "delete" and cand is not None:
            withdraw_consent(db, cand, now=now, actor=user.username)
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="update",
        resource_type="rights_request",
        resource_id=request_id,
        detail={"status": body.status, "request_type": row.request_type},
        created_at=now,
    )
    db.commit()
    return RightsRequestRow(
        id=row.id,
        candidate_id=row.candidate_id,
        request_type=row.request_type,
        status=row.status,
        channel=row.channel,
        created_at=row.created_at.isoformat(),
        due_at=row.due_at.isoformat(),
        completed_at=row.completed_at.isoformat() if row.completed_at else None,
        overdue=_overdue(row, now),
    )
