"""Fail-closed calibration production eligibility policy."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from .repository_errors import (
    ProductionGateError,
    RepositoryIntegrityError,
)


def require(condition, message):
    if not condition:
        raise RepositoryIntegrityError(message)


def valid_decimal(value):
    return (
        isinstance(value, Decimal)
        and value.is_finite()
        and value >= 0
    )


@dataclass(frozen=True, slots=True)
class CalibrationEvidence:
    profile_id: UUID
    mapping_revision_id: UUID
    printer_id: UUID

    mapping_eligible: bool
    printer_active: bool
    printer_identity_matches: bool
    physical_dimensions_verified: bool
    profile_verified: bool
    offset_coverage_complete: bool
    coordinates_complete: bool
    mark_bounds_valid: bool

    expected_field_count: int
    residual_field_count: int

    residual_evidence_verified: bool
    residual_identity_matches: bool
    residual_maximum_mm: Decimal | None
    residual_rms_mm: Decimal | None

    tolerance_policy_verified: bool
    maximum_tolerance_mm: Decimal | None
    rms_tolerance_mm: Decimal | None

    def __post_init__(self):
        for name in (
            "profile_id",
            "mapping_revision_id",
            "printer_id",
        ):
            require(
                isinstance(getattr(self, name), UUID),
                f"Invalid {name}",
            )

        for name in (
            "mapping_eligible",
            "printer_active",
            "printer_identity_matches",
            "physical_dimensions_verified",
            "profile_verified",
            "offset_coverage_complete",
            "coordinates_complete",
            "mark_bounds_valid",
            "residual_evidence_verified",
            "residual_identity_matches",
            "tolerance_policy_verified",
        ):
            require(
                type(getattr(self, name)) is bool,
                f"Invalid {name}",
            )

        require(
            type(self.expected_field_count) is int
            and self.expected_field_count > 0,
            "Invalid expected field count",
        )

        require(
            type(self.residual_field_count) is int
            and 0 <= self.residual_field_count
                <= self.expected_field_count,
            "Invalid residual field count",
        )

        for name in (
            "residual_maximum_mm",
            "residual_rms_mm",
            "maximum_tolerance_mm",
            "rms_tolerance_mm",
        ):
            value = getattr(self, name)

            require(
                value is None or valid_decimal(value),
                f"Invalid {name}",
            )

        if (
            self.residual_maximum_mm is not None
            and self.residual_rms_mm is not None
        ):
            require(
                self.residual_rms_mm
                <= self.residual_maximum_mm,
                "Residual RMS exceeds maximum",
            )


@dataclass(frozen=True, slots=True)
class CalibrationEligibility:
    profile_id: UUID
    mapping_revision_id: UUID
    printer_id: UUID
    eligible: bool
    blocking_reasons: tuple[str, ...]

    def require_eligible(self):
        if not self.eligible or self.blocking_reasons:
            raise ProductionGateError(
                "Calibration is not production eligible: "
                + ", ".join(self.blocking_reasons)
            )

        return self


def evaluate_calibration(evidence):
    require(
        isinstance(evidence, CalibrationEvidence),
        "Invalid calibration evidence",
    )

    reasons = []

    requirements = (
        (
            evidence.mapping_eligible,
            "mapping_not_eligible",
        ),
        (
            evidence.printer_active,
            "printer_inactive",
        ),
        (
            evidence.printer_identity_matches,
            "printer_identity_mismatch",
        ),
        (
            evidence.physical_dimensions_verified,
            "physical_dimensions_unverified",
        ),
        (
            evidence.profile_verified,
            "calibration_profile_unverified",
        ),
        (
            evidence.offset_coverage_complete,
            "incomplete_offset_coverage",
        ),
        (
            evidence.coordinates_complete,
            "incomplete_coordinate_coverage",
        ),
        (
            evidence.mark_bounds_valid,
            "mark_boundary_violation",
        ),
        (
            evidence.residual_evidence_verified,
            "residual_evidence_unverified",
        ),
        (
            evidence.residual_identity_matches,
            "residual_identity_unverified",
        ),
        (
            evidence.residual_field_count
            == evidence.expected_field_count,
            "incomplete_residual_coverage",
        ),
        (
            evidence.residual_maximum_mm is not None
            and evidence.residual_rms_mm is not None,
            "residual_statistics_unavailable",
        ),
        (
            evidence.tolerance_policy_verified,
            "tolerance_policy_unverified",
        ),
        (
            evidence.maximum_tolerance_mm is not None
            and evidence.rms_tolerance_mm is not None
            and evidence.maximum_tolerance_mm > 0
            and evidence.rms_tolerance_mm > 0,
            "approved_tolerances_unavailable",
        ),
    )

    for satisfied, reason in requirements:
        if not satisfied:
            reasons.append(reason)

    if (
        evidence.residual_maximum_mm is not None
        and evidence.maximum_tolerance_mm is not None
        and evidence.residual_maximum_mm
            > evidence.maximum_tolerance_mm
    ):
        reasons.append("maximum_residual_exceeds_tolerance")

    if (
        evidence.residual_rms_mm is not None
        and evidence.rms_tolerance_mm is not None
        and evidence.residual_rms_mm
            > evidence.rms_tolerance_mm
    ):
        reasons.append("rms_residual_exceeds_tolerance")

    return CalibrationEligibility(
        profile_id=evidence.profile_id,
        mapping_revision_id=evidence.mapping_revision_id,
        printer_id=evidence.printer_id,
        eligible=not reasons,
        blocking_reasons=tuple(reasons),
    )
