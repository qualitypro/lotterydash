"""Transactional creation of PostgreSQL projects."""

from copy import deepcopy
from uuid import uuid4
import json

from psycopg.types.json import Jsonb

from ..repository_errors import (
    RepositoryValidationError,
    RepositoryIntegrityError,
)
from ..repository_models import ProjectSnapshot
from ..importers.project_importer import (
    validate_source,
    resolve_game,
)
from .projects import PostgresProjectReader


class ProjectCreationService:
    """Create complete project state in a caller transaction.

    The caller owns the transaction boundary.
    This service never commits independently.
    """

    def __init__(self):
        self.reader = PostgresProjectReader()

    @staticmethod
    def prepare_document(document):
        if not isinstance(document, dict):
            raise RepositoryValidationError(
                "Project document must be an object"
            )

        try:
            prepared = json.loads(json.dumps(
                deepcopy(document),
                ensure_ascii=False,
                allow_nan=False,
            ))

            panels = validate_source(prepared)

        except (ValueError, TypeError, OverflowError) as exc:
            raise RepositoryValidationError(
                "Invalid project document"
            ) from exc

        if prepared.get("mapping_approved", False):
            raise RepositoryValidationError(
                "Project creation cannot approve mappings"
            )

        return prepared, panels

    def create_in_transaction(self, conn, document):
        prepared, panels = self.prepare_document(document)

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

        if conn.autocommit:
            raise RepositoryValidationError(
                "Project creation requires a transaction"
            )

        # Nested transaction creates a savepoint.
        # Any failure rolls back the entire creation operation.
        with conn.transaction():

            resolved_game = resolve_game(
                conn, prepared["game"]
            )

            if isinstance(resolved_game, dict):
                game_id = resolved_game.get(
                    "id",
                    resolved_game.get("game_id"),
                )
            else:
                game_id = resolved_game

            if type(game_id) is not int or game_id < 1:
                raise RepositoryValidationError(
                    "Invalid or unknown project game"
                )

            game = conn.execute("""
                SELECT id
                FROM lottery.games
                WHERE id = %s
            """, (game_id,)).fetchone()

            if game is None:
                raise RepositoryValidationError(
                    "Resolved game does not exist"
                )

            project_id = uuid4()
            revision_id = uuid4()

            conn.execute("""
                INSERT INTO workspace.projects (
                    id,
                    game_id,
                    name,
                    status,
                    lock_version,
                    metadata
                )
                VALUES (%s, %s, %s, 'active', 0, %s)
            """, (
                project_id,
                game_id,
                prepared["name"],
                Jsonb({
                    "creation_source": "postgres_repository",
                    "production_ready": False,
                }),
            ))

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
                    %s, %s, 1, %s, %s,
                    %s, %s, FALSE, %s, NULL
                )
            """, (
                revision_id,
                project_id,
                prepared.get("schema_version", 1),
                "Initial project creation",
                Jsonb(prepared.get("global_options", {})),
                Jsonb(prepared.get("game_setup", {})),
                Jsonb(prepared),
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
                    "play_type",
                    "draw",
                    "fireball",
                    "mode",
                ):
                    if key not in original:
                        continue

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

            updated = conn.execute("""
                UPDATE workspace.projects
                SET current_revision = 1,
                    lock_version = 1
                WHERE id = %s
                  AND current_revision IS NULL
                  AND lock_version = 0
            """, (project_id,))

            if updated.rowcount != 1:
                raise RepositoryIntegrityError(
                    "Initial project head update failed"
                )

            row = self.reader._get_row(
                conn, project_id
            )

            snapshot = ProjectSnapshot.from_document(
                self.reader._summary(row),
                revision_id,
                prepared,
            )

            conn.execute("""
                UPDATE workspace.project_revisions
                SET source_checksum = %s
                WHERE id = %s
            """, (
                snapshot.document_checksum,
                revision_id,
            ))

            row = self.reader._get_row(
                conn, project_id
            )

            # Reuse the accepted reader integrity checks.
            return self.reader._snapshot(conn, row)
