"""Append-only PostgreSQL project revision service."""

from hashlib import sha256
from uuid import uuid4

from psycopg.types.json import Jsonb
from psycopg.pq import TransactionStatus

from ..repository_models import (
    ProjectToken,
    encode_document,
)
from ..repository_errors import (
    ConcurrentUpdateError,
    RecordNotFoundError,
    RepositoryValidationError,
    RepositoryIntegrityError,
    ProductionGateError,
)
from ..importers.project_importer import resolve_game
from .project_creation import ProjectCreationService
from .projects import PostgresProjectReader


class ProjectRevisionService:
    """Save complete immutable revisions in caller transactions."""

    def __init__(self):
        self.reader = PostgresProjectReader()

    @staticmethod
    def validate_token(token):
        if not isinstance(token, ProjectToken):
            raise RepositoryValidationError(
                "A valid ProjectToken is required"
            )

    @staticmethod
    def validate_reason(reason):
        if reason is None:
            return "Project revision saved"

        if not isinstance(reason, str):
            raise RepositoryValidationError(
                "Revision reason must be text"
            )

        reason = reason.strip()

        if not reason or len(reason) > 4096:
            raise RepositoryValidationError(
                "Invalid revision reason"
            )

        return reason

    def save_in_transaction(
        self, conn, token, document, *, reason=None
    ):
        self.validate_token(token)
        reason = self.validate_reason(reason)

        prepared, panels = (
            ProjectCreationService.prepare_document(document)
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

        checksum = sha256(
            encode_document(prepared)
        ).hexdigest()

        with conn.transaction():

            head = conn.execute("""
                SELECT id, game_id, status,
                       current_revision, lock_version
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

            if head["status"] != "active":
                raise RepositoryValidationError(
                    "Archived projects cannot be edited"
                )

            previous = self.reader._get_row(
                conn, token.project_id
            )

            # Validate the existing head before extending it.
            self.reader._snapshot(conn, previous)

            if (
                previous["rule_version_id"] is not None
                or previous["mapping_revision_id"] is not None
                or previous["mapping_approved"]
            ):
                raise ProductionGateError(
                    "Associated production revisions require "
                    "a dedicated validation workflow"
                )

            resolved = resolve_game(
                conn, prepared["game"]
            )

            if resolved["id"] != head["game_id"]:
                raise RepositoryValidationError(
                    "Changing the project game is not supported"
                )

            revision_number = token.revision_number + 1
            revision_id = uuid4()

            conn.execute("""
                INSERT INTO workspace.project_revisions (
                    id,
                    project_id,
                    revision_number,
                    schema_version,
                    revision_reason,
                    global_options,
                    game_setup,
                    mapping_approved,
                    source_document,
                    source_checksum
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, FALSE, %s, %s
                )
            """, (
                revision_id,
                token.project_id,
                revision_number,
                prepared.get("schema_version", 1),
                reason,
                Jsonb(prepared.get("global_options", {})),
                Jsonb(prepared.get("game_setup", {})),
                Jsonb(prepared),
                checksum,
            ))

            for panel in panels:
                play_id = uuid4()

                conn.execute("""
                    INSERT INTO workspace.project_plays (
                        id,
                        revision_id,
                        panel_index,
                        selection_text,
                        wager_amount,
                        selection_mode,
                        is_void,
                        source_document
                    )
                    VALUES (
                        %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                """, (
                    play_id,
                    revision_id,
                    panel["panel_index"],
                    panel["selection_text"],
                    panel["wager_amount"],
                    panel["selection_mode"],
                    panel["is_void"],
                    Jsonb(panel["source_document"]),
                ))

                original = panel["source_document"]

                for key in (
                    "play_type", "draw",
                    "fireball", "mode",
                ):
                    if key in original:
                        conn.execute("""
                            INSERT INTO workspace.play_options (
                                play_id,
                                option_code,
                                option_value
                            )
                            VALUES (%s, %s, %s)
                        """, (
                            play_id,
                            key,
                            Jsonb(original[key]),
                        ))

            result = conn.execute("""
                UPDATE workspace.projects
                SET name = %s,
                    current_revision = %s,
                    lock_version = lock_version + 1
                WHERE id = %s
                  AND current_revision = %s
                  AND lock_version = %s
                  AND status = 'active'
            """, (
                prepared["name"],
                revision_number,
                token.project_id,
                token.revision_number,
                token.lock_version,
            ))

            if result.rowcount != 1:
                raise RepositoryIntegrityError(
                    "Project head update failed"
                )

            row = self.reader._get_row(
                conn, token.project_id
            )

            snapshot = self.reader._snapshot(
                conn, row
            )

            if snapshot.document_checksum != checksum:
                raise RepositoryIntegrityError(
                    "Saved revision checksum mismatch"
                )

            return snapshot
