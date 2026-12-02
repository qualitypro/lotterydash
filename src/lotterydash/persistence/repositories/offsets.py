"""Detailed PostgreSQL calibration field-offset retrieval."""

from ..offset_models import (
    FieldOffsetSnapshot,
    OffsetInventory,
)

from ..repository_errors import (
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)

from .calibration import (
    PostgresCalibrationRepository,
    validate_uuid,
    validate_text,
)


OFFSET_QUERY = """
    SELECT o.*,
           f.field_key,
           f.field_type,
           p.panel_index
    FROM printing.field_offsets o
    JOIN playslip.fields f
      ON f.id = o.field_id
     AND f.mapping_revision_id =
         o.mapping_revision_id
    LEFT JOIN playslip.panels p
      ON p.id = f.panel_id
     AND p.mapping_revision_id =
         f.mapping_revision_id
"""


class PostgresFieldOffsetRepository(
    PostgresCalibrationRepository
):
    """Read-only field corrections and provenance."""

    def _inventory(self, conn, profile_id):
        profile = self._profile(conn, profile_id)

        expected = conn.execute("""
            SELECT field_key
            FROM playslip.fields
            WHERE mapping_revision_id = %s
            ORDER BY field_key COLLATE "C"
        """, (
            profile.mapping_revision_id,
        )).fetchall()

        rows = conn.execute(
            OFFSET_QUERY + """
                WHERE o.profile_id = %s
                ORDER BY f.field_key COLLATE "C"
            """,
            (profile_id,),
        ).fetchall()

        if len(rows) != profile.offset_count:
            raise RepositoryIntegrityError(
                "Offset inventory count mismatch"
            )

        return OffsetInventory(
            profile_id=profile_id,
            mapping_revision_id=profile.mapping_revision_id,
            offsets=tuple(
                FieldOffsetSnapshot.from_row(row)
                for row in rows
            ),
            expected_field_keys=tuple(
                row["field_key"]
                for row in expected
            ),
        )

    def get_inventory(
        self,
        profile_id,
        *,
        require_complete=False,
    ):
        validate_uuid(profile_id, "profile identifier")

        if type(require_complete) is not bool:
            raise RepositoryValidationError(
                "Invalid completeness requirement"
            )

        with self._read() as conn:
            inventory = self._inventory(
                conn, profile_id
            )

            if require_complete:
                inventory.require_complete()

            return inventory

    def list_offset_details(
        self,
        profile_id,
        *,
        panel_index=None,
        global_only=False,
        measured_only=False,
    ):
        if panel_index is not None and (
            type(panel_index) is not int
            or panel_index < 0
        ):
            raise RepositoryValidationError(
                "Invalid panel index"
            )

        if (
            type(global_only) is not bool
            or type(measured_only) is not bool
        ):
            raise RepositoryValidationError(
                "Invalid offset filter"
            )

        if global_only and panel_index is not None:
            raise RepositoryValidationError(
                "Conflicting panel filters"
            )

        inventory = self.get_inventory(profile_id)

        return tuple(
            item for item in inventory.offsets
            if (
                panel_index is None
                or item.panel_index == panel_index
            )
            and (
                not global_only
                or item.is_global
            )
            and (
                not measured_only
                or item.is_measured
            )
        )

    def get_offset(self, profile_id, field_key):
        validate_text(field_key, "field key")

        inventory = self.get_inventory(profile_id)

        for item in inventory.offsets:
            if item.field_key == field_key:
                return item

        raise RecordNotFoundError(
            f"Unknown calibration field: {field_key}"
        )

    def get_offset_by_field_id(
        self, profile_id, field_id
    ):
        validate_uuid(field_id, "field identifier")

        inventory = self.get_inventory(profile_id)

        for item in inventory.offsets:
            if item.field_id == field_id:
                return item

        raise RecordNotFoundError(
            f"Unknown calibration field: {field_id}"
        )
