"""Persistence contracts for project autosave and recovery."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from .repository_models import ProjectToken
from .draft_models import DraftToken, DraftSnapshot


@runtime_checkable
class DraftRepository(Protocol):
    def list_drafts(
        self, project_id: UUID
    ) -> tuple[DraftSnapshot, ...]:
        ...

    def get_draft(
        self, project_id: UUID, *, draft_key: str = "autosave"
    ) -> DraftSnapshot:
        ...

    def create_draft(
        self,
        base_token: ProjectToken,
        document: dict,
        *,
        draft_key: str = "autosave",
    ) -> DraftSnapshot:
        ...

    def save_draft(
        self, token: DraftToken, document: dict
    ) -> DraftSnapshot:
        ...

    def discard_draft(self, token: DraftToken) -> None:
        ...
