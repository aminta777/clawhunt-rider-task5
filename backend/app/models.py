"""SQLAlchemy models for the ClawHunt task 5/5 MVP (problem 1804).

Tables:
- stations: id, name, city
- staff_users: demo staff accounts (role + city/station scope). The MVP
  authenticates by static demo Bearer tokens (see rbac.py); production
  replaces this with the real identity provider.
- candidates: contract fields from the shared interface contract v1.
  Real values NEVER live here: name/phone live only as vault tokens.
- vault_items: one row per tokenized field value (AES-256-GCM ciphertext,
  key version recorded so rotation never strands old data).
- audit_log: append-only, hash-chained (see audit.py).
- consents: consent version / time / channel per candidate.
- rights_requests: view / correct / delete / export requests + SLA due date.
- deletion_records: one row per deletion/anonymisation (retention proof).
- retention_config: per-field retention days (admin-editable, audited).
- transcripts: agent-session transcripts (retention 30 days).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _uuid() -> str:
    return str(uuid.uuid4())


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    city: Mapped[str] = mapped_column(String, nullable=False)
    open_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StaffUser(Base):
    __tablename__ = "staff_users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    # recruiter | station_manager | operator | admin | auditor
    role: Mapped[str] = mapped_column(String, nullable=False)
    # JSON: {"cities": [...], "stations": [...]} — empty list means "all"
    # (only admin/auditor have empty scopes).
    scope_cities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    scope_stations: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    token: Mapped[str] = mapped_column(String, unique=True, nullable=False)


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    # Vault tokens only — never plaintext (contract: name_token, phone_token).
    name_token: Mapped[str | None] = mapped_column(String, nullable=True)
    phone_token: Mapped[str | None] = mapped_column(String, nullable=True)
    birth_ym: Mapped[str | None] = mapped_column(String, nullable=True)  # YYYY-MM
    area_text: Mapped[str | None] = mapped_column(String, nullable=True)
    job_type: Mapped[str | None] = mapped_column(String, nullable=True)
    has_ebike: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    start_text: Mapped[str | None] = mapped_column(String, nullable=True)
    experience_text: Mapped[str | None] = mapped_column(String, nullable=True)
    health_cert: Mapped[str | None] = mapped_column(String, nullable=True)
    source_channel: Mapped[str | None] = mapped_column(String, nullable=True)
    station_id: Mapped[str] = mapped_column(String, nullable=False)
    city: Mapped[str] = mapped_column(String, nullable=False)
    # new|collecting|complete|booked|interviewed|hired|rejected|handoff|withdrawn
    status: Mapped[str] = mapped_column(String, nullable=False, default="new")
    is_minor: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_version: Mapped[str | None] = mapped_column(String, nullable=True)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    retention_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    vault_items: Mapped[list["VaultItem"]] = relationship(
        back_populates="candidate"
    )
    transcripts: Mapped[list["Transcript"]] = relationship(
        back_populates="candidate"
    )


class VaultItem(Base):
    __tablename__ = "vault_items"

    # token is the primary key: "tok_v<version>_<base64url(nonce+ciphertext)>"
    token: Mapped[str] = mapped_column(String, primary_key=True)
    # name | phone | id_card | bank_card | address
    field_type: Mapped[str] = mapped_column(String, nullable=False)
    # AES-256-GCM ciphertext bytes (nonce || ciphertext+tag), base64url.
    ciphertext_b64: Mapped[str] = mapped_column(Text, nullable=False)
    # Masked display value (e.g. 138****8000 / 王**) stored at tokenize
    # time, so list views never need to decrypt to show a mask.
    masked: Mapped[str] = mapped_column(String, nullable=False, default="****")
    key_version: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("candidates.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    candidate: Mapped["Candidate | None"] = relationship(
        back_populates="vault_items"
    )


class AuditLog(Base):
    __tablename__ = "audit_log"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    # view | detokenize | tokenize | create | update | delete | export |
    # config_change | consent_withdraw | retention_run | auth_denied
    action: Mapped[str] = mapped_column(String, nullable=False)
    resource_type: Mapped[str] = mapped_column(String, nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String, nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    prev_hash: Mapped[str] = mapped_column(String, nullable=False)
    entry_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Consent(Base):
    __tablename__ = "consents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    candidate_id: Mapped[str] = mapped_column(
        String, ForeignKey("candidates.id"), nullable=False
    )
    version: Mapped[str] = mapped_column(String, nullable=False)
    # 扫码 | 电话 | 线下 | h5
    channel: Mapped[str] = mapped_column(String, nullable=False)
    granted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RightsRequest(Base):
    __tablename__ = "rights_requests"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    candidate_id: Mapped[str] = mapped_column(
        String, ForeignKey("candidates.id"), nullable=False
    )
    # view | correct | delete | export
    request_type: Mapped[str] = mapped_column(String, nullable=False)
    # pending | in_progress | done | rejected
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    channel: Mapped[str] = mapped_column(String, nullable=False)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DeletionRecord(Base):
    __tablename__ = "deletion_records"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    candidate_id: Mapped[str] = mapped_column(String, nullable=False)
    # retention_expired | consent_withdrawn | minor_24h | rights_request
    reason: Mapped[str] = mapped_column(String, nullable=False)
    # deleted | anonymized
    action: Mapped[str] = mapped_column(String, nullable=False)
    fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class RetentionConfig(Base):
    __tablename__ = "retention_config"

    # e.g. "rejected_days", "transcript_days", "minor_hours"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    candidate_id: Mapped[str] = mapped_column(
        String, ForeignKey("candidates.id"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(String, nullable=False)
    # Redacted text only — raw text is never stored (contract: redact
    # before it reaches the model, and before it is persisted).
    text_redacted: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    candidate: Mapped["Candidate"] = relationship(back_populates="transcripts")
