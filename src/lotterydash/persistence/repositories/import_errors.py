"""Transactional historical import diagnostic persistence."""

from uuid import UUID

from ..connection import Database
from ..provenance_models import (
    FrozenJSON,
    ImportErrorInput,
    ImportErrorRecord,
    uuid_value,
)


class ImportErrorRepositoryError(RuntimeError):
    """Import error persistence failure."""


class ImportErrorBatchNotFound(ImportErrorRepositoryError):
    """The requested import batch does not exist."""


class ImportErrorBatchUnavailable(ImportErrorRepositoryError):
    """The import batch no longer accepts diagnostic events."""


class PostgresImportErrorRepository:
    """Append diagnostic events without implicit deduplication."""

    def __init__(self, database=None):
        self._database = (
            database if database is not None else Database()
        )

    @staticmethod
    def _lock(connection):
        connection.execute(
            "SELECT lottery.lock_historical_write()"
        )

    @staticmethod
    def _error_sql():
        return (
            "SELECT *, payload::text AS payload_text "
            "FROM ingestion.import_errors"
        )

    @staticmethod
    def _error(row):
        payload_text = row["payload_text"]

        payload = (
            None if payload_text is None
            else FrozenJSON(payload_text)
        )

        return ImportErrorRecord(
            error_id=row["id"],
            error=ImportErrorInput(
                batch_id=row["batch_id"],
                error_code=row["error_code"],
                message=row["message"],
                external_draw_id=row["external_draw_id"],
                payload=payload,
            ),
            created_at=row["created_at"],
        )

    @staticmethod
    def _require_batch(connection, batch_id, *, for_write=False):
        sql = (
            "SELECT id, status "
            "FROM ingestion.import_batches WHERE id = %s"
        )

        if for_write:
            sql += " FOR UPDATE"

        row = connection.execute(sql, (batch_id,)).fetchone()

        if row is None:
            raise ImportErrorBatchNotFound(
                f"Import batch {batch_id} does not exist"
            )

        if for_write and row["status"] not in ("pending", "running"):
            raise ImportErrorBatchUnavailable(
                f"Import batch {batch_id} is {row['status']}"
            )

        return row

    def record_import_error(
        self, error: ImportErrorInput
    ) -> ImportErrorRecord:
        if not isinstance(error, ImportErrorInput):
            raise TypeError("error must be ImportErrorInput")

        with self._database.transaction() as connection:
            self._lock(connection)

            self._require_batch(
                connection, error.batch_id, for_write=True
            )

            payload = (
                None if error.payload is None
                else error.payload.encoded
            )

            row = connection.execute(
                """
                INSERT INTO ingestion.import_errors (
                    batch_id,
                    external_draw_id,
                    error_code,
                    message,
                    payload
                )
                VALUES (%s, %s, %s, %s, %s::jsonb)
                RETURNING id
                """,
                (
                    error.batch_id,
                    error.external_draw_id,
                    error.error_code,
                    error.message,
                    payload,
                ),
            ).fetchone()

            if row is None:
                raise ImportErrorRepositoryError(
                    "Import error insertion returned no identity"
                )

            error_id = row["id"]

            stored = connection.execute(
                self._error_sql() + " WHERE id = %s",
                (error_id,),
            ).fetchone()

            if stored is None:
                raise ImportErrorRepositoryError(
                    "Inserted diagnostic event cannot be read"
                )

            result = self._error(stored)

            if result.error_id != error_id or result.error != error:
                raise ImportErrorRepositoryError(
                    "Diagnostic event round-trip mismatch"
                )

        return result

    def list_import_errors(
        self, batch_id: UUID
    ) -> tuple[ImportErrorRecord, ...]:
        uuid_value(batch_id, "batch_id")

        with self._database.transaction() as connection:
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            self._require_batch(connection, batch_id)

            rows = connection.execute(
                self._error_sql()
                + " WHERE batch_id = %s ORDER BY id",
                (batch_id,),
            ).fetchall()

            return tuple(self._error(row) for row in rows)
