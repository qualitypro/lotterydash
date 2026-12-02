"""Transactional Save As for desktop workspaces.

The original project is never saved or overwritten.
The destination receives an independent storage identity.
"""

from copy import deepcopy

from .project_creation import TransactionalProjectCreation
from .raw_editor_state import (
    capture_raw_editor,
    suspend_editor_notifications,
)
from .repository_errors import RepositoryValidationError
from .selector_controller import SelectionDecision
from .workspace_models import freeze_document


class TransactionalProjectDuplication:
    def __init__(self, adapter):
        self.adapter = adapter

    def save_as(self, name):
        adapter = self.adapter

        if adapter._busy or adapter.recovery_required:
            raise RepositoryValidationError(
                "Project duplication is currently unavailable."
            )

        if adapter.session is None or adapter.guard is None:
            raise RepositoryValidationError(
                "Open a project before using Save As."
            )

        if not isinstance(name, str) or not name.strip():
            raise RepositoryValidationError(
                "A new project name is required."
            )

        name = name.strip()

        if len(name) > 120:
            raise RepositoryValidationError(
                "Project name exceeds 120 characters."
            )

        if name == adapter.session.document["name"]:
            raise RepositoryValidationError(
                "Choose a different project name."
            )

        guard = adapter.guard

        adapter._busy = True

        try:
            raw = capture_raw_editor(adapter.editor)
            raw.require_complete()

            # Reuse the accepted lossless-save validation.
            guard._require_lossless_save()

            payload = deepcopy(
                adapter.router.capture_document()
            )

            payload["name"] = name
            payload.pop("project_id", None)
            payload.pop("production_version", None)
            payload["mapping_approved"] = False

            freeze_document(payload)
            adapter.bridge.validate_document(payload)

            # Verify that restoring the proposed duplicate does
            # not silently discard hidden or inactive controls.
            previous = guard._snapshot()

            try:
                with suspend_editor_notifications(adapter.editor):
                    adapter.bridge.restore_document(payload)

                    restored = capture_raw_editor(adapter.editor)

                    if restored != raw:
                        raise RepositoryValidationError(
                            "Save As would lose editor state."
                        )

            finally:
                guard._recover(previous)

        finally:
            adapter._busy = False

        # All source edits are already represented in payload.
        # DISCARD here means do not commit them to the source.
        # The creation service retains the original editor if
        # destination creation fails.
        return TransactionalProjectCreation(adapter).create(
            payload,
            decide=lambda _: SelectionDecision.DISCARD,
        )
