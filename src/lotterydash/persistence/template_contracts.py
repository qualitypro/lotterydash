"""Read-only playslip template repository contract."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from .template_models import (
    TemplateSummary,
    TemplateSnapshot,
    TemplateVersionSummary,
    TemplateVersionSnapshot,
)


@runtime_checkable
class TemplateRepository(Protocol):

    def list_templates(
        self,
        *,
        game_id: int | None = None,
        include_inactive: bool = False,
    ) -> tuple[TemplateSummary, ...]:
        ...

    def get_template(
        self,
        template_id: UUID,
    ) -> TemplateSnapshot:
        ...

    def get_template_by_code(
        self,
        code: str,
    ) -> TemplateSnapshot:
        ...

    def list_versions(
        self,
        template_id: UUID,
    ) -> tuple[TemplateVersionSummary, ...]:
        ...

    def get_version(
        self,
        template_version_id: UUID,
    ) -> TemplateVersionSnapshot:
        ...

    def get_template_version(
        self,
        template_id: UUID,
        version_number: int,
    ) -> TemplateVersionSnapshot:
        ...

    def get_latest_version(
        self,
        template_id: UUID,
    ) -> TemplateVersionSnapshot:
        ...
