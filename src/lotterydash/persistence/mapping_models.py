"""Immutable physical and logical mapping snapshots."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID
from typing import Any
import json

from .repository_models import MappingSummary


@dataclass(frozen=True, slots=True)
class PanelSnapshot:
    panel_id: UUID
    mapping_revision_id: UUID
    panel_index: int
    label: str | None
    x: float
    y: float
    width: float
    height: float
    metadata_bytes: bytes

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)


@dataclass(frozen=True, slots=True)
class LogicalFieldSnapshot:
    logical_mapping_id: UUID
    field_id: UUID
    logical_key: str
    logical_value_bytes: bytes
    number_pool_id: int | None
    selection_position: int | None
    metadata_bytes: bytes

    @property
    def logical_value(self) -> Any:
        return json.loads(self.logical_value_bytes)

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)


@dataclass(frozen=True, slots=True)
class PhysicalFieldSnapshot:
    field_id: UUID
    mapping_revision_id: UUID
    panel_id: UUID | None
    field_key: str
    field_type: str
    label: str | None
    x: float
    y: float
    width: float | None
    height: float | None
    confidence: float | None
    is_enabled: bool
    metadata_bytes: bytes
    logical_mappings: tuple[LogicalFieldSnapshot, ...]

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)


@dataclass(frozen=True, slots=True)
class MappingSnapshot:
    summary: MappingSummary
    parent_revision_id: UUID | None
    mapping_method: str
    algorithm_version: str | None
    source_document_bytes: bytes
    source_checksum: str | None
    metadata_bytes: bytes
    created_at: datetime
    panels: tuple[PanelSnapshot, ...]
    fields: tuple[PhysicalFieldSnapshot, ...]

    @property
    def source_document(self) -> dict[str, Any]:
        return json.loads(self.source_document_bytes)

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)

    @property
    def global_fields(self) -> tuple[PhysicalFieldSnapshot, ...]:
        return tuple(
            field for field in self.fields
            if field.panel_id is None
        )

    def fields_for_panel(
        self, panel_id: UUID
    ) -> tuple[PhysicalFieldSnapshot, ...]:
        return tuple(
            field for field in self.fields
            if field.panel_id == panel_id
        )

    def field_by_key(
        self, field_key: str
    ) -> PhysicalFieldSnapshot:
        for field in self.fields:
            if field.field_key == field_key:
                return field
        raise KeyError(field_key)

    @property
    def positions(self) -> dict[str, tuple[float, float]]:
        return {
            field.field_key: (field.x, field.y)
            for field in self.fields
        }
