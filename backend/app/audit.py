"""Append-only audit log with a SHA-256 hash chain.

Each row stores prev_hash (the previous row's entry_hash) and entry_hash
= sha256(prev_hash | seq | actor | role | action | resource_type |
resource_id | created_at_iso | canonical_json(detail)).

Tampering with any row breaks every later hash, so verification
(`verify_chain`) recomputes the chain in seq order and reports the FIRST
mismatching seq — criterion 4. Rows are never updated or deleted through
the API (no UPDATE/DELETE endpoints exist for audit_log); retention is
>= 6 months (see retention.py — the audit table itself is excluded from
deletion, it is only archived by the full-delivery retention job).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from .models import AuditLog

GENESIS_PREV_HASH = "0" * 64


def _canonical(detail: dict | None) -> str:
    return json.dumps(detail or {}, sort_keys=True, ensure_ascii=False)


def _entry_hash(
    prev_hash: str,
    seq: int,
    actor: str,
    role: str,
    action: str,
    resource_type: str,
    resource_id: str | None,
    created_at: datetime,
    detail: dict | None,
) -> str:
    payload = "|".join(
        [
            prev_hash,
            str(seq),
            actor,
            role,
            action,
            resource_type,
            resource_id or "",
            created_at.isoformat(),
            _canonical(detail),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def write_audit(
    db: Session,
    *,
    actor: str,
    role: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    detail: dict | None = None,
    created_at: datetime | None = None,
) -> AuditLog:
    """Append one row. The caller commits (or the router does)."""
    last = db.query(func.max(AuditLog.seq)).scalar()
    prev_hash = GENESIS_PREV_HASH
    if last is not None:
        prev_row = db.query(AuditLog).filter(AuditLog.seq == last).one()
        prev_hash = prev_row.entry_hash
    now = created_at or datetime.now(timezone.utc).replace(tzinfo=None)
    # seq is assigned by the DB on flush; compute the hash after flush.
    row = AuditLog(
        actor=actor,
        role=role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        detail=detail,
        prev_hash=prev_hash,
        entry_hash="",
        created_at=now,
    )
    db.add(row)
    db.flush()  # assigns row.seq
    row.entry_hash = _entry_hash(
        prev_hash,
        row.seq,
        actor,
        role,
        action,
        resource_type,
        resource_id,
        now,
        detail,
    )
    db.flush()
    return row


def verify_chain(db: Session) -> dict:
    """Recompute the chain. Returns {"ok": bool, "checked": n,
    "first_bad_seq": int | None, "reason": str | None}."""
    rows = db.query(AuditLog).order_by(AuditLog.seq).all()
    prev_hash = GENESIS_PREV_HASH
    for row in rows:
        if row.prev_hash != prev_hash:
            return {
                "ok": False,
                "checked": len(rows),
                "first_bad_seq": row.seq,
                "reason": "prev_hash does not match previous entry_hash",
            }
        expected = _entry_hash(
            row.prev_hash,
            row.seq,
            row.actor,
            row.role,
            row.action,
            row.resource_type,
            row.resource_id,
            row.created_at,
            row.detail,
        )
        if row.entry_hash != expected:
            return {
                "ok": False,
                "checked": len(rows),
                "first_bad_seq": row.seq,
                "reason": "entry_hash mismatch (row content was altered)",
            }
        prev_hash = row.entry_hash
    return {"ok": True, "checked": len(rows), "first_bad_seq": None, "reason": None}
