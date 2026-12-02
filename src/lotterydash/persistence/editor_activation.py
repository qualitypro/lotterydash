"""Synchronous project activation with editor recovery.

This adapter is intentionally isolated from the production
launcher and existing Qt selector binding.

No destination session becomes active until its editor
document has been restored and captured successfully.
"""

from copy import deepcopy

from .repository_errors import RepositoryValidationError
from .selector_controller import SelectionDecision
from .workspace_service import WorkspaceService
from .workspace_models import freeze_document


class EditorRecoveryError(RuntimeError):
    """Editor recovery failed; further activation is blocked."""


class TransactionalEditorActivation:

    def __init__(self, router):
        self.router = router
        self.workspace = router.workspace
        self.bridge = router.bridge

        self._busy = False
        self._recovery_required = False
        self._recovery_document = None

    @property
    def busy(self):
        return self._busy

    @property
    def recovery_required(self):
        return self._recovery_required

    @property
    def recovery_document(self):
        return deepcopy(self._recovery_document)

    def activate(self, reference, *, decide=None):
        if self._busy:
            raise RepositoryValidationError(
                "Project activation already in progress."
            )

        if self._recovery_required:
            raise EditorRecoveryError(
                "Editor recovery is required before switching."
            )

        current = self.workspace.session

        if current is not None and reference == current.reference:
            return current

        self._busy = True

        try:
            return self._activate(reference, decide)

        finally:
            self._busy = False

    def _activate(self, reference, decide):
        previous = self.workspace.session

        # Initial activation needs a separate empty-editor
        # recovery strategy in the production window.
        if previous is None:
            raise RepositoryValidationError(
                "Initial activation requires an initialized editor."
            )

        # Capture edits before evaluating the transition.
        self.router.capture()

        if self.workspace.is_dirty:
            decision = (
                decide(self.workspace.session)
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
                self.router.save()

        # Save may have advanced the previous committed version.
        # Never roll back a successfully committed save.
        previous = self.workspace.session
        previous_document = deepcopy(
            self.bridge.capture_document()
        )

        previous_baseline = deepcopy(
            self.router._baseline
        )

        previous_reference = self.router._reference

        # Stage the destination in an independent service.
        # This uses the accepted internal store interface.
        candidate = WorkspaceService(
            self.workspace._store
        )

        candidate.open_project(reference)

        destination = candidate.session

        self.bridge.validate_document(
            destination.document
        )

        try:
            self.bridge.restore_session(destination)

            destination_baseline = deepcopy(
                self.bridge.capture_document()
            )

            freeze_document(destination_baseline)

            if (
                destination_baseline.get("name")
                != destination.document["name"]
                or destination_baseline.get("game")
                != destination.document["game"]
            ):
                raise RepositoryValidationError(
                    "Destination editor identity mismatch."
                )

        except Exception as activation_error:
            # Workspace still points to the previous session.
            # Recover the exact captured editor document.
            try:
                self.bridge.restore_document(
                    previous_document
                )

                recovered = self.bridge.capture_document()

                if recovered != previous_document:
                    raise EditorRecoveryError(
                        "Recovered editor document differs."
                    )

            except Exception as recovery_error:
                self._recovery_required = True
                self._recovery_document = deepcopy(
                    previous_document
                )

                raise EditorRecoveryError(
                    "Activation failed and editor recovery failed. "
                    "The previous workspace session is preserved."
                ) from recovery_error

            self.router._baseline = previous_baseline
            self.router._reference = previous_reference

            raise activation_error

        # Synchronous publication: no Qt signal is emitted here.
        # The caller may notify the UI after this method returns.
        self.workspace._session = destination
        self.router._baseline = destination_baseline
        self.router._reference = destination.reference

        return destination
