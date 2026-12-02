"""Historical result persistence interfaces.

Concrete PostgreSQL implementations are introduced in later
sprints. These contracts perform no database operations.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from .historical_models import (
    BonusStatus,
    HistoricalDraw,
    HistoricalDrawKey,
    HistoricalDrawPage,
    HistoricalDrawQuery,
    HistoricalDrawRecord,
    HistoricalResult,
    HistoricalRevision,
    VerificationStatus,
)


@runtime_checkable
class HistoricalDrawReader(Protocol):

    def get_draw(
        self,
        draw_id: int,
    ) -> HistoricalDraw | None:
        ...

    def find_draw(
        self,
        key: HistoricalDrawKey,
    ) -> HistoricalDraw | None:
        ...

    def get_current_result(
        self,
        draw_id: int,
    ) -> HistoricalDrawRecord | None:
        """Return the latest published revision."""
        ...

    def list_current_results(
        self,
        query: HistoricalDrawQuery,
    ) -> HistoricalDrawPage:
        """Filter current published results with stable ordering."""
        ...


@runtime_checkable
class HistoricalRevisionReader(Protocol):

    def get_revision(
        self,
        revision_id: int,
    ) -> HistoricalRevision | None:
        ...

    def list_revisions(
        self,
        draw_id: int,
    ) -> tuple[HistoricalRevision, ...]:
        ...


@runtime_checkable
class HistoricalDrawWriter(Protocol):

    def ensure_draw(
        self,
        *,
        game_id: int,
        key: HistoricalDrawKey,
        period_order: int,
        timezone: str,
        drawn_at: datetime | None = None,
    ) -> HistoricalDraw:
        """Resolve or create a drawing without changing its identity."""
        ...

    def create_draft_revision(
        self,
        *,
        draw_id: int,
        result: HistoricalResult,
        verification_status: VerificationStatus,
        bonus_status: BonusStatus,
        revision_reason: str | None = None,
    ) -> HistoricalRevision:
        """Persist a draft and its ordered number pools atomically."""
        ...


@runtime_checkable
class HistoricalPublicationRepository(Protocol):

    def bind_historical_profile(
        self,
        revision_id: int,
    ) -> HistoricalRevision:
        ...

    def publish_revision(
        self,
        revision_id: int,
    ) -> HistoricalRevision:
        """Publish through the accepted database validation path."""
        ...


@runtime_checkable
class HistoricalResultsRepository(
    HistoricalDrawReader,
    HistoricalRevisionReader,
    HistoricalDrawWriter,
    HistoricalPublicationRepository,
    Protocol,
):
    """Combined historical persistence interface."""
