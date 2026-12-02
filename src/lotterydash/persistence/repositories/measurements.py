"""Read-only calibration run and measurement repository."""

from ..measurement_models import (
    CalibrationRunSnapshot,
    MeasurementSnapshot,
    MeasurementInventory,
)

from ..repository_errors import (
    RecordNotFoundError,
    RepositoryValidationError,
    RepositoryIntegrityError,
)

from .offsets import PostgresFieldOffsetRepository
from .calibration import validate_uuid, validate_text


MEASUREMENT_QUERY = """
    SELECT m.*,
           f.field_key,
           p.panel_index
    FROM printing.calibration_measurements m
    JOIN playslip.fields f
      ON f.id = m.field_id
     AND f.mapping_revision_id = m.mapping_revision_id
    LEFT JOIN playslip.panels p
      ON p.id = f.panel_id
     AND p.mapping_revision_id = f.mapping_revision_id
"""


class PostgresMeasurementRepository(
    PostgresFieldOffsetRepository
):
    """Historical calibration evidence retrieval."""

    def _run(self, conn, run_id):
        row = conn.execute("""
            SELECT *
            FROM printing.calibration_runs
            WHERE id = %s
        """, (run_id,)).fetchone()

        if row is None:
            raise RecordNotFoundError(
                f"Unknown calibration run: {run_id}"
            )

        run = CalibrationRunSnapshot.from_row(row)

        profile = self._profile(conn, run.profile_id)

        if (
            profile.mapping_revision_id
            != run.mapping_revision_id
        ):
            raise RepositoryIntegrityError(
                "Run/profile mapping mismatch"
            )

        return run

    def get_run(self, run_id):
        validate_uuid(run_id, "run identifier")

        with self._read() as conn:
            return self._run(conn, run_id)

    def list_runs(self, profile_id, *, status=None):
        validate_uuid(profile_id, "profile identifier")

        if status is not None and (
            not isinstance(status, str)
            or status not in {
                "pending", "running", "completed",
                "failed", "cancelled",
            }
        ):
            raise RepositoryValidationError(
                "Invalid calibration run status filter"
            )

        with self._read() as conn:
            self._profile(conn, profile_id)

            rows = conn.execute("""
                SELECT *
                FROM printing.calibration_runs
                WHERE profile_id = %s
                ORDER BY started_at NULLS LAST, id
            """, (profile_id,)).fetchall()

            return tuple(
                CalibrationRunSnapshot.from_row(row)
                for row in rows
                if status is None or row["status"] == status
            )

    def get_measurement_inventory(self, run_id):
        validate_uuid(run_id, "run identifier")

        with self._read() as conn:
            run = self._run(conn, run_id)

            rows = conn.execute(
                MEASUREMENT_QUERY + """
                    WHERE m.run_id = %s
                    ORDER BY f.field_key COLLATE "C",
                             m.sample_number, m.id
                """,
                (run_id,),
            ).fetchall()

            count = conn.execute("""
                SELECT count(*) AS n
                FROM printing.calibration_measurements
                WHERE run_id = %s
            """, (run_id,)).fetchone()["n"]

            if len(rows) != count:
                raise RepositoryIntegrityError(
                    "Measurement association count mismatch"
                )

            return MeasurementInventory(
                run=run,
                measurements=tuple(
                    MeasurementSnapshot.from_row(row)
                    for row in rows
                ),
            )

    def list_measurements(
        self,
        run_id,
        *,
        field_key=None,
        panel_index=None,
        global_only=False,
    ):
        if field_key is not None:
            validate_text(field_key, "field key")

        if panel_index is not None and (
            type(panel_index) is not int or panel_index < 0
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

        inventory = self.get_measurement_inventory(run_id)

        return tuple(
            item for item in inventory.measurements
            if (
                field_key is None
                or item.field_key == field_key
            )
            and (
                panel_index is None
                or item.panel_index == panel_index
            )
            and (
                not global_only
                or item.panel_index is None
            )
        )

    def get_measurement(self, run_id, measurement_id):
        if (
            type(measurement_id) is not int
            or measurement_id <= 0
        ):
            raise RepositoryValidationError(
                "Invalid measurement identifier"
            )

        inventory = self.get_measurement_inventory(run_id)

        for item in inventory.measurements:
            if item.measurement_id == measurement_id:
                return item

        raise RecordNotFoundError(
            f"Unknown measurement: {measurement_id}"
        )

    def get_run_statistics(self, run_id):
        return self.get_measurement_inventory(
            run_id
        ).statistics
