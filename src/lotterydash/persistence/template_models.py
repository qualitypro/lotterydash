"""Immutable playslip template repository models."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
import json

from .repository_models import encode_document


@dataclass(frozen=True, slots=True)
class TemplateSummary:
    template_id: UUID
    game_id: int | None
    code: str
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class TemplateSnapshot:
    summary: TemplateSummary
    metadata_bytes: bytes

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)


@dataclass(frozen=True, slots=True)
class TemplateVersionSummary:
    template_version_id: UUID
    template_id: UUID
    version_number: int
    paper_width_mm: Decimal | None
    paper_height_mm: Decimal | None
    scan_width_px: int | None
    scan_height_px: int | None
    scan_dpi: Decimal | None
    orientation: str
    dimensions_verified: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TemplateVersionSnapshot:
    summary: TemplateVersionSummary
    slip_corners_bytes: bytes
    source_document_bytes: bytes
    source_checksum: str | None

    @property
    def slip_corners(self) -> dict[str, Any]:
        return json.loads(self.slip_corners_bytes)

    @property
    def source_document(self) -> dict[str, Any]:
        return json.loads(self.source_document_bytes)
