"""Consistent database-only calibrated coordinate snapshots."""

from ..calibrated_coordinates import (
    load_calibrated_positions,
)

from ..coordinate_models import (
    PageGeometry,
    CalibratedFieldPosition,
    CoordinateSnapshot,
)

from ..repository_errors import (
    RepositoryIntegrityError,
    RepositoryValidationError,
)

from .measurements import PostgresMeasurementRepository
from .calibration import validate_uuid, validate_text


class PostgresCoordinateRepository(
    PostgresMeasurementRepository
):
    """Expose accepted Pass 7 geometry without local assets."""

    def get_coordinate_snapshot(self, profile_id):
        validate_uuid(profile_id, "profile identifier")

        with self._read() as conn:
            profile = self._profile(conn, profile_id)

            inventory = self._inventory(
                conn, profile_id
            ).require_complete()

            row = conn.execute("""
                SELECT
                    c.id,
                    c.printer_id,
                    c.mapping_revision_id,
                    c.template_version_id,
                    c.x_offset_mm,
                    c.y_offset_mm,
                    c.x_scale,
                    c.y_scale,
                    c.rotation_degrees,
                    c.mark_diameter_mm,
                    c.coordinate_system,
                    c.is_verified,
                    c.source_checksum,
                    c.metadata,
                    t.paper_width_mm,
                    t.paper_height_mm,
                    t.dimensions_verified
                FROM printing.calibration_profiles c
                JOIN playslip.template_versions t
                  ON t.id = c.template_version_id
                WHERE c.id = %s
            """, (profile_id,)).fetchone()

            if row is None:
                raise RepositoryIntegrityError(
                    "Missing calibration geometry"
                )

            if (
                row["mapping_revision_id"]
                != inventory.mapping_revision_id
                or row["mapping_revision_id"]
                != profile.mapping_revision_id
            ):
                raise RepositoryIntegrityError(
                    "Coordinate mapping association mismatch"
                )

            # The accepted legacy engine implements a
            # specific Pass 7 coordinate convention.
            # Do not silently ignore unsupported transforms.
            if (
                row["x_offset_mm"] != 0
                or row["y_offset_mm"] != 0
                or row["x_scale"] != 1
                or row["y_scale"] != 1
                or row["rotation_degrees"] != 0
            ):
                raise RepositoryIntegrityError(
                    "Unsupported legacy profile transform"
                )

            if row["coordinate_system"] != "physical_mm":
                raise RepositoryIntegrityError(
                    "Unsupported coordinate system"
                )

            if row["source_checksum"] != (
                "a7f325cc90506de810e0d2dc62f00b84606"
                "db37397e314f623173a310cf3f849"
            ):
                raise RepositoryIntegrityError(
                    "Unsupported legacy calibration source"
                )

            # Nominal dimensions from the accepted legacy
            # print engine, not physical verification.
            width_mm = 3.25 * 25.4
            height_mm = 8.5 * 25.4
            mark_side_mm = 1.7

            if row["metadata"].get("mark_shape") != "square":
                raise RepositoryIntegrityError(
                    "Unsupported calibration mark shape"
                )

            if float(
                row["metadata"].get("mark_side_mm", 0)
            ) != mark_side_mm:
                raise RepositoryIntegrityError(
                    "Legacy mark size mismatch"
                )

            if float(row["mark_diameter_mm"]) != mark_side_mm:
                raise RepositoryIntegrityError(
                    "Stored mark dimension mismatch"
                )

            for key, nominal in (
                ("paper_width_mm", width_mm),
                ("paper_height_mm", height_mm),
            ):
                value = row[key]

                if value is not None and abs(
                    float(value) - nominal
                ) > 1e-8:
                    raise RepositoryIntegrityError(
                        "Legacy physical page size mismatch"
                    )

            geometry = PageGeometry(
                width_mm=width_mm,
                height_mm=height_mm,
                mark_side_mm=mark_side_mm,
                dimensions_verified=row["dimensions_verified"],
            )

            positions = load_calibrated_positions(
                conn, profile_id
            )

            if set(positions) != set(inventory.corrections):
                raise RepositoryIntegrityError(
                    "Coordinate field coverage mismatch"
                )

            fields = tuple(
                CalibratedFieldPosition(
                    field_id=item.field_id,
                    field_key=item.field_key,
                    panel_index=item.panel_index,
                    x_points=float(
                        positions[item.field_key][0]
                    ),
                    y_points=float(
                        positions[item.field_key][1]
                    ),
                )
                for item in inventory.offsets
            )

            return CoordinateSnapshot(
                profile_id=profile_id,
                printer_id=row["printer_id"],
                mapping_revision_id=row["mapping_revision_id"],
                template_version_id=row["template_version_id"],
                geometry=geometry,
                fields=fields,
                calibration_verified=row["is_verified"],
            )

    def get_field_position(self, profile_id, field_key):
        validate_text(field_key, "field key")

        return self.get_coordinate_snapshot(
            profile_id
        ).get_field(field_key)

    def list_field_positions(
        self,
        profile_id,
        *,
        panel_index=None,
        global_only=False,
    ):
        if panel_index is not None and (
            type(panel_index) is not int
            or panel_index < 0
        ):
            raise RepositoryValidationError(
                "Invalid panel index"
            )

        if type(global_only) is not bool:
            raise RepositoryValidationError(
                "Invalid global filter"
            )

        if global_only and panel_index is not None:
            raise RepositoryValidationError(
                "Conflicting panel filters"
            )

        snapshot = self.get_coordinate_snapshot(profile_id)

        return tuple(
            item for item in snapshot.fields
            if (
                panel_index is None
                or item.panel_index == panel_index
            )
            and (
                not global_only
                or item.panel_index is None
            )
        )
