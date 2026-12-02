"""Repository contracts for historical ingestion provenance."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from .provenance_models import (
    DataSource,
    DataSourceDefinition,
    GameDataSource,
    GameDataSourceDefinition,
    ImportBatch,
    ImportBatchRequest,
    ImportErrorInput,
    ImportErrorRecord,
    SourceObservation,
    SourceObservationInput,
)


@runtime_checkable
class DataSourceRepository(Protocol):

    def ensure_source(
        self,
        definition: DataSourceDefinition,
    ) -> DataSource: ...

    def get_source(
        self,
        source_id: int,
    ) -> DataSource: ...

    def find_source(
        self,
        code: str,
    ) -> DataSource | None: ...

    def list_sources(
        self,
        *,
        include_inactive: bool = False,
    ) -> tuple[DataSource, ...]: ...


@runtime_checkable
class GameDataSourceRepository(Protocol):

    def ensure_game_source(
        self,
        definition: GameDataSourceDefinition,
    ) -> GameDataSource: ...

    def get_game_source(
        self,
        game_data_source_id: int,
    ) -> GameDataSource: ...

    def list_game_sources(
        self,
        game_id: int,
        *,
        enabled_only: bool = False,
    ) -> tuple[GameDataSource, ...]: ...


@runtime_checkable
class ImportBatchRepository(Protocol):

    def create_batch(
        self,
        request: ImportBatchRequest,
    ) -> ImportBatch: ...

    def get_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch: ...

    def start_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch: ...

    def complete_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch: ...

    def fail_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch: ...

    def cancel_batch(
        self,
        batch_id: UUID,
    ) -> ImportBatch: ...


@runtime_checkable
class SourceObservationRepository(Protocol):

    def record_observation(
        self,
        observation: SourceObservationInput,
    ) -> SourceObservation: ...

    def get_observation(
        self,
        observation_id: int,
    ) -> SourceObservation: ...

    def list_draw_observations(
        self,
        draw_id: int,
    ) -> tuple[SourceObservation, ...]: ...

    def list_batch_observations(
        self,
        batch_id: UUID,
    ) -> tuple[SourceObservation, ...]: ...


@runtime_checkable
class ImportErrorRepository(Protocol):

    def record_import_error(
        self,
        error: ImportErrorInput,
    ) -> ImportErrorRecord: ...

    def list_import_errors(
        self,
        batch_id: UUID,
    ) -> tuple[ImportErrorRecord, ...]: ...


@runtime_checkable
class HistoricalProvenanceRepository(
    DataSourceRepository,
    GameDataSourceRepository,
    ImportBatchRepository,
    SourceObservationRepository,
    ImportErrorRepository,
    Protocol,
):
    """Combined historical ingestion repository interface."""
