"""Immutable historical calibration measurements."""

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
class MeasurementSnapshot:
    measurement_id: int
    run_id: UUID
    mapping_revision_id: UUID
    field_id: UUID
    field_key: str
    panel_index: int | None
    sample_number: int
    expected_x_mm: Decimal
    expected_y_mm: Decimal
    measured_x_mm: Decimal
    measured_y_mm: Decimal
    error_x_mm: Decimal
    error_y_mm: Decimal
    confidence: float | Decimal | None
    metadata_bytes: bytes
    created_at: datetime

    @classmethod
    def from_row(cls, row):
        require(
            type(row["id"]) is int and row["id"] > 0,
            "Invalid measurement identifier",
        )

        for key in (
            "run_id", "mapping_revision_id", "field_id"
        ):
            require_uuid(row[key], key)

        require_text(row["field_key"], "field key")

        panel = row["panel_index"]

        require(
            panel is None or (
                type(panel) is int and panel >= 0
            ),
            "Invalid panel index",
        )

        require(
            type(row["sample_number"]) is int
            and row["sample_number"] > 0,
            "Invalid sample number",
        )

        for key in (
            "expected_x_mm", "expected_y_mm",
            "measured_x_mm", "measured_y_mm",
            "error_x_mm", "error_y_mm",
        ):
            require_decimal(row[key], key)

        require(
            row["measured_x_mm"] - row["expected_x_mm"]
            == row["error_x_mm"],
            "Horizontal measurement error mismatch",
        )

        require(
            row["measured_y_mm"] - row["expected_y_mm"]
            == row["error_y_mm"],
            "Vertical measurement error mismatch",
        )

        confidence = row["confidence"]

        if confidence is not None:
            require(
                isinstance(confidence, (int, float, Decimal))
                and not isinstance(confidence, bool)
                and math.isfinite(confidence)
                and 0 <= confidence <= 1,
                "Invalid measurement confidence",
            )

        require_timestamp(
            row["created_at"], "measurement creation time"
        )

        return cls(
            measurement_id=row["id"],
            run_id=row["run_id"],
            mapping_revision_id=row["mapping_revision_id"],
            field_id=row["field_id"],
            field_key=row["field_key"],
            panel_index=panel,
            sample_number=row["sample_number"],
            expected_x_mm=row["expected_x_mm"],
            expected_y_mm=row["expected_y_mm"],
            measured_x_mm=row["measured_x_mm"],
            measured_y_mm=row["measured_y_mm"],
            error_x_mm=row["error_x_mm"],
            error_y_mm=row["error_y_mm"],
            confidence=confidence,
            metadata_bytes=freeze_document(row["metadata"]),
            created_at=row["created_at"],
        )

    @property
    def metadata(self):
        return json.loads(self.metadata_bytes)

    @property
    def radial_error_mm(self):
        return math.hypot(
            float(self.error_x_mm),
            float(self.error_y_mm),
        )


@dataclass(frozen=True, slots=True)
class CalibrationRunSnapshot:
    run_id: UUID
    profile_id: UUID
    mapping_revision_id: UUID
    run_name: str
    status: str
    expected_field_count: int
    measured_field_count: int
    max_error_mm: Decimal | float | None
    rms_error_mm: Decimal | float | None
    source_document_bytes: bytes
    notes: str | None
    started_at: datetime | None
    completed_at: datetime | None

    @classmethod
    def from_row(cls, row):
        for key in (
            "id", "profile_id", "mapping_revision_id"
        ):
            require_uuid(row[key], key)

        require_text(row["run_name"], "run name")

        require(
            row["status"] in {
                "pending", "running", "completed",
                "failed", "cancelled",
            },
            "Invalid calibration run status",
        )

        for key in (
            "expected_field_count", "measured_field_count"
        ):
            require(
                type(row[key]) is int and row[key] >= 0,
                "Invalid run field count",
            )

        require(
            row["measured_field_count"]
            <= row["expected_field_count"],
            "Measured field count exceeds expectation",
        )

        for key in ("max_error_mm", "rms_error_mm"):
            value = row[key]

            if value is not None:
                require(
                    isinstance(value, (int, float, Decimal))
                    and not isinstance(value, bool)
                    and math.isfinite(value)
                    and value >= 0,
                    "Invalid historical error statistic",
                )

        if (
            row["max_error_mm"] is not None
            and row["rms_error_mm"] is not None
        ):
            require(
                row["rms_error_mm"] <= row["max_error_mm"],
                "RMS error exceeds maximum error",
            )

        for key in ("started_at", "completed_at"):
            if row[key] is not None:
                require_timestamp(row[key], key)

        if (
            row["started_at"] is not None
            and row["completed_at"] is not None
        ):
            require(
                row["completed_at"] >= row["started_at"],
                "Invalid calibration run chronology",
            )

        require(
            row["notes"] is None
            or isinstance(row["notes"], str),
            "Invalid run notes",
        )

        return cls(
            run_id=row["id"],
            profile_id=row["profile_id"],
            mapping_revision_id=row["mapping_revision_id"],
            run_name=row["run_name"],
            status=row["status"],
            expected_field_count=row["expected_field_count"],
            measured_field_count=row["measured_field_count"],
            max_error_mm=row["max_error_mm"],
            rms_error_mm=row["rms_error_mm"],
            source_document_bytes=freeze_document(
                row["source_document"]
            ),
            notes=row["notes"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )

    @property
    def source_document(self):
        return json.loads(self.source_document_bytes)


@dataclass(frozen=True, slots=True)
class MeasurementStatistics:
    sample_count: int
    distinct_field_count: int
    maximum_error_mm: float | None
    rms_error_mm: float | None
    mean_error_mm: float | None


@dataclass(frozen=True, slots=True)
class MeasurementInventory:
    run: CalibrationRunSnapshot
    measurements: tuple[MeasurementSnapshot, ...]

    def __post_init__(self):
        require(
            isinstance(self.run, CalibrationRunSnapshot),
            "Invalid calibration run",
        )

        require(
            isinstance(self.measurements, tuple),
            "Measurement collection must be immutable",
        )

        require(
            all(
                isinstance(item, MeasurementSnapshot)
                for item in self.measurements
            ),
            "Invalid measurement snapshot",
        )

        require(
            all(
                item.run_id == self.run.run_id
                and item.mapping_revision_id
                    == self.run.mapping_revision_id
                for item in self.measurements
            ),
            "Cross-run or cross-mapping measurement",
        )

        identities = [
            item.measurement_id for item in self.measurements
        ]

        samples = [
            (item.field_id, item.sample_number)
            for item in self.measurements
        ]

        require(
            len(set(identities)) == len(identities),
            "Duplicate measurement identifier",
        )

        require(
            len(set(samples)) == len(samples),
            "Duplicate field sample",
        )

        require(
            len({
                item.field_id for item in self.measurements
            }) == self.run.measured_field_count,
            "Stored measurement count mismatch",
        )

    @property
    def statistics(self):
        errors = tuple(
            item.radial_error_mm
            for item in self.measurements
        )

        count = len(errors)

        return MeasurementStatistics(
            sample_count=count,
            distinct_field_count=len({
                item.field_id
                for item in self.measurements
            }),
            maximum_error_mm=max(errors) if count else None,
            rms_error_mm=(
                math.sqrt(
                    math.fsum(value * value for value in errors)
                    / count
                ) if count else None
            ),
            mean_error_mm=(
                math.fsum(errors) / count if count else None
            ),
        )

    @property
    def panel_counts(self):
        counts = {}

        for item in self.measurements:
            counts[item.panel_index] = (
                counts.get(item.panel_index, 0) + 1
            )

        return counts

    @property
    def is_complete(self):
        return (
            self.run.expected_field_count > 0
            and self.statistics.distinct_field_count
                == self.run.expected_field_count
        )

    @property
    def represents_verified_residual_error(self):
        # Historical measurements do not establish
        # post-correction physical accuracy.
        return False
