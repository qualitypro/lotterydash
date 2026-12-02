"""Guarded PostgreSQL project lifecycle operations."""

from uuid import UUID

from PySide6.QtCore import QSignalBlocker

from .repository_models import ProjectToken
from .repository_errors import RepositoryValidationError
from .selector_controller import SelectionDecision
from .workspace_models import WorkspaceBackend
from .raw_editor_state import suspend_editor_notifications


class TransactionalProjectLifecycle:
    """Archive and restore without rewriting project history.

    Repository operations own database transactions.
    Active editor state is staged before an archive commit
    and recovered if the repository operation fails.
    """

    def __init__(self, adapter):
        self.adapter = adapter
        self.workspace = adapter.workspace

        if self.workspace.backend != WorkspaceBackend.POSTGRESQL:
            raise RepositoryValidationError(
                "Lifecycle management requires PostgreSQL."
            )

        self.repository = self.workspace._store.repository

    def _require_idle(self):
        if self.adapter._busy:
            raise RepositoryValidationError(
                "A workspace operation is already running."
            )

        if self.adapter.recovery_required:
            raise RepositoryValidationError(
                "Editor recovery is required."
            )

    @staticmethod
    def _token(session):
        return ProjectToken(
            project_id=UUID(session.reference.project_id),
            revision_number=int(session.version.revision),
            lock_version=int(session.version.concurrency_token),
        )

    @staticmethod
    def _require_token(token):
        if not isinstance(token, ProjectToken):
            raise RepositoryValidationError(
                "A valid project concurrency token is required."
            )

    def list_archived(self):
        self._require_idle()

        return tuple(
            item
            for item in self.repository.list_projects(
                include_archived=True
            )
            if item.status == "archived"
        )

    def archive_active(self, *, decide=None):
        self._require_idle()

        adapter = self.adapter
        guard = adapter.guard
        session = self.workspace.session

        if guard is None or session is None:
            raise RepositoryValidationError(
                "Open a project before archiving."
            )

        adapter._busy = True

        try:
            with guard._operation():
                if guard.is_dirty:
                    decision = (
                        decide(session)
                        if decide is not None
                        else SelectionDecision.CANCEL
                    )

                    if not isinstance(
                        decision, SelectionDecision
                    ):
                        raise RepositoryValidationError(
                            "Invalid lifecycle decision."
                        )

                    if decision == SelectionDecision.CANCEL:
                        return None

                    if decision == SelectionDecision.SAVE:
                        guard._save()

                # A successful Save is intentionally retained
                # if the subsequent archive operation fails.
                session = self.workspace.session
                token = self._token(session)
                previous = guard._snapshot()

                window = adapter.window
                old_loading = getattr(
                    window, "_loading_project", False
                )

                try:
                    window._loading_project = True

                    # Stage the empty editor before committing.
                    # No potentially failing editor operations
                    # are required after a successful commit.
                    with suspend_editor_notifications(
                        adapter.editor
                    ):
                        with QSignalBlocker(
                            window.game_selector
                        ):
                            window.project = None
                            window.project_path = None

                        adapter.editor.clear_all()
                        window.plays = []

                        window._game_changed()
                        window._refresh_project_status()

                    # Capture before the repository commit so
                    # capture failures remain recoverable.
                    empty_baseline = (
                        adapter._capture_empty_baseline()
                    )

                    result = self.repository.archive_project(
                        token
                    )

                except Exception:
                    guard._recover(previous)
                    raise

                finally:
                    window._loading_project = old_loading

                # Repository returned successfully:
                # publish the closed workspace.
                self.workspace._session = None
                adapter.router._reference = None
                adapter.router._baseline = None
                adapter._publish_empty_baseline(empty_baseline)
                adapter.guard = None

                return result

        finally:
            adapter._busy = False

    def archive_project(self, token):
        """Archive a non-active project using its observed token."""

        self._require_idle()
        self._require_token(token)

        session = self.workspace.session

        if (
            session is not None
            and UUID(session.reference.project_id)
            == token.project_id
        ):
            raise RepositoryValidationError(
                "Use archive_active for the active project."
            )

        self.adapter._busy = True

        try:
            return self.repository.archive_project(token)
        finally:
            self.adapter._busy = False

    def restore_project(self, token):
        """Restore an archived project without activating it."""

        self._require_idle()
        self._require_token(token)

        self.adapter._busy = True

        try:
            return self.repository.restore_project(token)
        finally:
            self.adapter._busy = False
