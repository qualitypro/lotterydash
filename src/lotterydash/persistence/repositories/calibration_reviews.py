"""Read-only calibration review with explicit production gates."""

from dataclasses import dataclass
from uuid import UUID

from ..calibration_policy import (
    CalibrationEvidence,
    CalibrationEligibility,
    evaluate_calibration,
)

from ..repository_errors import (
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)

from ..calibrated_coordinates import load_calibrated_positions

from ..coordinate_models import (
    PageGeometry,
    CalibratedFieldPosition,
    CoordinateSnapshot,
)

from .coordinates import PostgresCoordinateRepository
from .diagnostics import PostgresDiagnosticRepository
from .calibration import validate_uuid


@dataclass(frozen=True, slots=True)
class CalibrationReview:
    evidence: CalibrationEvidence
    eligibility: CalibrationEligibility
    historical_run_count: int
    historical_sample_count: int
    mapping_blocking_reasons: tuple[str, ...]
    residual_verification_supported: bool

    def require_eligible(self):
        return self.eligibility.require_eligible()


class PostgresCalibrationReviewRepository(
    PostgresCoordinateRepository
):
    """Review stored calibration without authorizing printing.

    Historical measurements are deliberately excluded from
    residual verification. No authenticated residual evidence
    or approved tolerance registry has been implemented yet.
    """

    def get_calibration_review(
        self,
        profile_id,
        *,
        expected_printer_id,
    ):
        validate_uuid(profile_id, "profile identifier")
        validate_uuid(
            expected_printer_id,
            "expected printer identifier",
        )

        with self._read() as conn:
            profile = conn.execute("""
                SELECT
                    c.*,
                    p.is_active AS printer_active,
                    t.dimensions_verified,
                    t.paper_width_mm,
                    t.paper_height_mm,
                    m.metadata AS mapping_metadata,
                    template.is_active AS template_active
                FROM printing.calibration_profiles c
                JOIN printing.printers p
                  ON p.id = c.printer_id
                JOIN playslip.template_versions t
                  ON t.id = c.template_version_id
                JOIN playslip.templates template
                  ON template.id = t.template_id
                JOIN playslip.mapping_revisions m
                  ON m.id = c.mapping_revision_id
                 AND m.template_version_id = t.id
                WHERE c.id = %s
            """, (profile_id,)).fetchone()

            if profile is None:
                raise RecordNotFoundError(
                    "Unknown calibration profile"
                )

            mapping_id = profile["mapping_revision_id"]

            fields = conn.execute("""
                SELECT
                    f.id,
                    f.field_key,
                    f.is_enabled,
                    p.panel_index,
                    EXISTS (
                        SELECT 1
                        FROM playslip.field_mappings fm
                        WHERE fm.field_id = f.id
                    ) AS has_logical_mapping
                FROM playslip.fields f
                LEFT JOIN playslip.panels p
                  ON p.id = f.panel_id
                 AND p.mapping_revision_id =
                     f.mapping_revision_id
                WHERE f.mapping_revision_id = %s
                ORDER BY f.field_key
            """, (mapping_id,)).fetchall()

            if not fields:
                raise RepositoryIntegrityError(
                    "Empty calibration mapping"
                )

            offsets = conn.execute("""
                SELECT field_id, mapping_revision_id
                FROM printing.field_offsets
                WHERE profile_id = %s
            """, (profile_id,)).fetchall()

            expected_ids = {f["id"] for f in fields}
            offset_ids = {o["field_id"] for o in offsets}

            if (
                len(offset_ids) != len(offsets)
                or not offset_ids <= expected_ids
                or any(
                    o["mapping_revision_id"] != mapping_id
                    for o in offsets
                )
            ):
                raise RepositoryIntegrityError(
                    "Invalid calibration offset association"
                )

            complete_offsets = offset_ids == expected_ids

            approval = conn.execute("""
                SELECT decision, approved_by
                FROM playslip.mapping_approvals
                WHERE mapping_revision_id = %s
                ORDER BY id DESC
                LIMIT 1
            """, (mapping_id,)).fetchone()

            diagnostics = conn.execute("""
                SELECT severity
                FROM playslip.mapping_diagnostics
                WHERE mapping_revision_id = %s
            """, (mapping_id,)).fetchall()

            mapping_reasons = []

            if (
                approval is None
                or approval["decision"] != "approved"
            ):
                mapping_reasons.append(
                    "mapping_not_approved"
                )
            elif not (
                isinstance(approval["approved_by"], str)
                and approval["approved_by"].strip()
            ):
                raise RepositoryIntegrityError(
                    "Approved mapping has no reviewer"
                )

            if not profile["template_active"]:
                mapping_reasons.append(
                    "template_inactive"
                )

            if not profile["dimensions_verified"]:
                mapping_reasons.append(
                    "physical_dimensions_unverified"
                )

            if profile["mapping_metadata"].get(
                "coordinate_verification"
            ) != "verified":
                mapping_reasons.append(
                    "coordinates_unverified"
                )

            enabled = [
                field for field in fields
                if field["is_enabled"]
            ]

            if not enabled:
                mapping_reasons.append(
                    "mapping_has_no_enabled_fields"
                )

            if any(
                not field["has_logical_mapping"]
                for field in enabled
            ):
                mapping_reasons.append(
                    "enabled_field_without_logical_mapping"
                )

            if any(
                item["severity"] == "error"
                for item in diagnostics
            ):
                mapping_reasons.append(
                    "error_diagnostics_present"
                )

            # This adapter supports only the accepted legacy
            # Pass 7 transformation, not arbitrary profiles.
            if (
                profile["source_checksum"] !=
                "a7f325cc90506de810e0d2dc62f00b84606"
                "db37397e314f623173a310cf3f849"
                or profile["coordinate_system"] != "physical_mm"
                or profile["x_offset_mm"] != 0
                or profile["y_offset_mm"] != 0
                or profile["x_scale"] != 1
                or profile["y_scale"] != 1
                or profile["rotation_degrees"] != 0
                or profile["metadata"].get("mark_shape")
                    != "square"
                or float(profile["mark_diameter_mm"]) != 1.7
                or float(
                    profile["metadata"].get("mark_side_mm", 0)
                ) != 1.7
            ):
                raise RepositoryIntegrityError(
                    "Unsupported calibration transformation"
                )

            geometry = PageGeometry(
                width_mm=3.25 * 25.4,
                height_mm=8.5 * 25.4,
                mark_side_mm=1.7,
                dimensions_verified=profile[
                    "dimensions_verified"
                ],
            )

            for key, nominal in (
                ("paper_width_mm", geometry.width_mm),
                ("paper_height_mm", geometry.height_mm),
            ):
                value = profile[key]

                if value is None:
                    if geometry.dimensions_verified:
                        raise RepositoryIntegrityError(
                            "Verified dimensions are missing"
                        )
                elif abs(float(value) - nominal) > 1e-8:
                    raise RepositoryIntegrityError(
                        "Physical geometry mismatch"
                    )

            coordinates_complete = False
            mark_bounds_valid = False

            if complete_offsets:
                positions = load_calibrated_positions(
                    conn, profile_id
                )

                coordinates_complete = (
                    set(positions)
                    == {f["field_key"] for f in fields}
                )

                if coordinates_complete:
                    snapshot = CoordinateSnapshot(
                        profile_id=profile_id,
                        printer_id=profile["printer_id"],
                        mapping_revision_id=mapping_id,
                        template_version_id=profile[
                            "template_version_id"
                        ],
                        geometry=geometry,
                        fields=tuple(
                            CalibratedFieldPosition(
                                field_id=f["id"],
                                field_key=f["field_key"],
                                panel_index=f["panel_index"],
                                x_points=float(
                                    positions[f["field_key"]][0]
                                ),
                                y_points=float(
                                    positions[f["field_key"]][1]
                                ),
                            )
                            for f in fields
                        ),
                        calibration_verified=profile[
                            "is_verified"
                        ],
                    )

                    mark_bounds_valid = (
                        not snapshot.mark_boundary_violations
                    )

            history = conn.execute("""
                SELECT
                    count(DISTINCT r.id) AS runs,
                    count(m.id) AS samples
                FROM printing.calibration_runs r
                LEFT JOIN printing.calibration_measurements m
                  ON m.run_id = r.id
                 AND m.mapping_revision_id =
                     r.mapping_revision_id
                WHERE r.profile_id = %s
                  AND r.mapping_revision_id = %s
            """, (profile_id, mapping_id)).fetchone()

            evidence = CalibrationEvidence(
                profile_id=profile_id,
                mapping_revision_id=mapping_id,
                printer_id=profile["printer_id"],
                mapping_eligible=not mapping_reasons,
                printer_active=profile["printer_active"],
                printer_identity_matches=(
                    profile["printer_id"]
                    == expected_printer_id
                ),
                physical_dimensions_verified=profile[
                    "dimensions_verified"
                ],
                profile_verified=profile["is_verified"],
                offset_coverage_complete=complete_offsets,
                coordinates_complete=coordinates_complete,
                mark_bounds_valid=mark_bounds_valid,
                expected_field_count=len(fields),

                # No authenticated residual verification
                # workflow exists. Never infer approval from
                # historical samples or metadata flags.
                residual_field_count=0,
                residual_evidence_verified=False,
                residual_identity_matches=False,
                residual_maximum_mm=None,
                residual_rms_mm=None,
                tolerance_policy_verified=False,
                maximum_tolerance_mm=None,
                rms_tolerance_mm=None,
            )

            return CalibrationReview(
                evidence=evidence,
                eligibility=evaluate_calibration(evidence),
                historical_run_count=history["runs"],
                historical_sample_count=history["samples"],
                mapping_blocking_reasons=tuple(mapping_reasons),
                residual_verification_supported=False,
            )

    def get_calibration_eligibility(
        self,
        profile_id,
        *,
        expected_printer_id,
    ):
        return self.get_calibration_review(
            profile_id,
            expected_printer_id=expected_printer_id,
        ).eligibility

    def require_calibration_eligible(
        self,
        profile_id,
        *,
        expected_printer_id,
    ):
        return self.get_calibration_eligibility(
            profile_id,
            expected_printer_id=expected_printer_id,
        ).require_eligible()
