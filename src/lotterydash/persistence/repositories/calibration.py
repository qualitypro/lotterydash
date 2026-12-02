"""Read-only PostgreSQL printer and calibration repositories."""

from contextlib import contextmanager
from uuid import UUID

import psycopg

from .. import Database
from ..exceptions import DatabaseConnectionError

from ..repository_errors import (
    BackendUnavailableError,
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)

from ..repository_models import (
    CalibrationSummary,
    FieldOffset,
)

from ..calibration_models import (
    PrinterSnapshot,
    CalibrationProfileSnapshot,
    require_decimal,
)

from ..calibrated_coordinates import (
    load_calibrated_positions,
)


PROFILE_QUERY = """
    SELECT p.*,
           (
               SELECT count(*)
               FROM printing.field_offsets o
               WHERE o.profile_id = p.id
           ) AS offset_count
    FROM printing.calibration_profiles p
"""


def validate_uuid(value, name):
    if not isinstance(value, UUID):
        raise RepositoryValidationError(
            f"{name} must be a UUID"
        )


def validate_text(value, name):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > 4096
        or chr(0) in value
    ):
        raise RepositoryValidationError(
            f"Invalid {name}"
        )


def validate_version(value):
    if type(value) is not int or value < 1:
        raise RepositoryValidationError(
            "Invalid calibration version"
        )


class PostgresCalibrationRepository:

    def __init__(self, database=None):
        self.database = database or Database()

    @contextmanager
    def _read(self):
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    "SET TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ"
                )

                conn.execute(
                    "SET TRANSACTION READ ONLY"
                )

                identity = conn.execute("""
                    SELECT current_database() AS db,
                           current_user AS username
                """).fetchone()

                if (
                    identity["db"] != "lotterydash"
                    or identity["username"] != "lotterydash"
                ):
                    raise RepositoryIntegrityError(
                        "Unexpected database identity"
                    )

                yield conn

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL calibration backend unavailable"
            ) from exc

    @staticmethod
    def _printer(conn, printer_id):
        row = conn.execute("""
            SELECT *
            FROM printing.printers
            WHERE id = %s
        """, (printer_id,)).fetchone()

        if row is None:
            raise RecordNotFoundError(
                f"Unknown printer: {printer_id}"
            )

        return PrinterSnapshot.from_row(row)

    @staticmethod
    def _require_mapping(conn, mapping_revision_id):
        row = conn.execute("""
            SELECT id
            FROM playslip.mapping_revisions
            WHERE id = %s
        """, (mapping_revision_id,)).fetchone()

        if row is None:
            raise RecordNotFoundError(
                f"Unknown mapping: {mapping_revision_id}"
            )

    @staticmethod
    def _profile(conn, profile_id):
        row = conn.execute(
            PROFILE_QUERY + " WHERE p.id = %s",
            (profile_id,),
        ).fetchone()

        if row is None:
            raise RecordNotFoundError(
                f"Unknown calibration profile: {profile_id}"
            )

        return CalibrationProfileSnapshot.from_row(row)

    @staticmethod
    def _summary(profile):
        return CalibrationSummary(
            profile_id=profile.profile_id,
            printer_id=profile.printer_id,
            mapping_revision_id=profile.mapping_revision_id,
            profile_name=profile.profile_name,
            version_number=profile.version_number,
            is_verified=profile.is_verified,
            offset_count=profile.offset_count,
        )

    def list_printers(self, *, include_inactive=False):
        if type(include_inactive) is not bool:
            raise RepositoryValidationError(
                "Invalid inactive-printer filter"
            )

        with self._read() as conn:
            rows = conn.execute("""
                SELECT *
                FROM printing.printers
                WHERE (%s OR is_active)
                ORDER BY device_key COLLATE "C", id
            """, (include_inactive,)).fetchall()

            return tuple(
                PrinterSnapshot.from_row(row)
                for row in rows
            )

    def get_printer(self, printer_id):
        validate_uuid(printer_id, "printer identifier")

        with self._read() as conn:
            return self._printer(conn, printer_id)

    def get_printer_by_key(self, device_key):
        validate_text(device_key, "device key")

        with self._read() as conn:
            row = conn.execute("""
                SELECT *
                FROM printing.printers
                WHERE device_key = %s
            """, (device_key,)).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    f"Unknown printer device: {device_key}"
                )

            return PrinterSnapshot.from_row(row)

    def get_profile_details(self, profile_id):
        validate_uuid(profile_id, "profile identifier")

        with self._read() as conn:
            return self._profile(conn, profile_id)

    def get_profile(self, profile_id):
        return self._summary(
            self.get_profile_details(profile_id)
        )

    def list_profile_details(
        self,
        mapping_revision_id,
        *,
        printer_id=None,
        verified_only=False,
    ):
        validate_uuid(
            mapping_revision_id,
            "mapping identifier",
        )

        if printer_id is not None:
            validate_uuid(
                printer_id,
                "printer identifier",
            )

        if type(verified_only) is not bool:
            raise RepositoryValidationError(
                "Invalid verification filter"
            )

        with self._read() as conn:
            self._require_mapping(
                conn, mapping_revision_id
            )

            if printer_id is not None:
                self._printer(conn, printer_id)

            query = (
                PROFILE_QUERY
                + " WHERE p.mapping_revision_id = %s"
            )

            parameters = [mapping_revision_id]

            if printer_id is not None:
                query += " AND p.printer_id = %s"
                parameters.append(printer_id)

            if verified_only:
                query += " AND p.is_verified"

            query += """
                ORDER BY p.profile_name COLLATE "C",
                         p.version_number,
                         p.id
            """

            rows = conn.execute(
                query, parameters
            ).fetchall()

            return tuple(
                CalibrationProfileSnapshot.from_row(row)
                for row in rows
            )

    def list_profiles(self, mapping_revision_id):
        return tuple(
            self._summary(profile)
            for profile in self.list_profile_details(
                mapping_revision_id
            )
        )

    def get_profile_version(
        self,
        printer_id,
        mapping_revision_id,
        profile_name,
        version_number,
    ):
        validate_uuid(printer_id, "printer identifier")
        validate_uuid(
            mapping_revision_id,
            "mapping identifier",
        )
        validate_text(profile_name, "profile name")
        validate_version(version_number)

        with self._read() as conn:
            row = conn.execute(
                PROFILE_QUERY + """
                    WHERE p.printer_id = %s
                      AND p.mapping_revision_id = %s
                      AND p.profile_name = %s
                      AND p.version_number = %s
                """,
                (
                    printer_id,
                    mapping_revision_id,
                    profile_name,
                    version_number,
                ),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Unknown calibration profile version"
                )

            return CalibrationProfileSnapshot.from_row(row)

    def get_latest_profile(
        self,
        printer_id,
        mapping_revision_id,
        profile_name,
    ):
        validate_uuid(printer_id, "printer identifier")
        validate_uuid(
            mapping_revision_id,
            "mapping identifier",
        )
        validate_text(profile_name, "profile name")

        with self._read() as conn:
            row = conn.execute(
                PROFILE_QUERY + """
                    WHERE p.printer_id = %s
                      AND p.mapping_revision_id = %s
                      AND p.profile_name = %s
                    ORDER BY p.version_number DESC
                    LIMIT 1
                """,
                (
                    printer_id,
                    mapping_revision_id,
                    profile_name,
                ),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Unknown calibration profile"
                )

            return CalibrationProfileSnapshot.from_row(row)

    def get_offsets(self, profile_id):
        """Initial contract implementation.

        Detailed offset integrity is expanded in P09E.3.
        """
        validate_uuid(profile_id, "profile identifier")

        with self._read() as conn:
            profile = self._profile(conn, profile_id)

            rows = conn.execute("""
                SELECT f.field_key,
                       o.x_offset_mm,
                       o.y_offset_mm
                FROM printing.field_offsets o
                JOIN playslip.fields f
                  ON f.id = o.field_id
                 AND f.mapping_revision_id =
                     o.mapping_revision_id
                WHERE o.profile_id = %s
                ORDER BY f.field_key COLLATE "C"
            """, (profile_id,)).fetchall()

            if len(rows) != profile.offset_count:
                raise RepositoryIntegrityError(
                    "Calibration offset inventory mismatch"
                )

            if len({
                row["field_key"] for row in rows
            }) != len(rows):
                raise RepositoryIntegrityError(
                    "Duplicate calibration field"
                )

            for row in rows:
                require_decimal(
                    row["x_offset_mm"], "horizontal offset"
                )
                require_decimal(
                    row["y_offset_mm"], "vertical offset"
                )

            return tuple(
                FieldOffset(
                    field_key=row["field_key"],
                    x_offset_mm=row["x_offset_mm"],
                    y_offset_mm=row["y_offset_mm"],
                )
                for row in rows
            )

    def get_positions(self, profile_id):
        """Recover historical positions without granting approval."""
        validate_uuid(profile_id, "profile identifier")

        with self._read() as conn:
            self._profile(conn, profile_id)

            return dict(
                load_calibrated_positions(
                    conn, profile_id
                )
            )


class PostgresPrinterRepository(
    PostgresCalibrationRepository
):
    """Printer repository access through the shared read layer."""
