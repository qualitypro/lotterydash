"""Immutable field-level calibration snapshots."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID
import json
import math

from .calibration_models import (
    require,
    require_uuid,
    require_text,
    require_decimal,
    require_timestamp,
    freeze_document,
)

from .repository_errors import RepositoryIntegrityError


@dataclass(frozen=True, slots=True)
class FieldOffsetSnapshot:
    offset_id: int
    profile_id: UUID
    mapping_revision_id: UUID
    field_id: UUID
    field_key: str
    field_type: str
    panel_index: int | None
    x_offset_mm: Decimal
    y_offset_mm: Decimal
    is_measured: bool
    confidence: Decimal | float | None
    metadata_bytes: bytes
    created_at: datetime

    @classmethod
    def from_row(cls, row):
        require(
            type(row["id"]) is int
            and row["id"] > 0,
            "Invalid offset identifier",
        )

        for key in (
            "profile_id",
            "mapping_revision_id",
            "field_id",
        ):
            require_uuid(row[key], key)

        require_text(row["field_key"], "field key")
        require_text(row["field_type"], "field type")

        panel_index = row["panel_index"]

        require(
            panel_index is None
            or (
                type(panel_index) is int
                and panel_index >= 0
            ),
            "Invalid panel index",
        )

        require_decimal(
            row["x_offset_mm"], "horizontal offset"
        )

        require_decimal(
            row["y_offset_mm"], "vertical offset"
        )

        require(
            type(row["is_measured"]) is bool,
            "Invalid measurement provenance",
        )

        confidence = row["confidence"]

        if confidence is not None:
            require(
                isinstance(
                    confidence, (Decimal, float, int)
                )
                and not isinstance(confidence, bool)
                and math.isfinite(confidence)
                and 0 <= confidence <= 1,
                "Invalid offset confidence",
            )

        require_timestamp(
            row["created_at"], "offset creation time"
        )

        return cls(
            offset_id=row["id"],
            profile_id=row["profile_id"],
            mapping_revision_id=row["mapping_revision_id"],
            field_id=row["field_id"],
            field_key=row["field_key"],
            field_type=row["field_type"],
            panel_index=panel_index,
            x_offset_mm=row["x_offset_mm"],
            y_offset_mm=row["y_offset_mm"],
            is_measured=row["is_measured"],
            confidence=confidence,
            metadata_bytes=freeze_document(
                row["metadata"]
            ),
            created_at=row["created_at"],
        )

    @property
    def metadata(self):
        return json.loads(self.metadata_bytes)

    @property
    def is_global(self):
        return self.panel_index is None


@dataclass(frozen=True, slots=True)
class OffsetInventory:
    profile_id: UUID
    mapping_revision_id: UUID
    offsets: tuple[FieldOffsetSnapshot, ...]
    expected_field_keys: tuple[str, ...]

    def __post_init__(self):
        require_uuid(self.profile_id, "profile identifier")

        require_uuid(
            self.mapping_revision_id,
            "mapping identifier",
        )

        require(
            isinstance(self.offsets, tuple),
            "Offset collection must be immutable",
        )

        require(
            isinstance(self.expected_field_keys, tuple),
            "Expected field inventory must be immutable",
        )

        require(
            all(
                isinstance(item, FieldOffsetSnapshot)
                for item in self.offsets
            ),
            "Invalid offset snapshot",
        )

        for key in self.expected_field_keys:
            require_text(key, "expected field key")

        keys = [item.field_key for item in self.offsets]

        require(
            len(set(keys)) == len(keys),
            "Duplicate offset field key",
        )

        require(
            len({
                item.field_id for item in self.offsets
            }) == len(self.offsets),
            "Duplicate offset field identity",
        )

        require(
            len({
                item.offset_id for item in self.offsets
            }) == len(self.offsets),
            "Duplicate offset record identity",
        )

        require(
            len(set(self.expected_field_keys))
            == len(self.expected_field_keys),
            "Duplicate expected field key",
        )

        require(
            all(
                item.profile_id == self.profile_id
                and item.mapping_revision_id
                    == self.mapping_revision_id
                for item in self.offsets
            ),
            "Cross-profile or cross-mapping offset",
        )

        require(
            set(keys).issubset(
                self.expected_field_keys
            ),
            "Unexpected calibration field",
        )

    @property
    def field_count(self):
        return len(self.offsets)

    @property
    def expected_field_count(self):
        return len(self.expected_field_keys)

    @property
    def missing_field_keys(self):
        return tuple(sorted(
            set(self.expected_field_keys)
            - {
                item.field_key
                for item in self.offsets
            }
        ))

    @property
    def is_complete(self):
        return (
            self.expected_field_count > 0
            and not self.missing_field_keys
        )

    @property
    def measured_count(self):
        return sum(
            item.is_measured for item in self.offsets
        )

    @property
    def global_count(self):
        return sum(
            item.is_global for item in self.offsets
        )

    @property
    def panel_counts(self):
        counts = {}

        for item in self.offsets:
            key = item.panel_index

            counts[key] = counts.get(key, 0) + 1

        return counts

    @property
    def corrections(self):
        return {
            item.field_key: (
                item.x_offset_mm,
                item.y_offset_mm,
            )
            for item in self.offsets
        }

    def require_complete(self):
        if not self.is_complete:
            raise RepositoryIntegrityError(
                "Incomplete calibration field coverage"
            )

        return self
