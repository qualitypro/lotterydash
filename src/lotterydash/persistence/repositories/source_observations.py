"""Transactional, append-only historical source observations."""

from uuid import UUID

from ..connection import Database
from ..provenance_models import (
    ComparisonStatus,
    FrozenJSON,
    SourceObservation,
    SourceObservationInput,
    positive_id,
    require,
    uuid_value,
)


class SourceObservationRepositoryError(RuntimeError):
    """Source observation persistence invariant failure."""


class SourceObservationNotFound(SourceObservationRepositoryError):
    """Requested observation or referenced identity does not exist."""


class SourceObservationConflict(SourceObservationRepositoryError):
    """Observation identity or immutable evidence conflicts."""


class SourceObservationBatchUnavailable(SourceObservationRepositoryError):
    """Import batch cannot accept new observations."""


class PostgresSourceObservationRepository:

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
    def _observation_sql():
        return """
            SELECT *,
                   payload::text AS payload_text,
                   ingestion.source_payload_checksum_v1(payload)
                       AS derived_checksum
            FROM ingestion.draw_source_records
        """

    @staticmethod
    def _observation(row):
        if row["payload_checksum"] != row["derived_checksum"]:
            raise SourceObservationRepositoryError(
                "Stored source payload checksum mismatch"
            )

        return SourceObservation(
            observation_id=row["id"],
            observation=SourceObservationInput(
                batch_id=row["batch_id"],
                game_data_source_id=row["game_data_source_id"],
                game_id=row["game_id"],
                draw_id=row["draw_id"],
                external_draw_id=row["external_draw_id"],
                payload=FrozenJSON(row["payload_text"]),
                comparison_status=ComparisonStatus(
                    row["comparison_status"]
                ),
                revision_id=row["revision_id"],
            ),
            payload_checksum=row["payload_checksum"],
            observed_at=row["observed_at"],
        )

    def _get_observation(self, connection, observation_id):
        row = connection.execute(
            self._observation_sql() + " WHERE id = %s",
            (observation_id,),
        ).fetchone()

        if row is None:
            raise SourceObservationNotFound(
                f"Observation {observation_id} not found"
            )

        return self._observation(row)

    def _find_observation(self, connection, observation):
        row = connection.execute(
            self._observation_sql() + """
                WHERE batch_id = %s
                  AND external_draw_id = %s
            """,
            (
                observation.batch_id,
                observation.external_draw_id,
            ),
        ).fetchone()

        return None if row is None else self._observation(row)

    @staticmethod
    def _require_running_batch(connection, observation):
        row = connection.execute(
            """
            SELECT game_data_source_id, game_id, status
            FROM ingestion.import_batches
            WHERE id = %s
            FOR UPDATE
            """,
            (observation.batch_id,),
        ).fetchone()

        if row is None:
            raise SourceObservationNotFound(
                "Import batch does not exist"
            )

        if (
            row["game_data_source_id"]
                != observation.game_data_source_id
            or row["game_id"] != observation.game_id
        ):
            raise SourceObservationConflict(
                "Observation does not match import batch identity"
            )

        if row["status"] != "running":
            raise SourceObservationBatchUnavailable(
                "New observations require a running import batch"
            )

    @staticmethod
    def _require_draw(connection, observation):
        row = connection.execute(
            """
            SELECT game_id
            FROM lottery.draws
            WHERE id = %s
            """,
            (observation.draw_id,),
        ).fetchone()

        if row is None:
            raise SourceObservationNotFound(
                "Historical draw does not exist"
            )

        if row["game_id"] != observation.game_id:
            raise SourceObservationConflict(
                "Observation draw belongs to a different game"
            )

    @staticmethod
    def _require_revision(connection, observation):
        if observation.revision_id is None:
            return

        row = connection.execute(
            """
            SELECT draw_id, game_id
            FROM lottery.draw_revisions
            WHERE id = %s
            """,
            (observation.revision_id,),
        ).fetchone()

        if row is None:
            raise SourceObservationNotFound(
                "Historical revision does not exist"
            )

        if (
            row["draw_id"] != observation.draw_id
            or row["game_id"] != observation.game_id
        ):
            raise SourceObservationConflict(
                "Revision does not match observation identity"
            )

    def record_observation(
        self,
        observation: SourceObservationInput,
    ) -> SourceObservation:
        require(
            isinstance(observation, SourceObservationInput),
            "SourceObservationInput required",
        )

        with self._database.transaction() as connection:
            self._lock(connection)

            existing = self._find_observation(
                connection, observation
            )

            if existing is not None:
                if existing.observation != observation:
                    raise SourceObservationConflict(
                        "Conflicting immutable source observation"
                    )

                return existing

            self._require_running_batch(connection, observation)
            self._require_draw(connection, observation)
            self._require_revision(connection, observation)

            row = connection.execute(
                """
                INSERT INTO ingestion.draw_source_records (
                    batch_id,
                    game_data_source_id,
                    game_id,
                    draw_id,
                    revision_id,
                    external_draw_id,
                    payload,
                    payload_checksum,
                    comparison_status
                )
                VALUES (
                    %s,%s,%s,%s,%s,%s,%s::jsonb,
                    ingestion.source_payload_checksum_v1(
                        %s::jsonb
                    ),
                    %s
                )
                RETURNING id
                """,
                (
                    observation.batch_id,
                    observation.game_data_source_id,
                    observation.game_id,
                    observation.draw_id,
                    observation.revision_id,
                    observation.external_draw_id,
                    observation.payload.encoded,
                    observation.payload.encoded,
                    observation.comparison_status.value,
                ),
            ).fetchone()

            result = self._get_observation(
                connection, row["id"]
            )

            if (
                result.observation_id != row["id"]
                or result.observation != observation
            ):
                raise SourceObservationRepositoryError(
                    "Observation round trip changed"
                )

            return result

    def get_observation(
        self,
        observation_id: int,
    ) -> SourceObservation:
        positive_id(observation_id, "observation_id")

        with self._database.transaction() as connection:
            return self._get_observation(
                connection, observation_id
            )

    def list_draw_observations(
        self,
        draw_id: int,
    ) -> tuple[SourceObservation, ...]:
        positive_id(draw_id, "draw_id")

        with self._database.transaction() as connection:
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            row = connection.execute(
                "SELECT id FROM lottery.draws WHERE id = %s",
                (draw_id,),
            ).fetchone()

            if row is None:
                raise SourceObservationNotFound(
                    "Historical draw does not exist"
                )

            return tuple(
                self._observation(row)
                for row in connection.execute(
                    self._observation_sql()
                    + " WHERE draw_id = %s ORDER BY id",
                    (draw_id,),
                ).fetchall()
            )

    def list_batch_observations(
        self,
        batch_id: UUID,
    ) -> tuple[SourceObservation, ...]:
        uuid_value(batch_id, "batch_id")

        with self._database.transaction() as connection:
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            row = connection.execute(
                """
                SELECT id FROM ingestion.import_batches
                WHERE id = %s
                """,
                (batch_id,),
            ).fetchone()

            if row is None:
                raise SourceObservationNotFound(
                    "Import batch does not exist"
                )

            return tuple(
                self._observation(row)
                for row in connection.execute(
                    self._observation_sql()
                    + " WHERE batch_id = %s ORDER BY id",
                    (batch_id,),
                ).fetchall()
            )
