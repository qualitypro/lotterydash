"""Transactional PostgreSQL project draft repository."""

from contextlib import contextmanager
from hashlib import sha256
from uuid import UUID
import json

import psycopg
from psycopg.types.json import Jsonb

from ..connection import Database
from ..exceptions import DatabaseConnectionError
from ..repository_models import ProjectToken, encode_document
from ..repository_errors import (
    BackendUnavailableError,
    ConcurrentUpdateError,
    DuplicateRecordError,
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)
from ..draft_models import (
    DraftToken,
    DraftSnapshot,
    validate_draft_key,
)


class PostgresDraftRepository:
    """Preserve unfinished documents without committing revisions."""

    def __init__(self, database=None):
        self.database = database or Database()

    @contextmanager
    def _transaction(self, *, readonly=False):
        try:
            with self.database.transaction() as conn:
                if readonly:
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
                        "Unexpected database identity"
                    )

                yield conn

        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateRecordError(
                "Draft identity already exists"
            ) from exc

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "Draft database unavailable"
            ) from exc

        except psycopg.IntegrityError as exc:
            raise RepositoryIntegrityError(
                "Draft database integrity constraint failed"
            ) from exc

        except psycopg.DataError as exc:
            raise RepositoryValidationError(
                "Draft contains unsupported database values"
            ) from exc

    @staticmethod
    def _validate_project_id(project_id):
        if not isinstance(project_id, UUID):
            raise RepositoryValidationError(
                "Invalid project UUID"
            )

    @staticmethod
    def _validate_token(token):
        if not isinstance(token, DraftToken):
            raise RepositoryValidationError(
                "Invalid draft token"
            )

    @staticmethod
    def _prepare_document(document):
        # Drafts may contain unfinished or invalid plays.
        # Validate storage integrity, not production readiness.
        try:
            content = encode_document(document)
            prepared = json.loads(content)

            def inspect(value):
                if isinstance(value, str):
                    if chr(0) in value:
                        raise ValueError(
                            "Null characters are not supported"
                        )
                    value.encode("utf-8")
                elif isinstance(value, dict):
                    for key, item in value.items():
                        inspect(key)
                        inspect(item)
                elif isinstance(value, list):
                    for item in value:
                        inspect(item)

            inspect(prepared)

        except (ValueError, TypeError, UnicodeError,
                OverflowError, RecursionError) as exc:
            raise RepositoryValidationError(
                "Invalid draft document"
            ) from exc

        if len(content) > 32 * 1024 * 1024:
            raise RepositoryValidationError(
                "Draft document exceeds 32 MiB"
            )

        return prepared, sha256(content).hexdigest()

    @staticmethod
    def _project(conn, project_id, *, lock=False):
        query = """
            SELECT id, status, current_revision, lock_version
            FROM workspace.projects
            WHERE id = %s
        """

        if lock:
            query += " FOR UPDATE"

        row = conn.execute(
            query, (project_id,)
        ).fetchone()

        if row is None:
            raise RecordNotFoundError("Project not found")

        return row

    @staticmethod
    def _head_token(project):
        if project["current_revision"] is None:
            raise RepositoryIntegrityError(
                "Project has no committed revision"
            )

        return ProjectToken(
            project["id"],
            project["current_revision"],
            project["lock_version"],
        )

    @classmethod
    def _require_current_base(cls, project, base):
        if project["status"] != "active":
            raise RepositoryValidationError(
                "Archived project rejects draft writes"
            )

        actual = cls._head_token(project)

        if actual != base:
            raise ConcurrentUpdateError(base, actual)

    @staticmethod
    def _snapshot(row):
        return DraftSnapshot(
            token=DraftToken(
                draft_id=row["id"],
                project_id=row["project_id"],
                draft_key=row["draft_key"],
                lock_version=row["lock_version"],
            ),
            base_token=ProjectToken(
                row["project_id"],
                row["base_revision"],
                row["base_lock_version"],
            ),
            document_bytes=encode_document(
                row["draft_document"]
            ),
            document_checksum=row["document_checksum"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _get_by_token(self, conn, token):
        row = conn.execute("""
            SELECT *
            FROM workspace.drafts
            WHERE id = %s
              AND project_id = %s
              AND draft_key = %s
            FOR UPDATE
        """, (
            token.draft_id,
            token.project_id,
            token.draft_key,
        )).fetchone()

        if row is None:
            raise RecordNotFoundError("Draft not found")

        actual = self._snapshot(row)

        if actual.token != token:
            raise ConcurrentUpdateError(
                token, actual.token
            )

        return actual

    def list_drafts(self, project_id):
        self._validate_project_id(project_id)

        with self._transaction(readonly=True) as conn:
            self._project(conn, project_id)

            rows = conn.execute("""
                SELECT *
                FROM workspace.drafts
                WHERE project_id = %s
                ORDER BY draft_key COLLATE "C", id
            """, (project_id,)).fetchall()

            return tuple(
                self._snapshot(row) for row in rows
            )

    def get_draft(self, project_id, *, draft_key="autosave"):
        self._validate_project_id(project_id)
        validate_draft_key(draft_key)

        with self._transaction(readonly=True) as conn:
            row = conn.execute("""
                SELECT *
                FROM workspace.drafts
                WHERE project_id = %s
                  AND draft_key = %s
            """, (project_id, draft_key)).fetchone()

            if row is None:
                raise RecordNotFoundError("Draft not found")

            return self._snapshot(row)

    def create_draft(
        self, base_token, document, *, draft_key="autosave"
    ):
        if not isinstance(base_token, ProjectToken):
            raise RepositoryValidationError(
                "Invalid project base token"
            )

        validate_draft_key(draft_key)

        prepared, checksum = self._prepare_document(
            document
        )

        with self._transaction() as conn:
            project = self._project(
                conn, base_token.project_id, lock=True
            )

            self._require_current_base(
                project, base_token
            )

            row = conn.execute("""
                INSERT INTO workspace.drafts (
                    project_id,
                    draft_key,
                    base_revision,
                    base_lock_version,
                    draft_document,
                    document_checksum
                )
                VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING *
            """, (
                base_token.project_id,
                draft_key,
                base_token.revision_number,
                base_token.lock_version,
                Jsonb(prepared),
                checksum,
            )).fetchone()

            result = self._snapshot(row)

        return result

    def save_draft(self, token, document):
        self._validate_token(token)

        prepared, checksum = self._prepare_document(
            document
        )

        with self._transaction() as conn:
            # Always lock the project before its draft.
            project = self._project(
                conn, token.project_id, lock=True
            )

            current = self._get_by_token(conn, token)

            self._require_current_base(
                project, current.base_token
            )

            row = conn.execute("""
                UPDATE workspace.drafts
                SET draft_document = %s,
                    document_checksum = %s,
                    lock_version = lock_version + 1
                WHERE id = %s
                  AND lock_version = %s
                RETURNING *
            """, (
                Jsonb(prepared),
                checksum,
                token.draft_id,
                token.lock_version,
            )).fetchone()

            if row is None:
                raise RepositoryIntegrityError(
                    "Draft update lost its locked record"
                )

            result = self._snapshot(row)

        return result

    def discard_draft(self, token):
        self._validate_token(token)

        with self._transaction() as conn:
            self._project(
                conn, token.project_id, lock=True
            )

            self._get_by_token(conn, token)

            result = conn.execute("""
                DELETE FROM workspace.drafts
                WHERE id = %s
                  AND lock_version = %s
            """, (
                token.draft_id,
                token.lock_version,
            ))

            if result.rowcount != 1:
                raise RepositoryIntegrityError(
                    "Draft deletion lost its locked record"
                )
