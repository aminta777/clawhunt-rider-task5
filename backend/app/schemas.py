"""Pydantic request/response models. Responses never carry plaintext PII
except the detokenize response (audited, permission-gated) and the
rights-request export (audited, permission-gated)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str


class ErrorResponse(BaseModel):
    code: str
    message: str


# ---- vault ------------------------------------------------------------


class TokenizeRequest(BaseModel):
    type: str = Field(description="name | phone | id_card | bank_card | address")
    value: str
    candidate_id: str | None = None


class TokenizeResponse(BaseModel):
    token: str
    key_version: int
    masked: str


class DetokenizeRequest(BaseModel):
    token: str
    reason: str = ""


class DetokenizeResponse(BaseModel):
    value: str
    field_type: str
    key_version: int
    masked: str


class RotateResponse(BaseModel):
    new_version: int
    versions: list[int]


class KeyInfoResponse(BaseModel):
    current_version: int
    versions: list[int]


class VaultStatsResponse(BaseModel):
    total_tokens: int
    by_type: dict[str, int]
    key_versions: list[int]
    current_key_version: int


# ---- redact -----------------------------------------------------------


class RedactRequest(BaseModel):
    text: str


class RedactMappingItem(BaseModel):
    placeholder: str
    type: str
    type_label: str
    value: str


class RedactResponse(BaseModel):
    redacted_text: str
    mapping: list[RedactMappingItem]


class RefillRequest(BaseModel):
    redacted_text: str
    mapping: list[RedactMappingItem]


class RefillResponse(BaseModel):
    text: str


# ---- candidates -------------------------------------------------------


class CandidateRow(BaseModel):
    id: str
    name_masked: str | None
    phone_masked: str | None
    name_token: str | None
    phone_token: str | None
    birth_ym: str | None
    area_text: str | None
    job_type: str | None
    station_id: str
    city: str
    status: str
    is_minor: bool
    consent_version: str | None
    retention_until: str | None
    created_at: str
    updated_at: str


class CandidateListResponse(BaseModel):
    candidates: list[CandidateRow]
    total: int


# ---- audit ------------------------------------------------------------


class AuditRow(BaseModel):
    seq: int
    actor: str
    role: str
    action: str
    resource_type: str
    resource_id: str | None
    detail: dict | None
    created_at: str


class AuditListResponse(BaseModel):
    entries: list[AuditRow]
    total: int


class AuditVerifyResponse(BaseModel):
    ok: bool
    checked: int
    first_bad_seq: int | None
    reason: str | None


class AuditAlert(BaseModel):
    actor: str
    action: str
    count_last_hour: int
    threshold: int
    flagged: bool


class AuditAlertsResponse(BaseModel):
    alerts: list[AuditAlert]
    threshold: int
    window_hours: int


# ---- retention --------------------------------------------------------


class RetentionRunRequest(BaseModel):
    now: str | None = None  # ISO datetime; test fast-forward only


class RetentionRunResponse(BaseModel):
    rejected: int
    transcript: int
    minor: int


class RetentionConfigResponse(BaseModel):
    config: dict[str, int]


class RetentionConfigUpdate(BaseModel):
    config: dict[str, int]


class DeletionRow(BaseModel):
    id: str
    candidate_id: str
    reason: str
    action: str
    fields: list[str]
    created_at: str


class DeletionListResponse(BaseModel):
    records: list[DeletionRow]
    total: int


# ---- consent & rights -------------------------------------------------


class ConsentRow(BaseModel):
    id: str
    candidate_id: str
    version: str
    channel: str
    granted_at: str
    withdrawn_at: str | None


class WithdrawResponse(BaseModel):
    candidate_id: str
    deleted_fields: list[str]
    deletion_record_id: str


class RightsRequestCreate(BaseModel):
    candidate_id: str
    request_type: str = Field(description="view | correct | delete | export")
    channel: str = "h5"
    detail: dict | None = None


class RightsRequestRow(BaseModel):
    id: str
    candidate_id: str
    request_type: str
    status: str
    channel: str
    created_at: str
    due_at: str
    completed_at: str | None
    overdue: bool


class RightsRequestUpdate(BaseModel):
    status: str = Field(description="in_progress | done | rejected")


class DashboardSummary(BaseModel):
    vault: VaultStatsResponse
    audit_total: int
    audit_last_24h: int
    retention_config: dict[str, int]
    pending_deletions: int
    rights_pending: int
    rights_overdue: int
    candidates_total: int
    candidates_anonymized: int
