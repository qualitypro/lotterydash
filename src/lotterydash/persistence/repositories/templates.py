"""Read-only PostgreSQL playslip template repository."""

from contextlib import contextmanager
from uuid import UUID
import math
import re

import psycopg

from ..connection import Database
from ..exceptions import DatabaseConnectionError
from ..repository_errors import (
    BackendUnavailableError,
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)
from ..repository_models import encode_document
from ..template_models import (
    TemplateSummary,
    TemplateSnapshot,
    TemplateVersionSummary,
    TemplateVersionSnapshot,
)


TEMPLATE_COLUMNS = """
    id, game_id, code, name, description,
    is_active, metadata, created_at, updated_at
"""

VERSION_COLUMNS = """
    id, template_id, version_number,
    paper_width_mm, paper_height_mm,
    scan_width_px, scan_height_px, scan_dpi,
    orientation, dimensions_verified,
    slip_corners, source_document,
    source_checksum, created_at
"""


class PostgresTemplateRepository:

    def __init__(self, database=None):
        self.database = database or Database()

    @contextmanager
    def _read(self):
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    "SET TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ READ ONLY"
                )

                identity = conn.execute("""
                    SELECT current_database() AS db,
                           current_user AS username
                """).fetchone()

                if (
                    identity["db"] != "lotterydash"
                    or identity["username"] != "lotterydash"
                ):
                    raise BackendUnavailableError(
                        "Unexpected database identity"
                    )

                yield conn

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL template repository unavailable"
            ) from exc

    @staticmethod
    def _uuid(value):
        if not isinstance(value, UUID):
            raise RepositoryValidationError(
                "Expected a UUID identifier"
            )
        return value

    @staticmethod
    def _positive_int(value, label):
        if type(value) is not int or value < 1:
            raise RepositoryValidationError(
                label + " must be a positive integer"
            )
        return value

    @staticmethod
    def _code(value):
        if (
            not isinstance(value, str)
            or not value.strip()
            or value != value.strip()
            or len(value) > 255
            or chr(0) in value
        ):
            raise RepositoryValidationError(
                "Invalid template code"
            )
        return value

    @staticmethod
    def _document(value, label):
        if not isinstance(value, dict):
            raise RepositoryIntegrityError(
                label + " must contain a JSON object"
            )

        try:
            return encode_document(value)
        except (ValueError, TypeError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid stored " + label
            ) from exc

    @staticmethod
    def _template_summary(row):
        return TemplateSummary(
            template_id=row["id"],
            game_id=row["game_id"],
            code=row["code"],
            name=row["name"],
            description=row["description"],
            is_active=row["is_active"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @classmethod
    def _template_snapshot(cls, row):
        return TemplateSnapshot(
            summary=cls._template_summary(row),
            metadata_bytes=cls._document(
                row["metadata"], "template metadata"
            ),
        )

    @staticmethod
    def _version_summary(row):
        width = row["paper_width_mm"]
        height = row["paper_height_mm"]

        for value in (width, height, row["scan_dpi"]):
            if value is not None and (
                not value.is_finite() or value <= 0
            ):
                raise RepositoryIntegrityError(
                    "Invalid physical template dimensions"
                )

        sw = row["scan_width_px"]
        sh = row["scan_height_px"]

        if (sw is None) != (sh is None):
            raise RepositoryIntegrityError(
                "Incomplete scan dimensions"
            )

        if sw is not None and (sw <= 0 or sh <= 0):
            raise RepositoryIntegrityError(
                "Invalid scan dimensions"
            )

        if row["dimensions_verified"] and (
            width is None or height is None
        ):
            raise RepositoryIntegrityError(
                "Verified dimensions are missing"
            )

        if row["orientation"] not in {
            "portrait", "landscape", "unknown"
        }:
            raise RepositoryIntegrityError(
                "Invalid template orientation"
            )

        return TemplateVersionSummary(
            template_version_id=row["id"],
            template_id=row["template_id"],
            version_number=row["version_number"],
            paper_width_mm=width,
            paper_height_mm=height,
            scan_width_px=sw,
            scan_height_px=sh,
            scan_dpi=row["scan_dpi"],
            orientation=row["orientation"],
            dimensions_verified=row["dimensions_verified"],
            created_at=row["created_at"],
        )

    @classmethod
    def _version_snapshot(cls, row):
        summary = cls._version_summary(row)
        corners = row["slip_corners"]

        if not isinstance(corners, dict):
            raise RepositoryIntegrityError(
                "Invalid slip corner document"
            )

        if corners:
            if set(corners) != {"tl", "tr", "br", "bl"}:
                raise RepositoryIntegrityError(
                    "Incomplete slip corner geometry"
                )

            for key, point in corners.items():
                if (
                    not isinstance(point, list)
                    or len(point) != 2
                    or any(
                        type(v) not in (int, float)
                        or not math.isfinite(v)
                        for v in point
                    )
                ):
                    raise RepositoryIntegrityError(
                        "Invalid slip corner: " + key
                    )

        checksum = row["source_checksum"]

        if checksum is not None and not re.fullmatch(
            r"[0-9a-f]{64}", checksum
        ):
            raise RepositoryIntegrityError(
                "Invalid source checksum"
            )

        return TemplateVersionSnapshot(
            summary=summary,
            slip_corners_bytes=cls._document(
                corners, "slip corners"
            ),
            source_document_bytes=cls._document(
                row["source_document"],
                "template source document",
            ),
            source_checksum=checksum,
        )

    @staticmethod
    def _require_template(conn, template_id):
        row = conn.execute(
            "SELECT id FROM playslip.templates WHERE id = %s",
            (template_id,),
        ).fetchone()

        if row is None:
            raise RecordNotFoundError(
                "Template not found: " + str(template_id)
            )

    def list_templates(
        self, *, game_id=None, include_inactive=False
    ):
        if type(include_inactive) is not bool:
            raise RepositoryValidationError(
                "include_inactive must be boolean"
            )

        if game_id is not None:
            self._positive_int(game_id, "game_id")

        clauses = []
        parameters = []

        if not include_inactive:
            clauses.append("is_active")

        if game_id is not None:
            clauses.append("game_id = %s")
            parameters.append(game_id)

        query = (
            "SELECT " + TEMPLATE_COLUMNS
            + " FROM playslip.templates"
        )

        if clauses:
            query += " WHERE " + " AND ".join(clauses)

        query += ' ORDER BY code COLLATE "C", id'

        with self._read() as conn:
            rows = conn.execute(
                query, tuple(parameters)
            ).fetchall()

            return tuple(
                self._template_summary(row) for row in rows
            )

    def get_template(self, template_id):
        self._uuid(template_id)

        with self._read() as conn:
            row = conn.execute(
                "SELECT " + TEMPLATE_COLUMNS
                + " FROM playslip.templates WHERE id = %s",
                (template_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Template not found: " + str(template_id)
                )

            return self._template_snapshot(row)

    def get_template_by_code(self, code):
        self._code(code)

        with self._read() as conn:
            row = conn.execute(
                "SELECT " + TEMPLATE_COLUMNS
                + " FROM playslip.templates WHERE code = %s",
                (code,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Template code not found: " + code
                )

            return self._template_snapshot(row)

    def list_versions(self, template_id):
        self._uuid(template_id)

        with self._read() as conn:
            self._require_template(conn, template_id)

            rows = conn.execute(
                "SELECT " + VERSION_COLUMNS
                + " FROM playslip.template_versions"
                + " WHERE template_id = %s"
                + " ORDER BY version_number, id",
                (template_id,),
            ).fetchall()

            return tuple(
                self._version_summary(row) for row in rows
            )

    def get_version(self, template_version_id):
        self._uuid(template_version_id)

        with self._read() as conn:
            row = conn.execute(
                "SELECT " + VERSION_COLUMNS
                + " FROM playslip.template_versions"
                + " WHERE id = %s",
                (template_version_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Template version not found"
                )

            return self._version_snapshot(row)

    def get_template_version(
        self, template_id, version_number
    ):
        self._uuid(template_id)
        self._positive_int(
            version_number, "version_number"
        )

        with self._read() as conn:
            self._require_template(conn, template_id)

            row = conn.execute(
                "SELECT " + VERSION_COLUMNS
                + " FROM playslip.template_versions"
                + " WHERE template_id = %s"
                + " AND version_number = %s",
                (template_id, version_number),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Requested template version not found"
                )

            return self._version_snapshot(row)

    def get_latest_version(self, template_id):
        self._uuid(template_id)

        with self._read() as conn:
            self._require_template(conn, template_id)

            row = conn.execute(
                "SELECT " + VERSION_COLUMNS
                + " FROM playslip.template_versions"
                + " WHERE template_id = %s"
                + " ORDER BY version_number DESC LIMIT 1",
                (template_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Template has no versions"
                )

            return self._version_snapshot(row)
