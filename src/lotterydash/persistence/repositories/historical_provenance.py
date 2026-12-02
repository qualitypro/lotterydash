"""Unified historical provenance facade; each operation retains its repository transaction."""
from uuid import UUID
from ..provenance_models import (DataSourceDefinition, DataSource, GameDataSourceDefinition, GameDataSource, ImportBatchRequest, ImportBatch, SourceObservationInput, SourceObservation, ImportErrorInput, ImportErrorRecord)
from ..connection import Database
from .provenance_registry import PostgresProvenanceRegistry
from .import_batches import PostgresImportBatchRepository
from .source_observations import PostgresSourceObservationRepository
from .import_errors import PostgresImportErrorRepository


class PostgresHistoricalProvenanceRepository:
    def __init__(self, database=None):
        self._database = database if database is not None else Database()
        self._registry = PostgresProvenanceRegistry(self._database)
        self._batches = PostgresImportBatchRepository(self._database)
        self._observations = PostgresSourceObservationRepository(self._database)
        self._errors = PostgresImportErrorRepository(self._database)

    def ensure_source(self, definition: DataSourceDefinition) -> DataSource:
        return self._registry.ensure_source(definition)

    def get_source(self, source_id: int) -> DataSource:
        return self._registry.get_source(source_id)

    def find_source(self, code: str) -> DataSource | None:
        return self._registry.find_source(code)

    def list_sources(self, *, include_inactive: bool=False) -> tuple[DataSource, ...]:
        return self._registry.list_sources(include_inactive=include_inactive)

    def ensure_game_source(self, definition: GameDataSourceDefinition) -> GameDataSource:
        return self._registry.ensure_game_source(definition)

    def get_game_source(self, game_data_source_id: int) -> GameDataSource:
        return self._registry.get_game_source(game_data_source_id)

    def list_game_sources(self, game_id: int, *, enabled_only: bool=False) -> tuple[GameDataSource, ...]:
        return self._registry.list_game_sources(game_id, enabled_only=enabled_only)

    def create_batch(self, request: ImportBatchRequest) -> ImportBatch:
        return self._batches.create_batch(request)

    def get_batch(self, batch_id: UUID) -> ImportBatch:
        return self._batches.get_batch(batch_id)

    def start_batch(self, batch_id: UUID) -> ImportBatch:
        return self._batches.start_batch(batch_id)

    def complete_batch(self, batch_id: UUID) -> ImportBatch:
        return self._batches.complete_batch(batch_id)

    def fail_batch(self, batch_id: UUID) -> ImportBatch:
        return self._batches.fail_batch(batch_id)

    def cancel_batch(self, batch_id: UUID) -> ImportBatch:
        return self._batches.cancel_batch(batch_id)

    def record_observation(self, observation: SourceObservationInput) -> SourceObservation:
        return self._observations.record_observation(observation)

    def get_observation(self, observation_id: int) -> SourceObservation:
        return self._observations.get_observation(observation_id)

    def list_draw_observations(self, draw_id: int) -> tuple[SourceObservation, ...]:
        return self._observations.list_draw_observations(draw_id)

    def list_batch_observations(self, batch_id: UUID) -> tuple[SourceObservation, ...]:
        return self._observations.list_batch_observations(batch_id)

    def record_import_error(self, error: ImportErrorInput) -> ImportErrorRecord:
        return self._errors.record_import_error(error)

    def list_import_errors(self, batch_id: UUID) -> tuple[ImportErrorRecord, ...]:
        return self._errors.list_import_errors(batch_id)
