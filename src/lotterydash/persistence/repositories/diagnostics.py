"""Consistent read-only mapping review repository."""

from .mappings import PostgresMappingRepository

from ..diagnostic_models import (
    DiagnosticSnapshot,
    ApprovalSnapshot,
    MappingReviewSnapshot,
)

from ..mapping_policy import (
    evaluate_mapping,
    require_mapping_eligible,
)

from ..repository_errors import (
    RepositoryIntegrityError,
    RepositoryValidationError,
)


class PostgresDiagnosticRepository(
    PostgresMappingRepository
):

    @classmethod
    def _diagnostic(cls, row, mapping_id, field_ids):
        if row["mapping_revision_id"] != mapping_id:
            raise RepositoryIntegrityError(
                "Unrelated mapping diagnostic"
            )

        if (
            row["field_id"] is not None
            and row["field_id"] not in field_ids
        ):
            raise RepositoryIntegrityError(
                "Diagnostic references unrelated field"
            )

        if row["severity"] not in {
            "info", "warning", "error"
        }:
            raise RepositoryIntegrityError(
                "Invalid diagnostic severity"
            )

        for key in ("diagnostic_code", "message"):
            if (
                not isinstance(row[key], str)
                or not row[key].strip()
            ):
                raise RepositoryIntegrityError(
                    "Invalid diagnostic " + key
                )

        return DiagnosticSnapshot(
            diagnostic_id=row["id"],
            mapping_revision_id=mapping_id,
            field_id=row["field_id"],
            diagnostic_code=row["diagnostic_code"],
            severity=row["severity"],
            message=row["message"],
            measurements_bytes=cls._document(
                row["measurements"],
                "diagnostic measurements",
            ),
            created_at=row["created_at"],
        )

    @staticmethod
    def _approval(row, mapping_id):
        if row["mapping_revision_id"] != mapping_id:
            raise RepositoryIntegrityError(
                "Unrelated mapping approval"
            )

        if row["decision"] not in {
            "approved", "rejected", "revoked"
        }:
            raise RepositoryIntegrityError(
                "Invalid approval decision"
            )

        if (
            type(row["id"]) is not int
            or row["id"] < 1
        ):
            raise RepositoryIntegrityError(
                "Invalid approval identifier"
            )

        if row["decision"] == "approved" and (
            not isinstance(row["approved_by"], str)
            or not row["approved_by"].strip()
        ):
            raise RepositoryIntegrityError(
                "Approval has no accountable reviewer"
            )

        return ApprovalSnapshot(
            approval_id=row["id"],
            mapping_revision_id=mapping_id,
            decision=row["decision"],
            approved_by=row["approved_by"],
            notes=row["notes"],
            created_at=row["created_at"],
        )

    def get_review(self, mapping_revision_id):
        self._uuid(mapping_revision_id)

        with self._read() as conn:
            row = self._get_row(
                conn, mapping_revision_id
            )

            mapping = self._snapshot(conn, row)

            field_ids = {
                field.field_id
                for field in mapping.fields
            }

            diagnostic_rows = conn.execute("""
                SELECT *
                FROM playslip.mapping_diagnostics
                WHERE mapping_revision_id = %s
                ORDER BY created_at, id
            """, (mapping_revision_id,)).fetchall()

            diagnostics = tuple(
                self._diagnostic(
                    item,
                    mapping_revision_id,
                    field_ids,
                )
                for item in diagnostic_rows
            )

            approval_rows = conn.execute("""
                SELECT *
                FROM playslip.mapping_approvals
                WHERE mapping_revision_id = %s
                ORDER BY id
            """, (mapping_revision_id,)).fetchall()

            approvals = tuple(
                self._approval(
                    item, mapping_revision_id
                )
                for item in approval_rows
            )

            template = conn.execute("""
                SELECT t.is_active,
                       v.dimensions_verified,
                       v.paper_width_mm,
                       v.paper_height_mm
                FROM playslip.template_versions v
                JOIN playslip.templates t
                  ON t.id = v.template_id
                WHERE v.id = %s
            """, (
                mapping.summary.template_version_id,
            )).fetchone()

            if template is None:
                raise RepositoryIntegrityError(
                    "Mapping template is missing"
                )

            dimensions_verified = (
                template["dimensions_verified"]
                and template["paper_width_mm"] is not None
                and template["paper_height_mm"] is not None
            )

            eligibility = evaluate_mapping(
                mapping,
                diagnostics=diagnostics,
                approvals=approvals,
                template_active=template["is_active"],
                dimensions_verified=dimensions_verified,
                coordinate_verification=(
                    mapping.metadata.get(
                        "coordinate_verification"
                    )
                ),
            )

            return MappingReviewSnapshot(
                mapping_revision_id=mapping_revision_id,
                diagnostics=diagnostics,
                approvals=approvals,
                eligibility=eligibility,
            )

    def list_diagnostics(
        self, mapping_revision_id, *, severity=None
    ):
        if severity is not None and (
            not isinstance(severity, str)
            or severity not in {
                "info", "warning", "error"
            }
        ):
            raise RepositoryValidationError(
                "Invalid diagnostic severity filter"
            )

        review = self.get_review(mapping_revision_id)

        return tuple(
            item for item in review.diagnostics
            if severity is None
            or item.severity == severity
        )

    def list_approvals(self, mapping_revision_id):
        return self.get_review(
            mapping_revision_id
        ).approvals

    def get_eligibility(self, mapping_revision_id):
        return self.get_review(
            mapping_revision_id
        ).eligibility

    def require_eligible(self, mapping_revision_id):
        return require_mapping_eligible(
            self.get_eligibility(mapping_revision_id)
        )
