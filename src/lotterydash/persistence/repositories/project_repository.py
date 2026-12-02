"""Public PostgreSQL project repository.

Creation, revision saving, archival and restoration
are supported.
"""

import psycopg

from ..exceptions import DatabaseConnectionError
from ..repository_errors import (
    BackendUnavailableError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)
from ..importers.project_importer import (
    ProjectImportError,
    resolve_game,
)
from .projects import PostgresProjectReader
from .project_creation import ProjectCreationService
from .project_revisions import ProjectRevisionService
from .project_lifecycle import ProjectLifecycleService


class PostgresProjectRepository(PostgresProjectReader):
    """Public project creation and retrieval interface."""

    def __init__(self, database=None):
        super().__init__(database)
        self.creation = ProjectCreationService()
        self.revisions = ProjectRevisionService()
        self.lifecycle = ProjectLifecycleService()

    @staticmethod
    def _validate_game_id(game_id):
        if game_id is None:
            return

        if type(game_id) is not int or game_id < 1:
            raise RepositoryValidationError(
                "Game identifier must be a positive integer"
            )

    @staticmethod
    def _verify_identity(conn):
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

    def create_project(self, document, *, game_id=None):
        """Create and commit a complete project atomically."""

        self._validate_game_id(game_id)

        try:
            prepared, _ = self.creation.prepare_document(
                document
            )

            with self.database.transaction() as conn:

                self._verify_identity(conn)

                resolved = resolve_game(
                    conn, prepared["game"]
                )

                resolved_id = resolved["id"]

                if (
                    game_id is not None
                    and game_id != resolved_id
                ):
                    raise RepositoryValidationError(
                        "Explicit game identifier conflicts "
                        "with project document"
                    )

                snapshot = (
                    self.creation.create_in_transaction(
                        conn, prepared
                    )
                )

                # Validate deferred constraints before
                # allowing the transaction to commit.
                conn.execute(
                    "SET CONSTRAINTS ALL IMMEDIATE"
                )

            # Return only after the transaction context
            # has exited successfully.
            return snapshot

        except ProjectImportError as exc:
            raise RepositoryValidationError(
                "Invalid project document or game"
            ) from exc

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL project storage unavailable"
            ) from exc

        except psycopg.IntegrityError as exc:
            raise RepositoryIntegrityError(
                "Project creation violated a database constraint"
            ) from exc


    def save_project(self, token, document, *, reason=None):
        """Append and commit a complete project revision."""

        try:
            with self.database.transaction() as conn:
                self._verify_identity(conn)

                snapshot = self.revisions.save_in_transaction(
                    conn,
                    token,
                    document,
                    reason=reason,
                )

                conn.execute(
                    "SET CONSTRAINTS ALL IMMEDIATE"
                )

            return snapshot

        except ProjectImportError as exc:
            raise RepositoryValidationError(
                "Invalid project document or game"
            ) from exc

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL project storage unavailable"
            ) from exc

        except psycopg.IntegrityError as exc:
            raise RepositoryIntegrityError(
                "Project revision violated a database constraint"
            ) from exc


    def _transition_project(self, token, target_status):
        """Commit a concurrency-safe lifecycle transition."""

        try:
            with self.database.transaction() as conn:
                self._verify_identity(conn)

                summary = self.lifecycle.transition_in_transaction(
                    conn,
                    token,
                    target_status=target_status,
                )

                conn.execute(
                    "SET CONSTRAINTS ALL IMMEDIATE"
                )

            return summary

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
            psycopg.InterfaceError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL project storage unavailable"
            ) from exc

        except psycopg.IntegrityError as exc:
            raise RepositoryIntegrityError(
                "Project lifecycle constraint violation"
            ) from exc

    def archive_project(self, token):
        """Soft archive a project without deleting history."""

        return self._transition_project(
            token, "archived"
        )

    def restore_project(self, token):
        """Restore an archived project to active status."""

        return self._transition_project(
            token, "active"
        )
