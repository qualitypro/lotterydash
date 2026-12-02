"""Desktop workspace operations without legacy JSON save handlers.

The router separates editor normalization from intentional edits.
It does not install MainWindow hooks or submit physical print jobs.
"""

from copy import deepcopy

from .repository_errors import RepositoryValidationError
from .workspace_models import freeze_document
from .selector_controller import SelectionDecision


class DesktopDocumentRouter:

    def __init__(self, workspace, bridge):
        self.workspace = workspace
        self.bridge = bridge
        self._baseline = None
        self._reference = None

    @property
    def session(self):
        return self.workspace.session

    def bind_session(self):
        """Restore the current session and establish an editor baseline."""
        session = self.session

        if session is None:
            raise RepositoryValidationError("No active project.")

        self.bridge.restore_session(session)

        baseline = self.bridge.capture_document()

        self._baseline = deepcopy(baseline)
        self._reference = session.reference

        return session

    def capture_document(self):
        """Preserve original values when the editor has not changed."""
        session = self.session

        if session is None:
            raise RepositoryValidationError("No active project.")

        if self._reference != session.reference or self._baseline is None:
            raise RepositoryValidationError(
                "Editor is not bound to the active workspace identity."
            )

        current = self.bridge.capture_document()

        original = session.saved.document
        result = deepcopy(original)

        # Apply only fields changed relative to the actual restored UI.
        # This prevents default values and empty-panel normalization
        # from creating revisions merely because a project was opened.
        for key in set(self._baseline) | set(current):
            if key not in current:
                result.pop(key, None)
            elif (
                key not in self._baseline
                or current[key] != self._baseline[key]
            ):
                result[key] = deepcopy(current[key])

        freeze_document(result)

        return result

    def capture(self):
        document = self.capture_document()
        return self.workspace.replace_document(document)

    def save(self):
        self.capture()

        session = self.workspace.save_project()

        self._baseline = deepcopy(
            self.bridge.capture_document()
        )

        self._reference = session.reference

        return session

    def discard(self):
        self.workspace.discard_changes()
        return self.bind_session()

    def prepare_transition(self, decide=None):
        if self.session is None:
            return True

        self.capture()

        if not self.workspace.is_dirty:
            return True

        decision = (
            decide(self.session)
            if decide is not None
            else SelectionDecision.CANCEL
        )

        if not isinstance(decision, SelectionDecision):
            raise RepositoryValidationError(
                "Invalid transition decision."
            )

        if decision == SelectionDecision.CANCEL:
            return False

        if decision == SelectionDecision.SAVE:
            self.save()

        # DISCARD is deferred until the destination operation succeeds.
        return True

    def create(self, document, *, decide=None):
        payload = deepcopy(document)

        self.bridge.validate_document(payload)

        if not self.prepare_transition(decide):
            return None

        self.workspace.create_project(
            payload,
            discard_changes=True,
        )

        return self.bind_session()

    def save_as(self, name):
        if not isinstance(name, str) or not name.strip():
            raise RepositoryValidationError(
                "A new project name is required."
            )

        payload = self.capture_document()

        if name.strip() == payload["name"]:
            raise RepositoryValidationError(
                "Choose a different project name."
            )

        payload["name"] = name.strip()

        # A copy must not inherit a published production identity.
        payload.pop("project_id", None)
        payload.pop("production_version", None)
        payload["mapping_approved"] = False

        self.bridge.validate_document(payload)

        self.workspace.create_project(
            payload,
            discard_changes=True,
        )

        return self.bind_session()

    def close(self, *, decide=None):
        if not self.prepare_transition(decide):
            return False

        self.workspace.close_project(discard_changes=True)

        self._reference = None
        self._baseline = None

        return True
