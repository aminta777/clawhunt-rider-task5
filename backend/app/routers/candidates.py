"""Candidate list/detail — scope-filtered, masked values only.

The list never returns plaintext: names/phones come back as the masked
value stored on the vault row (138****8000 / 王**) plus the token.
Full values are only available via POST /api/v1/vault/detokenize
(permission + reason + audit). Every list/detail read is audited as a
`view` (auditor and admin see all scopes; recruiter/station_manager/
operator see only their scope — criterion 6).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..database import get_db
from ..models import Candidate, VaultItem
from ..rbac import CurrentUser, check_scope_or_403, get_current_user
from ..schemas import CandidateListResponse, CandidateRow

router = APIRouter(prefix="/api/v1/candidates", tags=["candidates"])


def _masked(db: Session, token: str | None) -> str | None:
    if not token:
        return None
    item = db.query(VaultItem).filter(VaultItem.token == token).first()
    return item.masked if item else None


def _row(db: Session, cand: Candidate) -> CandidateRow:
    return CandidateRow(
        id=cand.id,
        name_masked=_masked(db, cand.name_token),
        phone_masked=_masked(db, cand.phone_token),
        name_token=cand.name_token,
        phone_token=cand.phone_token,
        birth_ym=cand.birth_ym,
        area_text=cand.area_text,
        job_type=cand.job_type,
        station_id=cand.station_id,
        city=cand.city,
        status=cand.status,
        is_minor=cand.is_minor,
        consent_version=cand.consent_version,
        retention_until=(
            cand.retention_until.isoformat() if cand.retention_until else None
        ),
        created_at=cand.created_at.isoformat(),
        updated_at=cand.updated_at.isoformat(),
    )


@router.get("", response_model=CandidateListResponse)
def list_candidates(
    city: str | None = Query(default=None),
    station_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Candidate)
    # Scope filter first: non-admin roles only ever see their own scope.
    if user.role == "operator":
        q = q.filter(Candidate.city.in_(user.scope_cities))
    elif user.role in ("recruiter", "station_manager"):
        q = q.filter(Candidate.station_id.in_(user.scope_stations))
    # Explicit filters must also be inside the caller's scope.
    if city is not None:
        check_scope_or_403(db, user, city, None)
        q = q.filter(Candidate.city == city)
    if station_id is not None:
        check_scope_or_403(db, user, None, station_id)
        q = q.filter(Candidate.station_id == station_id)
    if status is not None:
        q = q.filter(Candidate.status == status)
    rows = q.order_by(Candidate.created_at.desc()).limit(200).all()
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="view",
        resource_type="candidate_list",
        detail={"city": city, "station_id": station_id, "returned": len(rows)},
    )
    db.commit()
    return CandidateListResponse(
        candidates=[_row(db, c) for c in rows], total=len(rows)
    )


@router.get("/{candidate_id}", response_model=CandidateRow)
def get_candidate(
    candidate_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cand = db.query(Candidate).filter(Candidate.id == candidate_id).first()
    if cand is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    check_scope_or_403(db, user, cand.city, cand.station_id)
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="view",
        resource_type="candidate",
        resource_id=candidate_id,
    )
    db.commit()
    return _row(db, cand)
