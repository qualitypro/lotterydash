"""Fail-closed mapping eligibility policy.

Mapping eligibility is necessary but not sufficient for printing.
Game rules, calibration, project revision and print authorization
must be evaluated independently by the printing service.
"""

from .diagnostic_models import MappingEligibility
from .repository_errors import ProductionGateError


def evaluate_mapping(
    mapping,
    *,
    diagnostics,
    approvals,
    template_active,
    dimensions_verified,
    coordinate_verification,
):
    reasons = []
    warnings = []

    latest = approvals[-1] if approvals else None
    status = latest.decision if latest else "pending"

    if status != "approved":
        reasons.append("mapping_not_approved")

    if status != mapping.summary.approval_status:
        reasons.append("approval_status_inconsistent")

    if template_active is not True:
        reasons.append("template_inactive")

    if dimensions_verified is not True:
        reasons.append("physical_dimensions_unverified")

    if coordinate_verification != "verified":
        reasons.append("coordinates_unverified")

    if not mapping.fields:
        reasons.append("mapping_has_no_fields")

    enabled = tuple(
        field for field in mapping.fields
        if field.is_enabled
    )

    if not enabled:
        reasons.append("mapping_has_no_enabled_fields")

    if any(not field.logical_mappings for field in enabled):
        reasons.append("enabled_field_without_logical_mapping")

    errors = tuple(
        item for item in diagnostics
        if item.severity == "error"
    )

    warning_items = tuple(
        item for item in diagnostics
        if item.severity == "warning"
    )

    if errors:
        reasons.append("error_diagnostics_present")

    for item in warning_items:
        warnings.append(item.diagnostic_code)

    if len(enabled) != len(mapping.fields):
        warnings.append("disabled_fields_present")

    return MappingEligibility(
        mapping_revision_id=mapping.summary.mapping_revision_id,
        eligible=not reasons,
        approval_status=status,
        blocking_reasons=tuple(reasons),
        warnings=tuple(warnings),
        diagnostic_count=len(diagnostics),
        error_count=len(errors),
        warning_count=len(warning_items),
    )


def require_mapping_eligible(eligibility):
    if not eligibility.eligible:
        raise ProductionGateError(
            "Mapping is not eligible: "
            + ", ".join(eligibility.blocking_reasons)
        )

    return eligibility
