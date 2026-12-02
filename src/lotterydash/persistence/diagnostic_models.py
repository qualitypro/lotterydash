"""Immutable mapping diagnostic and eligibility snapshots."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from typing import Any
import json


@dataclass(frozen=True, slots=True)
class DiagnosticSnapshot:
    diagnostic_id: UUID
    mapping_revision_id: UUID
    field_id: UUID | None
    diagnostic_code: str
    severity: str
    message: str
    measurements_bytes: bytes
    created_at: datetime

    @property
    def measurements(self) -> dict[str, Any]:
        return json.loads(self.measurements_bytes)


@dataclass(frozen=True, slots=True)
class ApprovalSnapshot:
    approval_id: int
    mapping_revision_id: UUID
    decision: str
    approved_by: str | None
    notes: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class MappingEligibility:
    mapping_revision_id: UUID
    eligible: bool
    approval_status: str
    blocking_reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    diagnostic_count: int
    error_count: int
    warning_count: int


@dataclass(frozen=True, slots=True)
class MappingReviewSnapshot:
    mapping_revision_id: UUID
    diagnostics: tuple[DiagnosticSnapshot, ...]
    approvals: tuple[ApprovalSnapshot, ...]
    eligibility: MappingEligibility

    @property
    def latest_approval(self) -> ApprovalSnapshot | None:
        return self.approvals[-1] if self.approvals else None
