"""Retention & deletion (task 5/5 item 5).

Rules (defaults, admin-editable via retention_config):
- rejected candidates: 90 days after updated_at -> delete vault items +
  anonymize candidate row (status -> "anonymized", tokens dropped).
- agent transcripts: 30 days after created_at -> delete.
- minors (is_minor): 24 hours after created_at -> full delete.
- consent withdrawal: immediate delete (see consent router; this module
  provides the shared `delete_candidate_pii` used by both paths).
- every deletion/anonymisation leaves a DeletionRecord (proof of deletion).

`now` is an injectable parameter everywhere so tests can fast-forward
time without waiting 90 days (criterion 5). The CLI
scripts/retention_run.py passes --now for the same reason; in production
the scheduler calls run_retention() with the real clock.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .audit import write_audit
from .models import (
    Candidate,
    Consent,
    DeletionRecord,
    RetentionConfig,
    Transcript,
    VaultItem,
)

DEFAULT_CONFIG = {
    "rejected_days": 90,
    "transcript_days": 30,
    "minor_hours": 24,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_config(db: Session) -> dict[str, int]:
    cfg = dict(DEFAULT_CONFIG)
    for row in db.query(RetentionConfig).all():
        cfg[row.key] = row.value
    return cfg


def delete_candidate_pii(
    db: Session,
    candidate: Candidate,
    *,
    reason: str,
    now: datetime,
    actor: str = "retention-job",
    role: str = "system",
) -> DeletionRecord:
    """Delete vault items + transcripts, anonymize the candidate row.
    The candidate row itself is kept (anonymized) so aggregate counts and
    the deletion record stay referentially consistent; no PII remains.
    Returns the DeletionRecord (caller commits)."""
    fields = []
    for item in list(candidate.vault_items):
        fields.append(item.field_type)
        db.delete(item)
    for tr in list(candidate.transcripts):
        fields.append("transcript")
        db.delete(tr)
    if candidate.name_token:
        fields.append("name_token")
    if candidate.phone_token:
        fields.append("phone_token")
    candidate.name_token = None
    candidate.phone_token = None
    candidate.area_text = None
    candidate.start_text = None
    candidate.experience_text = None
    candidate.birth_ym = None
    candidate.status = "anonymized"
    candidate.retention_until = None
    candidate.updated_at = now
    record = DeletionRecord(
        candidate_id=candidate.id,
        reason=reason,
        action="anonymized",
        fields=sorted(set(fields)),
        created_at=now,
    )
    db.add(record)
    write_audit(
        db,
        actor=actor,
        role=role,
        action="delete",
        resource_type="candidate",
        resource_id=candidate.id,
        detail={"reason": reason, "fields": record.fields},
        created_at=now,
    )
    return record


def withdraw_consent(
    db: Session, candidate: Candidate, *, now: datetime, actor: str
) -> DeletionRecord:
    """Consent withdrawal: immediate deletion (criterion 5)."""
    for consent in db.query(Consent).filter(
        Consent.candidate_id == candidate.id,
        Consent.withdrawn_at.is_(None),
    ):
        consent.withdrawn_at = now
    return delete_candidate_pii(
        db, candidate, reason="consent_withdrawn", now=now, actor=actor,
        role="candidate",
    )


def run_retention(db: Session, *, now: datetime | None = None) -> dict:
    """One retention pass. Returns counts per rule (for the audit detail
    and the API response)."""
    now = now or _utcnow()
    cfg = get_config(db)
    counts = {"rejected": 0, "transcript": 0, "minor": 0}

    # Minors: 24h after creation, full PII deletion.
    minor_cutoff = now - timedelta(hours=cfg["minor_hours"])
    minors = (
        db.query(Candidate)
        .filter(Candidate.is_minor.is_(True))
        .filter(Candidate.status != "anonymized")
        .filter(Candidate.created_at <= minor_cutoff)
        .all()
    )
    for cand in minors:
        delete_candidate_pii(db, cand, reason="minor_24h", now=now)
        counts["minor"] += 1

    # Rejected candidates: 90 days after last update.
    rejected_cutoff = now - timedelta(days=cfg["rejected_days"])
    rejected = (
        db.query(Candidate)
        .filter(Candidate.status == "rejected")
        .filter(Candidate.updated_at <= rejected_cutoff)
        .all()
    )
    for cand in rejected:
        delete_candidate_pii(db, cand, reason="retention_expired", now=now)
        counts["rejected"] += 1

    # Transcripts: 30 days after creation (orphaned ones included).
    tr_cutoff = now - timedelta(days=cfg["transcript_days"])
    old_transcripts = (
        db.query(Transcript).filter(Transcript.created_at <= tr_cutoff).all()
    )
    for tr in old_transcripts:
        db.delete(tr)
        counts["transcript"] += 1
        db.add(
            DeletionRecord(
                candidate_id=tr.candidate_id,
                reason="retention_expired",
                action="deleted",
                fields=["transcript"],
                created_at=now,
            )
        )

    write_audit(
        db,
        actor="retention-job",
        role="system",
        action="retention_run",
        resource_type="retention",
        detail=counts,
        created_at=now,
    )
    return counts
