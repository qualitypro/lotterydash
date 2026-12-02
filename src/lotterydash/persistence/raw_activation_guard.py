"""Lossless project transitions for the five-panel desktop editor."""

from contextlib import contextmanager
from copy import deepcopy

from PySide6.QtCore import QSignalBlocker

from .editor_activation import EditorRecoveryError
from .raw_editor_state import (
    RawEditorTracker,
    IncompleteEditorError,
    capture_raw_editor,
    restore_raw_editor,
    suspend_editor_notifications,
)
from .repository_errors import RepositoryValidationError
from .selector_controller import SelectionDecision
from .workspace_models import freeze_document
from .workspace_service import WorkspaceService


class RawActivationGuard:
    """Coordinates raw editor state and persisted workspace documents.

    Existing router, bridge and workspace implementations remain
    unchanged. This adapter must own project transitions exclusively.
    """

    def __init__(self, router):
        self.router = router
        self.workspace = router.workspace
        self.bridge = router.bridge
        self.window = self.bridge.window
        self.editor = self.window.panel_editor

        if self.workspace.session is None:
            raise RepositoryValidationError(
                "An initialized workspace is required."
            )

        if router._reference != self.workspace.session.reference:
            raise RepositoryValidationError(
                "Bind the router before creating the guard."
            )

        self.tracker = RawEditorTracker(self.editor)
        self._busy = False
        self._recovery = None

    @property
    def busy(self):
        return self._busy

    @property
    def recovery_required(self):
        return self._recovery is not None

    @property
    def recovery_state(self):
        if self._recovery is None:
            return None
        return self._recovery["raw"]

    @contextmanager
    def _operation(self):
        if self._busy:
            raise RepositoryValidationError(
                "A guarded editor operation is already running."
            )

        if self.recovery_required:
            raise EditorRecoveryError(
                "Recover the editor before continuing."
            )

        self._busy = True
        try:
            yield
        finally:
            self._busy = False

    @property
    def is_dirty(self):
        if self.tracker.is_dirty:
            return True

        if self.workspace.is_dirty:
            return True

        return (
            freeze_document(self.router.capture_document())
            != self.workspace.session.saved.document_bytes
        )

    def _require_lossless_save(self):
        current = self.tracker.current
        baseline = self.tracker.baseline

        current.require_complete()

        for raw, old in zip(current.panels, baseline.panels):

            # Conservative policy: reject changed controls omitted
            # by the current project document format.
            if not raw.active:
                if (
                    raw.digits != old.digits
                    or raw.mode != old.mode
                    or raw.play_type_index != old.play_type_index
                    or raw.amount_index != old.amount_index
                    or raw.draw_index != old.draw_index
                    or raw.fireball != old.fireball
                    or (
                        old.active
                        and any(raw.digits)
                    )
                ):
                    raise IncompleteEditorError(
                        f"Panel {raw.letter}: inactive input "
                        "cannot be saved losslessly."
                    )

            elif raw.mode != "manual":
                # Empty digits are representable in QP and VOID.
                # Previously saved manual digits may be explicitly
                # cleared without losing any current editor input.
                # Nonempty hidden digits remain unrepresentable.
                if any(raw.digits):
                    raise IncompleteEditorError(
                        f"Panel {raw.letter}: latent manual digits "
                        "cannot be saved losslessly."
                    )

        return current

    def _save(self):
        raw = self._require_lossless_save()

        # Check representability using the actual Qt restoration
        # path before allowing a storage commit.
        previous = self._snapshot()
        document = self.router.capture_document()

        try:
            with suspend_editor_notifications(self.editor):
                self.bridge.restore_document(document)
                normalized = capture_raw_editor(self.editor)

        except Exception:
            self._recover(previous)
            raise

        self._recover(previous)

        if normalized != raw:
            raise IncompleteEditorError(
                "Saving would omit editor controls. "
                "Complete or clear the affected input first."
            )

        session = self.router.save()
        self.tracker.mark_clean()
        return session

    def save(self):
        with self._operation():
            return self._save()

    def _snapshot(self):
        return {
            "session": self.workspace.session,
            "raw": self.tracker.current,
            "raw_baseline": self.tracker.baseline,
            "router_baseline": deepcopy(self.router._baseline),
            "router_reference": self.router._reference,
            "project": deepcopy(self.window.project),
            "path": self.window.project_path,
            "plays": list(self.window.plays),
            "game_index": self.window.game_selector.currentIndex(),
        }

    def _recover(self, previous):
        # Do not serialize incomplete input during recovery.
        # Restore metadata and raw controls independently.
        window = self.window
        old_loading = getattr(window, "_loading_project", False)

        window._loading_project = True

        try:
            with suspend_editor_notifications(self.editor):
                with QSignalBlocker(window.game_selector):
                    window.project = deepcopy(previous["project"])
                    window.project_path = previous["path"]
                    window.game_selector.setCurrentIndex(
                        previous["game_index"]
                    )

                restore_raw_editor(
                    self.editor,
                    previous["raw"],
                )

                window.plays = list(previous["plays"])
                window._game_changed()
                window._refresh_project_status()

                if capture_raw_editor(self.editor) != previous["raw"]:
                    raise EditorRecoveryError(
                        "Recovered raw controls differ."
                    )

        except Exception as exc:
            self._recovery = previous
            raise EditorRecoveryError(
                "Raw editor recovery failed. "
                "Further transitions are blocked."
            ) from exc

        finally:
            window._loading_project = old_loading

        self.workspace._session = previous["session"]
        self.router._baseline = previous["router_baseline"]
        self.router._reference = previous["router_reference"]
        self.tracker._baseline = previous["raw_baseline"]

    def activate(self, reference, *, decide=None):
        with self._operation():
            current = self.workspace.session

            if reference == current.reference:
                return current

            if self.is_dirty:
                decision = (
                    decide(current)
                    if decide is not None
                    else SelectionDecision.CANCEL
                )

                if not isinstance(decision, SelectionDecision):
                    raise RepositoryValidationError(
                        "Invalid activation decision."
                    )

                if decision == SelectionDecision.CANCEL:
                    return None

                if decision == SelectionDecision.SAVE:
                    self._save()

            # A successful source commit must survive any later
            # destination restoration failure.
            previous = self._snapshot()

            candidate = WorkspaceService(self.workspace._store)
            candidate.open_project(reference)
            destination = candidate.session

            self.bridge.validate_document(destination.document)

            try:
                with suspend_editor_notifications(self.editor):
                    # The accepted bridge requires a serializable
                    # source editor for its internal rollback.
                    # Preserve incomplete input in the outer snapshot
                    # and temporarily stage the complete baseline.
                    if not previous["raw"].is_complete:
                        previous["raw_baseline"].require_complete()

                        restore_raw_editor(
                            self.editor,
                            previous["raw_baseline"],
                        )

                    self.bridge.restore_session(destination)

                    normalized = deepcopy(
                        self.bridge.capture_document()
                    )

                    freeze_document(normalized)

                    if (
                        normalized.get("name")
                        != destination.document["name"]
                        or normalized.get("game")
                        != destination.document["game"]
                    ):
                        raise RepositoryValidationError(
                            "Destination editor identity mismatch."
                        )

                    raw = capture_raw_editor(self.editor)
                    raw.require_complete()

            except Exception:
                self._recover(previous)
                raise

            # Publish only after synchronous restoration succeeds.
            self.workspace._session = destination
            self.router._reference = destination.reference
            self.router._baseline = normalized
            self.tracker._baseline = raw

            return destination

    def discard(self):
        with self._operation():
            previous = self._snapshot()

            try:
                with suspend_editor_notifications(self.editor):
                    # Explicit discard must also work when the
                    # current panel input cannot be serialized.
                    if not previous["raw"].is_complete:
                        previous["raw_baseline"].require_complete()

                        restore_raw_editor(
                            self.editor,
                            previous["raw_baseline"],
                        )

                    self.router.discard()
                    self.tracker.mark_clean()
            except Exception:
                self._recover(previous)
                raise

            return self.workspace.session
