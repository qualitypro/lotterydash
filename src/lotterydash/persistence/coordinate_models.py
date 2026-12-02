"""Immutable calibrated physical coordinate snapshots."""

from dataclasses import dataclass
from uuid import UUID
import math

from .calibration_models import (
    require,
    require_uuid,
    require_text,
)

from .repository_errors import (
    RepositoryIntegrityError,
    RecordNotFoundError,
)

POINTS_PER_MM = 72.0 / 25.4


def finite_number(value, label):
    require(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value),
        f"Invalid {label}",
    )


@dataclass(frozen=True, slots=True)
class PageGeometry:
    width_mm: float
    height_mm: float
    mark_side_mm: float
    dimensions_verified: bool

    def __post_init__(self):
        for value, label in (
            (self.width_mm, "page width"),
            (self.height_mm, "page height"),
            (self.mark_side_mm, "mark side"),
        ):
            finite_number(value, label)
            require(value > 0, f"Invalid {label}")

        require(
            self.mark_side_mm
            <= min(self.width_mm, self.height_mm),
            "Mark exceeds page dimensions",
        )

        require(
            type(self.dimensions_verified) is bool,
            "Invalid dimension verification status",
        )

    @property
    def width_points(self):
        return self.width_mm * POINTS_PER_MM

    @property
    def height_points(self):
        return self.height_mm * POINTS_PER_MM

    @property
    def mark_side_points(self):
        return self.mark_side_mm * POINTS_PER_MM


@dataclass(frozen=True, slots=True)
class CalibratedFieldPosition:
    field_id: UUID
    field_key: str
    panel_index: int | None
    x_points: float
    y_points: float

    def __post_init__(self):
        require_uuid(self.field_id, "field identifier")
        require_text(self.field_key, "field key")

        require(
            self.panel_index is None
            or (
                type(self.panel_index) is int
                and self.panel_index >= 0
            ),
            "Invalid panel index",
        )

        finite_number(self.x_points, "horizontal position")
        finite_number(self.y_points, "vertical position")

    @property
    def x_mm(self):
        return self.x_points / POINTS_PER_MM

    @property
    def y_mm(self):
        return self.y_points / POINTS_PER_MM

    @property
    def pdf_position(self):
        return self.x_points, self.y_points

    @property
    def physical_position(self):
        return self.x_mm, self.y_mm


@dataclass(frozen=True, slots=True)
class CoordinateSnapshot:
    profile_id: UUID
    printer_id: UUID
    mapping_revision_id: UUID
    template_version_id: UUID
    geometry: PageGeometry
    fields: tuple[CalibratedFieldPosition, ...]
    calibration_verified: bool

    def __post_init__(self):
        for value, label in (
            (self.profile_id, "profile"),
            (self.printer_id, "printer"),
            (self.mapping_revision_id, "mapping"),
            (self.template_version_id, "template version"),
        ):
            require_uuid(value, label)

        require(
            isinstance(self.geometry, PageGeometry),
            "Invalid page geometry",
        )

        require(
            type(self.calibration_verified) is bool,
            "Invalid calibration verification status",
        )

        require(
            isinstance(self.fields, tuple)
            and bool(self.fields)
            and all(
                isinstance(item, CalibratedFieldPosition)
                for item in self.fields
            ),
            "Invalid coordinate inventory",
        )

        require(
            len({item.field_key for item in self.fields})
            == len(self.fields),
            "Duplicate coordinate field key",
        )

        require(
            len({item.field_id for item in self.fields})
            == len(self.fields),
            "Duplicate coordinate field identity",
        )

        for item in self.fields:
            require(
                0 <= item.x_points <= self.geometry.width_points
                and 0 <= item.y_points
                    <= self.geometry.height_points,
                f"Field center outside page: {item.field_key}",
            )

    @property
    def field_count(self):
        return len(self.fields)

    @property
    def pdf_positions(self):
        return {
            item.field_key: item.pdf_position
            for item in self.fields
        }

    @property
    def physical_positions(self):
        return {
            item.field_key: item.physical_position
            for item in self.fields
        }

    @property
    def panel_counts(self):
        result = {}

        for item in self.fields:
            result[item.panel_index] = (
                result.get(item.panel_index, 0) + 1
            )

        return result

    @property
    def mark_boundary_violations(self):
        half = self.geometry.mark_side_points / 2

        return tuple(
            item.field_key
            for item in self.fields
            if (
                item.x_points - half < 0
                or item.y_points - half < 0
                or item.x_points + half
                    > self.geometry.width_points
                or item.y_points + half
                    > self.geometry.height_points
            )
        )

    def require_mark_bounds(self):
        violations = self.mark_boundary_violations

        if violations:
            raise RepositoryIntegrityError(
                "Mark exceeds page boundary: "
                + ", ".join(violations)
            )

        return self

    def get_field(self, field_key):
        for item in self.fields:
            if item.field_key == field_key:
                return item

        raise RecordNotFoundError(
            f"Unknown calibrated field: {field_key}"
        )
