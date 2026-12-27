"""Redaction endpoints — the Python SDK (backend/app/redact.py) exposed
over HTTP for tasks 1/3, plus the refill endpoint for controlled use.

POST /api/v1/redact        {text} -> {redacted_text, mapping}
POST /api/v1/redact/refill {redacted_text, mapping} -> {text} (audited,
  admin/operator only — refilling outside a controlled environment
  defeats the point of redaction)
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..audit import write_audit
from ..database import get_db
from ..rbac import CurrentUser, get_current_user, require_role
from ..redact import redact, refill
from ..schemas import (
    RedactMappingItem,
    RedactRequest,
    RedactResponse,
    RefillRequest,
    RefillResponse,
)

router = APIRouter(prefix="/api/v1/redact", tags=["redact"])


@router.post("", response_model=RedactResponse)
def redact_text(
    body: RedactRequest,
    user: CurrentUser = Depends(get_current_user),
):
    result = redact(body.text)
    return RedactResponse(
        redacted_text=result.redacted_text,
        mapping=[RedactMappingItem(**m) for m in result.mapping],
    )


@router.post("/refill", response_model=RefillResponse)
def refill_text(
    body: RefillRequest,
    user: CurrentUser = Depends(require_role("admin", "operator")),
    db: Session = Depends(get_db),
):
    text = refill(body.redacted_text, [m.model_dump() for m in body.mapping])
    write_audit(
        db,
        actor=user.username,
        role=user.role,
        action="view",
        resource_type="redaction_refill",
        detail={"placeholders": len(body.mapping)},
    )
    db.commit()
    return RefillResponse(text=text)
