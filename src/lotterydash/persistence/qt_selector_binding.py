"""Qt binding for the backend-neutral project selector.

The binding owns combo-box synchronization and remembered
identities. It does not mutate MainWindow, editor widgets,
legacy project paths, or printer state.
"""

import json

from PySide6.QtCore import QObject, QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QMessageBox

from .selector_controller import (
    ProjectSelectorController,
    SelectionDecision,
    SelectionOutcome,
)

from .repository_errors import RepositoryValidationError


class QtProjectSelectorBinding(QObject):

    projectActivated = Signal(object)
    projectClosed = Signal()
    selectionCancelled = Signal()
    operationFailed = Signal(str)
    inventoryChanged = Signal(object)

    def __init__(
        self,
        combo,
        controller,
        *,
        settings=None,
        capture_document=None,
        decide=None,
        report_error=None,
    ):
        if not isinstance(combo, QComboBox):
            raise RepositoryValidationError(
                "Selector requires a QComboBox."
            )

        if not isinstance(
            controller, ProjectSelectorController
        ):
            raise RepositoryValidationError(
                "Invalid selector controller."
            )

        super().__init__(combo)

        self.combo = combo
        self.controller = controller
        self.settings = settings
        self.capture_document = capture_document
        self.decide = decide or self._prompt
        self.report_error = report_error or self._show_error

        self._busy = False
        self._connected = True

        self.combo.setAccessibleName("Active project")
        self.combo.currentIndexChanged.connect(
            self._selection_changed
        )

        self._render()

    @property
    def settings_key(self):
        return (
            "workspace/active_project/"
            + self.controller.backend.value
        )

    @property
    def busy(self):
        return self._busy

    def _prompt(self, session):
        answer = QMessageBox.question(
            self.combo.window(),
            "Unsaved project changes",
            "Save changes before switching projects?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )

        return {
            QMessageBox.StandardButton.Save:
                SelectionDecision.SAVE,
            QMessageBox.StandardButton.Discard:
                SelectionDecision.DISCARD,
        }.get(answer, SelectionDecision.CANCEL)

    def _show_error(self, message):
        QMessageBox.warning(
            self.combo.window(),
            "Project operation failed",
            message,
        )

    def _render(self):
        state = self.controller.state

        blocker = QSignalBlocker(self.combo)

        try:
            self.combo.clear()
            self.combo.addItem("Select a project…", None)

            for entry in state.entries:
                self.combo.addItem(
                    entry.label,
                    entry.reference,
                )

                self.combo.setItemData(
                    self.combo.count() - 1,
                    entry.tooltip,
                    3,
                )

            self.combo.setCurrentIndex(
                state.selected_index
            )

            tooltip = (
                f"Storage: {state.backend.value}"
            )

            if state.active_missing_from_inventory:
                tooltip += "\nActive project is unavailable."

            elif state.selected_index:
                tooltip = state.entries[
                    state.selected_index - 1
                ].tooltip

            if state.is_dirty:
                tooltip += "\nUnsaved changes"

            self.combo.setToolTip(tooltip)

        finally:
            del blocker

    def _capture(self):
        if (
            self.capture_document is not None
            and self.controller.session is not None
        ):
            document = self.capture_document()

            if document is not None:
                self.controller.replace_document(
                    document
                )

    def _remember(self):
        if self.settings is None:
            return

        identity = self.controller.remembered_identity()

        if identity is None:
            self.settings.remove(self.settings_key)

        else:
            self.settings.setValue(
                self.settings_key,
                json.dumps(identity),
            )

        self.settings.sync()

    def _failure(self, exc):
        message = str(exc) or type(exc).__name__

        self.operationFailed.emit(message)
        self.report_error(message)

    def _publish(self, result):
        if result.outcome == SelectionOutcome.ACTIVATED:
            self.projectActivated.emit(result.session)
            self._remember()

        elif result.outcome == SelectionOutcome.CLOSED:
            self.projectClosed.emit()
            self._remember()

        elif result.outcome == SelectionOutcome.CANCELLED:
            self.selectionCancelled.emit()

    def refresh(self):
        if self._busy or not self._connected:
            return False

        self._busy = True

        try:
            state = self.controller.refresh()
            self._render()
            self.inventoryChanged.emit(state)
            return True

        except Exception as exc:
            self._render()
            self._failure(exc)
            return False

        finally:
            self._busy = False

    def _selection_changed(self, index):
        if self._busy or not self._connected:
            return

        self._busy = True

        try:
            reference = self.controller.state.reference_at(
                index
            )

            current = self.controller.session

            if (
                reference is None
                or (
                    current is not None
                    and reference == current.reference
                )
            ):
                self._render()
                return

            self._capture()

            result = self.controller.select(
                reference,
                decide=self.decide,
            )

            self._render()
            self._publish(result)

        except Exception as exc:
            self._render()
            self._failure(exc)

        finally:
            self._busy = False

    def restore_remembered(self):
        if (
            self.settings is None
            or self._busy
            or not self._connected
        ):
            return False

        raw = self.settings.value(
            self.settings_key,
            "",
            type=str,
        )

        if not raw:
            return False

        self._busy = True

        try:
            identity = json.loads(raw)

            self._capture()

            result = self.controller.restore_remembered(
                identity,
                decide=self.decide,
            )

            self._render()
            self._publish(result)

            return result.outcome in (
                SelectionOutcome.ACTIVATED,
                SelectionOutcome.UNCHANGED,
            )

        except Exception as exc:
            self._render()
            self._failure(exc)
            return False

        finally:
            self._busy = False

    def close_project(self):
        if self._busy or not self._connected:
            return False

        self._busy = True

        try:
            self._capture()

            result = self.controller.close(
                decide=self.decide
            )

            self._render()
            self._publish(result)

            return result.outcome in (
                SelectionOutcome.CLOSED,
                SelectionOutcome.UNCHANGED,
            )

        except Exception as exc:
            self._render()
            self._failure(exc)
            return False

        finally:
            self._busy = False

    def detach(self):
        if self._busy:
            raise RepositoryValidationError(
                "Cannot detach during a selector operation."
            )

        if self._connected:
            self.combo.currentIndexChanged.disconnect(
                self._selection_changed
            )

            self._connected = False
