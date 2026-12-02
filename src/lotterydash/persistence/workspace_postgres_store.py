"""Workspace adapter backed by accepted PostgreSQL repositories."""

from uuid import UUID

from .repositories.project_repository import (
    PostgresProjectRepository,
)

from .repository_models import ProjectToken

from .repository_errors import (
    RepositoryValidationError,
    RepositoryIntegrityError,
)

from .workspace_models import (
    WorkspaceBackend,
    WorkspaceProjectRef,
    WorkspaceProjectInfo,
    WorkspaceVersion,
    WorkspaceSnapshot,
    WorkspaceBackendMismatchError,
)


class PostgresWorkspaceStore:

    backend = WorkspaceBackend.POSTGRESQL

    def __init__(self, repository=None):
        self.repository = (
            repository
            if repository is not None
            else PostgresProjectRepository()
        )

    def _identity(self, reference):
        if not isinstance(reference, WorkspaceProjectRef):
            raise RepositoryValidationError(
                "Invalid workspace reference."
            )

        if reference.backend != self.backend:
            raise WorkspaceBackendMismatchError(
                "Project does not belong to PostgreSQL."
            )

        try:
            identity = UUID(reference.project_id)

        except (ValueError, TypeError) as exc:
            raise RepositoryValidationError(
                "Invalid PostgreSQL project UUID."
            ) from exc

        if str(identity) != reference.project_id:
            raise RepositoryValidationError(
                "Project UUID must be canonical."
            )

        return identity

    def _reference(self, token):
        return WorkspaceProjectRef(
            self.backend,
            str(token.project_id),
        )

    def _snapshot(self, snapshot):
        document = snapshot.document
        summary = snapshot.summary
        token = summary.token

        if summary.status != "active":
            raise RepositoryValidationError(
                "Archived projects cannot be opened for editing."
            )

        reference = self._reference(token)

        info = WorkspaceProjectInfo(
            reference,
            summary.name,
            document["game"],
        )

        version = WorkspaceVersion(
            reference,
            str(token.revision_number),
            str(token.lock_version),
        )

        result = WorkspaceSnapshot.from_document(
            info,
            version,
            document,
        )

        if result.checksum != snapshot.document_checksum:
            raise RepositoryIntegrityError(
                "Project document checksum mismatch."
            )

        return result

    def _token(self, version):
        if not isinstance(version, WorkspaceVersion):
            raise RepositoryValidationError(
                "Invalid workspace version."
            )

        identity = self._identity(version.project)

        try:
            revision = int(version.revision)
            lock = int(version.concurrency_token)

        except (ValueError, TypeError) as exc:
            raise RepositoryValidationError(
                "Invalid PostgreSQL revision token."
            ) from exc

        if (
            revision < 1
            or lock < 0
            or str(revision) != version.revision
            or str(lock) != version.concurrency_token
        ):
            raise RepositoryValidationError(
                "Invalid PostgreSQL revision token."
            )

        return ProjectToken(
            identity,
            revision,
            lock,
        )

    def list_projects(self):
        projects = []

        for summary in self.repository.list_projects():
            snapshot = self.repository.get_project(
                summary.token.project_id
            )

            projects.append(
                self._snapshot(snapshot).info
            )

        return tuple(projects)

    def open_project(self, reference):
        identity = self._identity(reference)

        return self._snapshot(
            self.repository.get_project(identity)
        )

    def create_project(self, document):
        return self._snapshot(
            self.repository.create_project(document)
        )

    def save_project(self, version, document):
        token = self._token(version)

        return self._snapshot(
            self.repository.save_project(
                token,
                document,
                reason="Desktop workspace save",
            )
        )
