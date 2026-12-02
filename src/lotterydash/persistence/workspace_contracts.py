"""Storage contract shared by desktop workspace adapters."""

from typing import Protocol, runtime_checkable

from .workspace_models import (
    WorkspaceBackend,
    WorkspaceProjectInfo,
    WorkspaceProjectRef,
    WorkspaceSnapshot,
    WorkspaceVersion,
)


@runtime_checkable
class WorkspaceStore(Protocol):

    @property
    def backend(self) -> WorkspaceBackend:
        ...

    def list_projects(
        self,
    ) -> tuple[WorkspaceProjectInfo, ...]:
        ...

    def open_project(
        self,
        reference: WorkspaceProjectRef,
    ) -> WorkspaceSnapshot:
        ...

    def create_project(
        self,
        document: dict,
    ) -> WorkspaceSnapshot:
        ...

    def save_project(
        self,
        version: WorkspaceVersion,
        document: dict,
    ) -> WorkspaceSnapshot:
        ...
