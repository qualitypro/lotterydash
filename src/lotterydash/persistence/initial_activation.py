"""Initial desktop activation with raw-state recovery."""

from copy import deepcopy

from PySide6.QtCore import QSignalBlocker

from .desktop_router import DesktopDocumentRouter
from .editor_activation import EditorRecoveryError
from .mainwindow_bridge import MainWindowWorkspaceBridge
from .raw_activation_guard import RawActivationGuard
from .raw_editor_state import (
    capture_raw_editor,
    restore_raw_editor,
    suspend_editor_notifications,
)
from .repository_errors import RepositoryValidationError
from .workspace_models import freeze_document
from .workspace_service import WorkspaceService


class DesktopActivationAdapter:
    """Own initial activation and subsequent guarded transitions."""

    def __init__(self, workspace, window, *, bridge=None):
        if workspace.session is not None:
            raise RepositoryValidationError(
                "Initial activation requires an empty workspace."
            )

        self.workspace = workspace
        self.window = window
        self.editor = window.panel_editor
        self.bridge = (
            bridge if bridge is not None
            else MainWindowWorkspaceBridge(window)
        )
        self.router = DesktopDocumentRouter(
            workspace, self.bridge
        )
        self.guard = None
        self._busy = False
        self._recovery = None
        self._publish_empty_baseline(
            self._capture_empty_baseline()
        )

    def _capture_empty_baseline(self):
        """Capture a candidate clean editor baseline."""
        return (
            capture_raw_editor(self.editor),
            deepcopy(self.window.project),
            self.window.game_selector.currentIndex(),
        )

    def _publish_empty_baseline(self, baseline):
        """Publish an already captured baseline without editor I/O."""
        (
            self._initial_raw,
            self._initial_project,
            self._initial_game,
        ) = baseline

    @property
    def session(self):
        return self.workspace.session

    @property
    def recovery_required(self):
        return (
            self._recovery is not None
            or (
                self.guard is not None
                and self.guard.recovery_required
            )
        )

    @property
    def is_dirty(self):
        if self.guard is not None:
            return self.guard.is_dirty

        return (
            capture_raw_editor(self.editor) != self._initial_raw
            or self.window.project != self._initial_project
            or self.window.game_selector.currentIndex()
            != self._initial_game
        )

    def _snapshot(self):
        window = self.window

        return {
            "raw": capture_raw_editor(self.editor),
            "project": deepcopy(window.project),
            "path": window.project_path,
            "plays": list(window.plays),
            "game_index": window.game_selector.currentIndex(),
            "loading": getattr(window, "_loading_project", False),
            "session": self.workspace.session,
            "router_reference": self.router._reference,
            "router_baseline": deepcopy(self.router._baseline),
        }

    def _restore(self, snapshot):
        window = self.window
        window._loading_project = True

        try:
            with suspend_editor_notifications(self.editor):
                with QSignalBlocker(window.game_selector):
                    window.project = deepcopy(snapshot["project"])
                    window.project_path = snapshot["path"]
                    window.game_selector.setCurrentIndex(
                        snapshot["game_index"]
                    )

                restore_raw_editor(
                    self.editor, snapshot["raw"]
                )

                window.plays = list(snapshot["plays"])
                window._game_changed()
                window._refresh_project_status()

                if (
                    capture_raw_editor(self.editor)
                    != snapshot["raw"]
                ):
                    raise EditorRecoveryError(
                        "Initial raw-state recovery mismatch."
                    )

        except Exception as exc:
            self._recovery = snapshot
            raise EditorRecoveryError(
                "Initial editor recovery failed. "
                "Further activation is blocked."
            ) from exc

        finally:
            window._loading_project = snapshot["loading"]

        self.workspace._session = snapshot["session"]
        self.router._reference = snapshot["router_reference"]
        self.router._baseline = snapshot["router_baseline"]
        self.guard = None

    def activate(self, reference, *, decide=None):
        if self._busy:
            raise RepositoryValidationError(
                "Activation already running."
            )

        if self.recovery_required:
            raise EditorRecoveryError(
                "Editor recovery is required."
            )

        self._busy = True

        try:
            if self.guard is not None:
                return self.guard.activate(
                    reference, decide=decide
                )

            return self._activate_initial(reference)

        finally:
            self._busy = False

    def _activate_initial(self, reference):
        # Do not silently discard input entered before opening
        # the first persisted project.
        if self.is_dirty:
            raise RepositoryValidationError(
                "Clear unsaved initial editor input "
                "before opening a project."
            )

        previous = self._snapshot()

        candidate = WorkspaceService(self.workspace._store)
        candidate.open_project(reference)
        destination = candidate.session

        self.bridge.validate_document(destination.document)

        try:
            with suspend_editor_notifications(self.editor):
                self.bridge.restore_session(destination)

                normalized = deepcopy(
                    self.bridge.capture_document()
                )
                freeze_document(normalized)

                document = destination.document

                if (
                    normalized.get("name") != document["name"]
                    or normalized.get("game") != document["game"]
                ):
                    raise RepositoryValidationError(
                        "Initial destination identity mismatch."
                    )

                capture_raw_editor(
                    self.editor
                ).require_complete()

                self.workspace._session = destination
                self.router._reference = destination.reference
                self.router._baseline = normalized

                self.guard = RawActivationGuard(self.router)

        except Exception:
            self._restore(previous)
            raise

        return destination

    def save(self):
        if self._busy or self.recovery_required:
            raise RepositoryValidationError(
                "Editor operation unavailable."
            )

        if self.guard is None:
            raise RepositoryValidationError(
                "Open a project before saving."
            )

        self._busy = True
        try:
            return self.guard.save()
        finally:
            self._busy = False

    def discard(self):
        if self._busy or self.recovery_required:
            raise RepositoryValidationError(
                "Editor operation unavailable."
            )

        if self.guard is None:
            raise RepositoryValidationError(
                "No active project."
            )

        self._busy = True
        try:
            return self.guard.discard()
        finally:
            self._busy = False
