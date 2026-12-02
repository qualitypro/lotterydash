"""UI-independent workspace lifecycle coordinator.

The service owns session state, not widgets or database
connections. Storage adapters are explicitly injected.

This service is intended for single-threaded desktop use.
"""

from .workspace_contracts import WorkspaceStore
from .workspace_models import (
    WorkspaceBackend,
    WorkspaceProjectRef,
    WorkspaceProjectInfo,
    WorkspaceSnapshot,
    WorkspaceSession,
    WorkspaceBackendMismatchError,
    NoActiveProjectError,
    UnsavedChangesError,
    freeze_document,
)
from .repository_errors import (
    RepositoryValidationError,
    RepositoryIntegrityError,
)


class WorkspaceService:

    def __init__(self, store: WorkspaceStore):
        if not isinstance(store, WorkspaceStore):
            raise RepositoryValidationError(
                "Invalid workspace storage adapter."
            )

        if not isinstance(store.backend, WorkspaceBackend):
            raise RepositoryValidationError(
                "Invalid storage backend."
            )

        self._store = store
        self._backend = store.backend
        self._session = None

    @property
    def backend(self):
        return self._backend

    @property
    def session(self):
        return self._session

    @property
    def has_active_project(self):
        return self._session is not None

    @property
    def is_dirty(self):
        return (
            self._session is not None
            and self._session.is_dirty
        )

    def _require_backend(self):
        if self._store.backend != self._backend:
            raise WorkspaceBackendMismatchError(
                "Storage adapter backend changed."
            )

    def _require_session(self):
        if self._session is None:
            raise NoActiveProjectError(
                "No active workspace project."
            )

        return self._session

    def _require_transition(self, discard_changes):
        if type(discard_changes) is not bool:
            raise RepositoryValidationError(
                "Invalid discard decision."
            )

        if self.is_dirty and not discard_changes:
            raise UnsavedChangesError(
                "Save or discard the active project first."
            )

    def _require_reference(self, reference):
        self._require_backend()

        if not isinstance(reference, WorkspaceProjectRef):
            raise RepositoryValidationError(
                "Invalid workspace project reference."
            )

        if reference.backend != self.backend:
            raise WorkspaceBackendMismatchError(
                "Project belongs to another backend."
            )

    def _validate_snapshot(
        self,
        snapshot,
        *,
        reference=None,
        expected_document=None,
    ):
        if not isinstance(snapshot, WorkspaceSnapshot):
            raise RepositoryIntegrityError(
                "Storage returned an invalid snapshot."
            )

        self._require_reference(snapshot.info.reference)

        if (
            reference is not None
            and snapshot.info.reference != reference
        ):
            raise RepositoryIntegrityError(
                "Storage returned a different project."
            )

        if (
            expected_document is not None
            and snapshot.document_bytes != expected_document
        ):
            raise RepositoryIntegrityError(
                "Storage returned a different document."
            )

        return snapshot

    def list_projects(self):
        self._require_backend()

        projects = tuple(self._store.list_projects())
        seen = set()

        for project in projects:
            if not isinstance(project, WorkspaceProjectInfo):
                raise RepositoryIntegrityError(
                    "Invalid project inventory."
                )

            self._require_reference(project.reference)

            if project.reference in seen:
                raise RepositoryIntegrityError(
                    "Duplicate project identity."
                )

            seen.add(project.reference)

        return projects

    def open_project(
        self,
        reference,
        *,
        discard_changes=False,
    ):
        self._require_reference(reference)
        self._require_transition(discard_changes)

        snapshot = self._validate_snapshot(
            self._store.open_project(reference),
            reference=reference,
        )

        session = WorkspaceSession.from_snapshot(snapshot)

        # Replace the active state only after success.
        self._session = session

        return session

    def create_project(
        self,
        document,
        *,
        discard_changes=False,
    ):
        self._require_backend()
        self._require_transition(discard_changes)

        expected = freeze_document(document)

        snapshot = self._validate_snapshot(
            self._store.create_project(document),
            expected_document=expected,
        )

        session = WorkspaceSession.from_snapshot(snapshot)
        self._session = session

        return session

    def replace_document(self, document):
        session = self._require_session()

        replacement = session.with_document(document)

        self._session = replacement

        return replacement

    def save_project(self):
        self._require_backend()
        session = self._require_session()

        # Avoid creating a revision for unchanged content.
        if not session.is_dirty:
            return session

        snapshot = self._validate_snapshot(
            self._store.save_project(
                session.version,
                session.document,
            ),
            reference=session.reference,
            expected_document=session.working_bytes,
        )

        if snapshot.version == session.version:
            raise RepositoryIntegrityError(
                "Storage did not advance the version."
            )

        if (
            snapshot.version.concurrency_token
            == session.version.concurrency_token
        ):
            raise RepositoryIntegrityError(
                "Storage did not advance the concurrency token."
            )

        replacement = WorkspaceSession.from_snapshot(
            snapshot
        )

        self._session = replacement

        return replacement

    def discard_changes(self):
        session = self._require_session()

        self._session = WorkspaceSession.from_snapshot(
            session.saved
        )

        return self._session

    def reload_project(self, *, discard_changes=False):
        session = self._require_session()

        return self.open_project(
            session.reference,
            discard_changes=discard_changes,
        )

    def close_project(self, *, discard_changes=False):
        self._require_transition(discard_changes)
        self._session = None
