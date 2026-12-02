"""Read-only PostgreSQL project and revision repository."""

from contextlib import contextmanager
from hashlib import sha256
from uuid import UUID
import json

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
    BinaryAsset,
    ProjectSnapshot,
    ProjectSummary,
    ProjectToken,
)
from ..importers.project_importer import (
    validate_source,
    ProjectImportError,
)


HEAD_QUERY = """
SELECT
    p.id AS project_id,
    p.name AS project_name,
    p.status,
    p.lock_version,
    p.current_revision,
    p.updated_at,
    g.code AS game_code,
    r.id AS revision_id,
    r.revision_number,
    r.rule_version_id,
    r.mapping_revision_id,
    r.schema_version,
    r.source_document,
    r.source_checksum,
    r.global_options,
    r.game_setup,
    r.mapping_approved,
    r.created_at AS revision_created_at
FROM workspace.projects p
LEFT JOIN lottery.games g ON g.id = p.game_id
JOIN workspace.project_revisions r
    ON r.project_id = p.id
"""


class PostgresProjectReader:
    """Retrieve project state without filesystem fallback."""

    def __init__(self, database=None):
        self.database = (
            database if database is not None
            else Database()
        )

    @contextmanager
    def _read(self):
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    "SET TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ"
                )
                conn.execute("SET TRANSACTION READ ONLY")

                identity = conn.execute("""
                    SELECT current_database() AS database,
                           current_user AS username
                """).fetchone()

                if (
                    identity["database"] != "lotterydash"
                    or identity["username"] != "lotterydash"
                ):
                    raise BackendUnavailableError(
                        "Incorrect database identity"
                    )

                yield conn

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL project storage unavailable"
            ) from exc

    @staticmethod
    def _validate_id(project_id):
        if not isinstance(project_id, UUID):
            raise RepositoryValidationError(
                "Project identifier must be a UUID"
            )

    @staticmethod
    def _validate_revision(revision_number):
        if (
            type(revision_number) is not int
            or revision_number < 1
        ):
            raise RepositoryValidationError(
                "Revision number must be positive"
            )

    @staticmethod
    def _summary(row):
        historical = (
            row["revision_number"]
            != row["current_revision"]
        )

        return ProjectSummary(
            token=ProjectToken(
                project_id=row["project_id"],
                revision_number=row["revision_number"],
                lock_version=row["lock_version"],
            ),
            name=row["source_document"]["name"],
            game_code=row["game_code"],
            status=row["status"],
            updated_at=(
                row["revision_created_at"]
                if historical else row["updated_at"]
            ),
            rule_version_id=row["rule_version_id"],
            mapping_revision_id=row["mapping_revision_id"],
        )

    def _get_row(
        self, conn, project_id, revision_number=None
    ):
        self._validate_id(project_id)

        if revision_number is None:
            condition = (
                " WHERE p.id = %s "
                "AND r.revision_number = p.current_revision"
            )
            params = (project_id,)
        else:
            self._validate_revision(revision_number)
            condition = (
                " WHERE p.id = %s "
                "AND r.revision_number = %s"
            )
            params = (project_id, revision_number)

        row = conn.execute(
            HEAD_QUERY + condition,
            params,
        ).fetchone()

        if row is None:
            raise RecordNotFoundError(
                "Project or revision not found"
            )

        return row

    @staticmethod
    def _verify_document(row):
        document = row["source_document"]

        if not isinstance(document, dict):
            raise RepositoryIntegrityError(
                "Stored project is not an object"
            )

        try:
            panels = validate_source(document)
        except (ProjectImportError, ValueError) as exc:
            raise RepositoryIntegrityError(
                "Stored project document is invalid"
            ) from exc

        comparisons = (
            (
                document.get("schema_version", 1),
                row["schema_version"],
            ),
            (
                document.get("global_options", {}),
                row["global_options"],
            ),
            (
                document.get("game_setup", {}),
                row["game_setup"],
            ),
            (
                document.get("mapping_approved", False),
                row["mapping_approved"],
            ),
        )

        if any(a != b for a, b in comparisons):
            raise RepositoryIntegrityError(
                "Project revision metadata mismatch"
            )

        if (
            row["revision_number"] == row["current_revision"]
            and document["name"] != row["project_name"]
        ):
            raise RepositoryIntegrityError(
                "Current project name mismatch"
            )

        return panels

    @staticmethod
    def _verify_panels(conn, row, expected):
        actual = conn.execute("""
            SELECT id, panel_index, selection_text,
                   wager_amount, selection_mode,
                   is_void, source_document
            FROM workspace.project_plays
            WHERE revision_id = %s
            ORDER BY panel_index
        """, (row["revision_id"],)).fetchall()

        if len(actual) != len(expected):
            raise RepositoryIntegrityError(
                "Relational panel count mismatch"
            )

        keys = (
            "panel_index",
            "selection_text",
            "wager_amount",
            "selection_mode",
            "is_void",
            "source_document",
        )

        for stored, original in zip(actual, expected):
            if any(
                stored[key] != original[key]
                for key in keys
            ):
                raise RepositoryIntegrityError(
                    "Relational panel data mismatch"
                )

            options = conn.execute("""
                SELECT option_code, option_value
                FROM workspace.play_options
                WHERE play_id = %s
            """, (stored["id"],)).fetchall()

            source = original["source_document"]

            expected_options = {
                key: source[key]
                for key in (
                    "play_type", "draw", "fireball", "mode"
                )
                if key in source
            }

            actual_options = {
                option["option_code"]: option["option_value"]
                for option in options
            }

            if actual_options != expected_options:
                raise RepositoryIntegrityError(
                    "Relational panel option mismatch"
                )

    @staticmethod
    def _original_asset(conn, row, required=False):
        assets = conn.execute("""
            SELECT id, filename, media_type,
                   checksum, size_bytes, content
            FROM workspace.project_assets
            WHERE revision_id = %s
              AND asset_type = 'legacy_project_json'
        """, (row["revision_id"],)).fetchall()

        if not assets:
            if required:
                raise RecordNotFoundError(
                    "Original JSON archive not found"
                )
            return None

        if len(assets) != 1:
            raise RepositoryIntegrityError(
                "Multiple original JSON archives"
            )

        asset = assets[0]

        if asset["content"] is None:
            raise RepositoryIntegrityError(
                "Original archive has no binary content"
            )

        binary = BinaryAsset(
            asset_id=asset["id"],
            filename=asset["filename"],
            media_type=asset["media_type"],
            checksum=asset["checksum"],
            content=bytes(asset["content"]),
        )

        if (
            binary.size_bytes != asset["size_bytes"]
            or binary.checksum != row["source_checksum"]
        ):
            raise RepositoryIntegrityError(
                "Original archive metadata mismatch"
            )

        try:
            original = json.loads(
                binary.content.decode("utf-8-sig")
            )
        except (ValueError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid original JSON archive"
            ) from exc

        if original != row["source_document"]:
            raise RepositoryIntegrityError(
                "Original archive document mismatch"
            )

        return binary

    def _snapshot(self, conn, row):
        panels = self._verify_document(row)
        self._verify_panels(conn, row, panels)

        archive = self._original_asset(conn, row)

        snapshot = ProjectSnapshot.from_document(
            self._summary(row),
            row["revision_id"],
            row["source_document"],
        )

        if archive is None:
            if (
                snapshot.document_checksum
                != row["source_checksum"]
            ):
                raise RepositoryIntegrityError(
                    "Canonical revision checksum mismatch"
                )

        return snapshot

    def list_projects(self, *, include_archived=False):
        if type(include_archived) is not bool:
            raise RepositoryValidationError(
                "Invalid archive visibility flag"
            )

        with self._read() as conn:
            rows = conn.execute(
                HEAD_QUERY + """
                WHERE r.revision_number = p.current_revision
                  AND (%s OR p.status = 'active')
                ORDER BY lower(p.name), p.id
                """,
                (include_archived,),
            ).fetchall()

            summaries = []

            for row in rows:
                self._verify_document(row)
                summaries.append(self._summary(row))

            # Keep ordering independent of database collation.
            return tuple(sorted(
                summaries,
                key=lambda item: (
                    item.name.lower(),
                    item.token.project_id.int,
                ),
            ))

    def get_project(self, project_id):
        self._validate_id(project_id)

        with self._read() as conn:
            row = self._get_row(conn, project_id)
            return self._snapshot(conn, row)

    def get_revision(self, project_id, revision_number):
        self._validate_id(project_id)
        self._validate_revision(revision_number)

        with self._read() as conn:
            row = self._get_row(
                conn, project_id, revision_number
            )
            return self._snapshot(conn, row)

    def list_revisions(self, project_id):
        self._validate_id(project_id)

        with self._read() as conn:
            self._get_row(conn, project_id)

            rows = conn.execute(
                HEAD_QUERY + """
                WHERE p.id = %s
                ORDER BY r.revision_number
                """,
                (project_id,),
            ).fetchall()

            return tuple(
                self._snapshot(conn, row)
                for row in rows
            )

    def get_original_document(
        self, project_id, revision_number=1
    ):
        self._validate_id(project_id)
        self._validate_revision(revision_number)

        with self._read() as conn:
            row = self._get_row(
                conn, project_id, revision_number
            )

            return self._original_asset(
                conn, row, required=True
            )
