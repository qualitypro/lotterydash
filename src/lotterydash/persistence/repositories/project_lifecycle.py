"""Concurrency-safe project archival and restoration."""

from psycopg.pq import TransactionStatus

from ..repository_models import ProjectToken
from ..repository_errors import (
    ConcurrentUpdateError,
    RecordNotFoundError,
    RepositoryValidationError,
    RepositoryIntegrityError,
)
from .projects import PostgresProjectReader


class ProjectLifecycleService:
    """Change project status without rewriting revision history."""

    def __init__(self):
        self.reader = PostgresProjectReader()

    def transition_in_transaction(
        self, conn, token, *, target_status
    ):
        if not isinstance(token, ProjectToken):
            raise RepositoryValidationError(
                "A valid ProjectToken is required"
            )

        if target_status not in ("active", "archived"):
            raise RepositoryValidationError(
                "Unsupported project lifecycle status"
            )

        if (
            conn.autocommit
            or conn.info.transaction_status
            != TransactionStatus.INTRANS
        ):
            raise RepositoryValidationError(
                "An established caller transaction is required"
            )

        identity = conn.execute("""
            SELECT current_database() AS database,
                   current_user AS username
        """).fetchone()

        if (
            identity["database"] != "lotterydash"
            or identity["username"] != "lotterydash"
        ):
            raise RepositoryValidationError(
                "Incorrect database identity"
            )

        with conn.transaction():

            head = conn.execute("""
                SELECT id, status, current_revision,
                       lock_version
                FROM workspace.projects
                WHERE id = %s
                FOR UPDATE
            """, (token.project_id,)).fetchone()

            if head is None:
                raise RecordNotFoundError(
                    "Project not found"
                )

            actual = ProjectToken(
                project_id=head["id"],
                revision_number=head["current_revision"],
                lock_version=head["lock_version"],
            )

            if actual != token:
                raise ConcurrentUpdateError(
                    token, actual
                )

            if head["status"] == target_status:
                raise RepositoryValidationError(
                    "Project already has requested status"
                )

            before = self.reader._snapshot(
                conn,
                self.reader._get_row(
                    conn, token.project_id
                ),
            )

            result = conn.execute("""
                UPDATE workspace.projects
                SET status = %s,
                    archived_at = CASE
                        WHEN %s = 'archived'
                        THEN clock_timestamp()
                        ELSE NULL
                    END,
                    lock_version = lock_version + 1
                WHERE id = %s
                  AND current_revision = %s
                  AND lock_version = %s
                  AND status = %s
            """, (
                target_status,
                target_status,
                token.project_id,
                token.revision_number,
                token.lock_version,
                head["status"],
            ))

            if result.rowcount != 1:
                raise RepositoryIntegrityError(
                    "Project lifecycle update failed"
                )

            after = self.reader._snapshot(
                conn,
                self.reader._get_row(
                    conn, token.project_id
                ),
            )

            if (
                after.revision_id != before.revision_id
                or after.document_checksum
                != before.document_checksum
                or after.summary.token.revision_number
                != token.revision_number
                or after.summary.token.lock_version
                != token.lock_version + 1
            ):
                raise RepositoryIntegrityError(
                    "Lifecycle transition altered revision integrity"
                )

            return after.summary
