"""Transactional historical import batch persistence."""

from uuid import UUID

from ..connection import Database
from ..provenance_models import (
    FrozenJSON,
    ImportBatch,
    ImportBatchRequest,
    ImportBatchStatus,
    require,
    require_batch_transition,
    uuid_value,
)


class ImportBatchRepositoryError(RuntimeError):
    """Import batch persistence invariant failure."""


class ImportBatchNotFound(ImportBatchRepositoryError):
    """Requested import batch does not exist."""


class ImportBatchSourceNotFound(ImportBatchRepositoryError):
    """Requested game source mapping does not exist."""


class ImportBatchSourceUnavailable(ImportBatchRepositoryError):
    """Game source mapping is not eligible for a new import."""


class ImportBatchSourceConflict(ImportBatchRepositoryError):
    """Game source mapping belongs to a different game."""


class PostgresImportBatchRepository:
    """Manage import batch lifecycle using serialized transactions."""

    def __init__(self, database=None):
        self._database = (
            Database() if database is None else database
        )

    @staticmethod
    def _lock(connection):
        connection.execute(
            "SELECT lottery.lock_historical_write()"
        )

    @staticmethod
    def _batch_sql():
        return """
            SELECT *,
                   metadata::text AS metadata_text
            FROM ingestion.import_batches
        """

    @staticmethod
    def _batch(row):
        return ImportBatch(
            batch_id=row["id"],
            request=ImportBatchRequest(
                game_data_source_id=row["game_data_source_id"],
                game_id=row["game_id"],
                requested_from=row["requested_from"],
                requested_until=row["requested_until"],
                artifact_sha256=row["artifact_sha256"],
                metadata=FrozenJSON(row["metadata_text"]),
            ),
            status=ImportBatchStatus(row["status"]),
            created_at=row["created_at"],
            completed_at=row["completed_at"],
        )

    def _get_batch(
        self,
        connection,
        batch_id,
        *,
        for_update=False,
    ):
        statement = self._batch_sql() + " WHERE id = %s"

        if for_update:
            statement += " FOR UPDATE"

        row = connection.execute(
            statement,
            (batch_id,),
        ).fetchone()

        if row is None:
            raise ImportBatchNotFound(
                f"Import batch {batch_id} not found"
            )

        return self._batch(row)

    @staticmethod
    def _require_eligible_source(connection, request):
        row = connection.execute(
            """
            SELECT
                m.game_id,
                m.is_enabled,
                s.is_active
            FROM ingestion.game_data_sources m
            JOIN ingestion.data_sources s
              ON s.id = m.source_id
            WHERE m.id = %s
            """,
            (request.game_data_source_id,),
        ).fetchone()

        if row is None:
            raise ImportBatchSourceNotFound(
                "Game source mapping "
                f"{request.game_data_source_id} not found"
            )

        if row["game_id"] != request.game_id:
            raise ImportBatchSourceConflict(
                "Game source mapping belongs to a different game"
            )

        if not row["is_enabled"]:
            raise ImportBatchSourceUnavailable(
                "Game source mapping is disabled"
            )

        if not row["is_active"]:
            raise ImportBatchSourceUnavailable(
                "Data source is inactive"
            )

    def create_batch(
        self,
        request: ImportBatchRequest,
    ) -> ImportBatch:
        require(
            isinstance(request, ImportBatchRequest),
            "ImportBatchRequest required",
        )

        with self._database.transaction() as connection:

            self._lock(connection)

            self._require_eligible_source(
                connection,
                request,
            )

            row = connection.execute(
                """
                INSERT INTO ingestion.import_batches (
                    game_data_source_id,
                    game_id,
                    requested_from,
                    requested_until,
                    artifact_sha256,
                    metadata
                )
                VALUES (%s,%s,%s,%s,%s,%s::jsonb)
                RETURNING id
                """,
                (
                    request.game_data_source_id,
                    request.game_id,
                    request.requested_from,
                    request.requested_until,
                    request.artifact_sha256,
                    request.metadata.encoded,
                ),
            ).fetchone()

            result = self._get_batch(
                connection,
                row["id"],
            )

            if (
                result.request != request
                or result.status is not ImportBatchStatus.PENDING
                or result.completed_at is not None
            ):
                raise ImportBatchRepositoryError(
                    "Created import batch round trip changed"
                )

            return result

    def get_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch:
        uuid_value(batch_id, "batch_id")

        with self._database.transaction() as connection:
            return self._get_batch(
                connection,
                batch_id,
            )

    def _transition(self, batch_id, target):
        uuid_value(batch_id, "batch_id")

        with self._database.transaction() as connection:

            self._lock(connection)

            previous = self._get_batch(
                connection,
                batch_id,
                for_update=True,
            )

            require_batch_transition(
                previous.status,
                target,
            )

            row = connection.execute(
                """
                UPDATE ingestion.import_batches
                SET
                    status = %s,
                    completed_at = CASE
                        WHEN %s THEN
                            GREATEST(
                                clock_timestamp(),
                                created_at
                            )
                        ELSE NULL
                    END
                WHERE id = %s
                  AND status = %s
                RETURNING id
                """,
                (
                    target.value,
                    target.terminal,
                    batch_id,
                    previous.status.value,
                ),
            ).fetchone()

            if row is None:
                raise ImportBatchRepositoryError(
                    "Import batch transition lost its expected state"
                )

            result = self._get_batch(
                connection,
                batch_id,
            )

            if (
                result.batch_id != previous.batch_id
                or result.request != previous.request
                or result.created_at != previous.created_at
                or result.status is not target
                or target.terminal
                    != (result.completed_at is not None)
            ):
                raise ImportBatchRepositoryError(
                    "Import batch transition round trip changed"
                )

            return result

    def start_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch:
        return self._transition(
            batch_id,
            ImportBatchStatus.RUNNING,
        )

    def complete_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch:
        return self._transition(
            batch_id,
            ImportBatchStatus.COMPLETED,
        )

    def fail_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch:
        return self._transition(
            batch_id,
            ImportBatchStatus.FAILED,
        )

    def cancel_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch:
        return self._transition(
            batch_id,
            ImportBatchStatus.CANCELLED,
        )
