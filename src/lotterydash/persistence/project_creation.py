"""Transactional desktop project creation.

Editor restoration is staged before storage creation.
The active workspace changes only after storage succeeds.
"""

from copy import deepcopy

from ..projects import validate_project
from .editor_activation import EditorRecoveryError
from .raw_activation_guard import RawActivationGuard
from .raw_editor_state import (
    capture_raw_editor,
    restore_raw_editor,
    suspend_editor_notifications,
)
from .repository_errors import RepositoryValidationError
from .selector_controller import SelectionDecision
from .workspace_models import freeze_document
from .workspace_service import WorkspaceService


class TransactionalProjectCreation:
    def __init__(self, adapter):
        self.adapter = adapter

    def create(self, document, *, decide=None):
        adapter = self.adapter

        if adapter._busy or adapter.recovery_required:
            raise RepositoryValidationError(
                "Project creation is currently unavailable."
            )

        adapter._busy = True

        try:
            return self._create(document, decide=decide)
        finally:
            adapter._busy = False

    def _create(self, document, *, decide):
        adapter = self.adapter
        workspace = adapter.workspace
        bridge = adapter.bridge
        editor = adapter.editor

        payload = deepcopy(document)

        validate_project(payload)
        freeze_document(payload)
        bridge.validate_document(payload)

        if len(payload["name"].strip()) > 120:
            raise RepositoryValidationError(
                "Project name exceeds 120 characters."
            )

        if payload.get("mapping_approved"):
            raise RepositoryValidationError(
                "A new project cannot inherit mapping approval."
            )

        if any(
            key in payload
            for key in ("project_id", "production_version")
        ):
            raise RepositoryValidationError(
                "A new project cannot inherit production identity."
            )

        if adapter.is_dirty:
            decision = (
                decide(adapter.session)
                if decide is not None
                else SelectionDecision.CANCEL
            )

            if not isinstance(decision, SelectionDecision):
                raise RepositoryValidationError(
                    "Invalid project creation decision."
                )

            if decision == SelectionDecision.CANCEL:
                return None

            if decision == SelectionDecision.SAVE:
                if adapter.guard is None:
                    raise RepositoryValidationError(
                        "Initial input has no saved project."
                    )

                adapter.guard.save()

        guard = adapter.guard

        previous = (
            guard._snapshot()
            if guard is not None
            else adapter._snapshot()
        )

        def recover():
            if guard is not None:
                guard._recover(previous)
            else:
                adapter._restore(previous)

        # Stage the destination before writing to storage.
        try:
            with suspend_editor_notifications(editor):
                if not previous["raw"].is_complete:
                    baseline = (
                        guard.tracker.baseline
                        if guard is not None
                        else adapter._initial_raw
                    )

                    baseline.require_complete()
                    restore_raw_editor(editor, baseline)

                bridge.restore_document(payload)

                normalized = deepcopy(
                    bridge.capture_document()
                )

                freeze_document(normalized)

                if (
                    normalized["name"] != payload["name"]
                    or normalized["game"] != payload["game"]
                ):
                    raise RepositoryValidationError(
                        "New project editor identity mismatch."
                    )

                raw = capture_raw_editor(editor)
                raw.require_complete()

        except Exception:
            recover()
            raise

        # Commit using an independent workspace session.
        candidate = WorkspaceService(workspace._store)

        try:
            destination = candidate.create_project(payload)
        except Exception:
            recover()
            raise

        # The destination is now persisted. Publish its identity
        # without performing a second editor restoration.
        workspace._session = destination
        adapter.router._reference = destination.reference
        adapter.router._baseline = normalized

        try:
            if guard is None:
                adapter.guard = RawActivationGuard(
                    adapter.router
                )
            else:
                guard.tracker._baseline = raw

        except Exception as exc:
            # Never pretend that the committed project was rolled
            # back. Retain its identity and block further operations.
            adapter._recovery = previous

            raise EditorRecoveryError(
                "Project committed successfully: "
                + destination.reference.project_id
                + ". Editor initialization requires recovery."
            ) from exc

        return destination
