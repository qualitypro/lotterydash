"""Explicit workspace construction without automatic fallback."""

from .workspace_models import WorkspaceBackend
from .workspace_service import WorkspaceService
from .repository_errors import RepositoryValidationError


def create_workspace(
    backend,
    *,
    json_directory=None,
    repository=None,
):
    try:
        selected = WorkspaceBackend(backend)

    except (ValueError, TypeError) as exc:
        raise RepositoryValidationError(
            "Unknown workspace storage backend."
        ) from exc

    if selected == WorkspaceBackend.JSON:
        if json_directory is None or repository is not None:
            raise RepositoryValidationError(
                "JSON storage requires an explicit directory."
            )

        from .workspace_json_store import JSONWorkspaceStore

        return WorkspaceService(
            JSONWorkspaceStore(json_directory)
        )

    if json_directory is not None:
        raise RepositoryValidationError(
            "PostgreSQL does not accept a JSON fallback directory."
        )

    from .workspace_postgres_store import PostgresWorkspaceStore

    return WorkspaceService(
        PostgresWorkspaceStore(repository)
    )
