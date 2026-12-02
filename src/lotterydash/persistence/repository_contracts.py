"""Repository interfaces independent of SQL and Qt."""

from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from .repository_models import (
    BinaryAsset,
    CalibrationSummary,
    FieldOffset,
    GameSummary,
    MappingSummary,
    PrintJobSummary,
    ProjectSnapshot,
    ProjectSummary,
    ProjectToken,
    RuleSummary,
)


@runtime_checkable
class GameRepository(Protocol):

    def list_games(
        self,
        *,
        include_inactive: bool = False,
    ) -> tuple[GameSummary, ...]:
        ...

    def get_game(
        self,
        jurisdiction_code: str,
        game_code: str,
    ) -> GameSummary:
        ...

    def list_rules(
        self,
        game_id: int,
    ) -> tuple[RuleSummary, ...]:
        ...


@runtime_checkable
class ProjectReader(Protocol):

    def list_projects(
        self,
        *,
        include_archived: bool = False,
    ) -> tuple[ProjectSummary, ...]:
        ...

    def get_project(
        self,
        project_id: UUID,
    ) -> ProjectSnapshot:
        ...

    def get_revision(
        self,
        project_id: UUID,
        revision_number: int,
    ) -> ProjectSnapshot:
        ...


@runtime_checkable
class ProjectRepository(ProjectReader, Protocol):

    def create_project(
        self,
        document: dict[str, Any],
        *,
        game_id: int | None = None,
    ) -> ProjectSnapshot:
        ...

    def save_project(
        self,
        token: ProjectToken,
        document: dict[str, Any],
        *,
        reason: str | None = None,
    ) -> ProjectSnapshot:
        """Append a revision or reject a stale token."""
        ...

    def archive_project(
        self,
        token: ProjectToken,
    ) -> ProjectSummary:
        """Archive without deleting revision history."""
        ...


@runtime_checkable
class MappingRepository(Protocol):

    def list_mappings(
        self,
        *,
        template_version_id: UUID | None = None,
    ) -> tuple[MappingSummary, ...]:
        ...

    def get_mapping(
        self,
        mapping_revision_id: UUID,
    ) -> MappingSummary:
        ...

    def get_mapping_document(
        self,
        mapping_revision_id: UUID,
    ) -> dict[str, Any]:
        ...


@runtime_checkable
class CalibrationRepository(Protocol):

    def get_profile(
        self,
        profile_id: UUID,
    ) -> CalibrationSummary:
        ...

    def list_profiles(
        self,
        mapping_revision_id: UUID,
    ) -> tuple[CalibrationSummary, ...]:
        ...

    def get_offsets(
        self,
        profile_id: UUID,
    ) -> tuple[FieldOffset, ...]:
        ...

    def get_positions(
        self,
        profile_id: UUID,
    ) -> dict[str, tuple[float, float]]:
        """Return calibrated PDF-point coordinates."""
        ...


@runtime_checkable
class AssetRepository(Protocol):

    def get_project_asset(
        self,
        asset_id: UUID,
    ) -> BinaryAsset:
        ...

    def get_template_asset(
        self,
        asset_id: UUID,
    ) -> BinaryAsset:
        ...


@runtime_checkable
class PrintJobReader(Protocol):

    def get_print_job(
        self,
        job_id: UUID,
    ) -> PrintJobSummary:
        ...

    def list_print_jobs(
        self,
        project_revision_id: UUID,
    ) -> tuple[PrintJobSummary, ...]:
        ...
