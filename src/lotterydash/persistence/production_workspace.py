"""Explicit PostgreSQL integration for the desktop MainWindow."""

import os

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QComboBox,
    QLayout,
    QMessageBox,
)

from .initial_activation import DesktopActivationAdapter
from .desktop_lifecycle import TransactionalProjectLifecycle
from .selector_controller import SelectionDecision
from .workspace_factory import create_workspace


def selected_backend():
    value = os.environ.get(
        "LOTTERYDASH_STORAGE_BACKEND", "json"
    ).strip().lower()

    if value not in {"json", "postgresql"}:
        raise ValueError(
            "Unsupported LotteryDash storage backend: " + value
        )

    return value


class ProductionWorkspace:
    def __init__(self, window):
        self.window = window
        self.workspace = create_workspace("postgresql")
        self.adapter = DesktopActivationAdapter(
            self.workspace, window
        )
        self._busy = False
        self.lifecycle = TransactionalProjectLifecycle(self.adapter)

        combo = QComboBox(window)
        combo.setObjectName("activeProjectSelector")
        combo.setMinimumWidth(170)
        combo.setMaximumWidth(275)
        combo.setAccessibleName("Active project")
        combo.setToolTip("Choose a PostgreSQL project")

        self.combo = combo
        window.active_project_combo = combo

        title = window.project_title

        layout = next(
            (
                candidate
                for candidate in window.findChildren(QLayout)
                if candidate.indexOf(title) >= 0
            ),
            None,
        )

        if layout is None:
            raise RuntimeError(
                "Cannot locate active project header layout."
            )

        layout.insertWidget(
            layout.indexOf(title) + 1, combo
        )

        self.refresh()
        combo.currentIndexChanged.connect(
            self.selection_changed
        )

        # Prevent changing the persisted project's game directly.
        window.game_selector.setEnabled(False)
        self.install_lifecycle_menus()

        window.statusBar().showMessage(
            "PostgreSQL workspace ready"
        )

    def refresh(self):
        projects = self.workspace.list_projects()
        self.projects = projects

        session = self.adapter.session
        active = session.reference if session else None

        with QSignalBlocker(self.combo):
            self.combo.clear()
            self.combo.addItem("Select a project…", None)

            selected = 0

            for project in projects:
                label = (
                    project.name + " | " + project.game
                )

                self.combo.addItem(
                    label, project.reference
                )

                index = self.combo.count() - 1

                self.combo.setItemData(
                    index,
                    project.reference.project_id,
                    3,
                )

                if project.reference == active:
                    selected = index

            self.combo.setCurrentIndex(selected)

        # A successful authoritative refresh recovers a disabled selector.
        self.combo.setEnabled(True)

    def sync_selection(self):
        session = self.adapter.session
        reference = session.reference if session else None

        with QSignalBlocker(self.combo):
            selected = 0

            for index in range(1, self.combo.count()):
                if self.combo.itemData(index) == reference:
                    selected = index
                    break

            self.combo.setCurrentIndex(selected)

    def decide(self, *_):
        answer = QMessageBox.question(
            self.window,
            "Unsaved project changes",
            "Save your changes before continuing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )

        return {
            QMessageBox.StandardButton.Save:
                SelectionDecision.SAVE,
            QMessageBox.StandardButton.Discard:
                SelectionDecision.DISCARD,
        }.get(answer, SelectionDecision.CANCEL)

    def selection_changed(self, index):
        if self._busy:
            return

        reference = self.combo.itemData(index)

        if reference is None:
            self.sync_selection()
            return

        self.activate(reference)

    def activate(self, reference, *, decide=None):
        if self._busy:
            return None

        self._busy = True

        try:
            result = self.adapter.activate(
                reference,
                decide=decide or self.decide,
            )

            if result is not None:
                self.window.tabs.setCurrentIndex(
                    0 if result.document["game"] == "pick3"
                    else 1
                )

                self.window.statusBar().showMessage(
                    "PostgreSQL project: "
                    + result.document["name"]
                )

            return result

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Project activation failed",
                str(exc),
            )
            return None

        finally:
            self.sync_selection()
            self._busy = False

    def new_project(self):
        """Create a database project using the existing setup wizard."""
        from PySide6.QtWidgets import QDialog
        from ..game_setup_wizard import GameSetupWizard
        from ..projects import new_project
        from .project_creation import TransactionalProjectCreation

        if self._busy or self.adapter.recovery_required:
            return None

        self._busy = True

        try:
            wizard = GameSetupWizard(
                self.window,
                initial_game=self.window.game_selector.currentData(),
            )

            if wizard.exec() != QDialog.DialogCode.Accepted:
                return None

            details = wizard.project_details()

            document = new_project(
                details["name"], details["game"]
            )

            document["game_setup"] = details["game_setup"]
            document["notes"] = details["notes"]

            service = TransactionalProjectCreation(self.adapter)

            result = service.create(
                document,
                decide=self.decide,
            )

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Project creation failed",
                str(exc),
            )
            return None

        finally:
            self._busy = False

        if result is None:
            return None

        # Storage has committed. A later UI refresh failure must
        # not be reported as a failed database creation.
        self._busy = True

        try:
            self.refresh()

            self.window.tabs.setCurrentIndex(
                0 if result.document["game"] == "pick3" else 1
            )

            self.window.statusBar().showMessage(
                "PostgreSQL project created: "
                + result.document["name"]
            )

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Project created — refresh required",
                "The project was saved successfully.\\n"
                "Project ID: " + result.reference.project_id
                + "\\nSelector refresh failed: " + str(exc),
            )

        finally:
            self._busy = False

        return result

    def open_dialog(self):
        from PySide6.QtWidgets import QInputDialog

        try:
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(
                self.window, "Database unavailable", str(exc)
            )
            return

        labels = [
            f"{project.name} | {project.game} | "
            f"{project.reference.project_id}"
            for project in self.projects
        ]

        if not labels:
            QMessageBox.information(
                self.window, "Open project",
                "No database projects are available."
            )
            return

        choice, accepted = QInputDialog.getItem(
            self.window,
            "Open PostgreSQL project",
            "Saved projects",
            labels,
            0,
            False,
        )

        if accepted:
            self.activate(
                self.projects[labels.index(choice)].reference
            )

    def save(self):
        if self._busy:
            return None

        self._busy = True

        try:
            result = self.adapter.save()

            self.window.statusBar().showMessage(
                "PostgreSQL project saved"
            )

            return result

        except Exception as exc:
            QMessageBox.warning(
                self.window, "Save failed", str(exc)
            )
            return None

        finally:
            self.sync_selection()
            self._busy = False

    def save_as_project(self):
        """Create an independent project from the active editor."""
        from PySide6.QtWidgets import QInputDialog
        from .project_duplication import TransactionalProjectDuplication

        if self._busy or self.adapter.recovery_required:
            return None

        session = self.adapter.session

        if session is None:
            QMessageBox.information(
                self.window,
                "No project",
                "Open a project before using Save As.",
            )
            return None

        self._busy = True

        try:
            name, accepted = QInputDialog.getText(
                self.window,
                "Save Project As",
                "New project name:",
                text=session.document["name"] + " Copy",
            )

            if not accepted:
                return None

            result = TransactionalProjectDuplication(
                self.adapter
            ).save_as(name)

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Save As failed",
                str(exc),
            )
            return None

        finally:
            self._busy = False

        if result is None:
            return None

        self._busy = True

        try:
            self.refresh()

            self.window.tabs.setCurrentIndex(
                0 if result.document["game"] == "pick3" else 1
            )

            self.window.statusBar().showMessage(
                "PostgreSQL project created: "
                + result.document["name"]
            )

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Project saved; refresh required",
                "The project was committed successfully.\n"
                "Project ID: " + result.reference.project_id
                + "\nSelector refresh failed: " + str(exc),
            )

        finally:
            self._busy = False

        return result

    def edit_game_setup(self):
        """Edit project preferences through guarded persistence."""
        from copy import deepcopy
        from PySide6.QtWidgets import QDialog
        from ..game_setup_wizard import GameSetupWizard
        from .project_setup import TransactionalProjectSetup

        if self._busy or self.adapter.recovery_required:
            return None

        session = self.adapter.session

        if session is None:
            QMessageBox.information(
                self.window,
                "No project",
                "Create or open a project before editing its setup.",
            )
            return None

        self._busy = True

        try:
            wizard = GameSetupWizard(
                self.window,
                project=deepcopy(self.window.project),
            )

            if wizard.exec() != QDialog.DialogCode.Accepted:
                return None

            details = wizard.project_details()

            result = TransactionalProjectSetup(
                self.adapter
            ).update(details)

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Setup update failed",
                str(exc),
            )
            return None

        finally:
            self._busy = False

        if result is None:
            return None

        self._busy = True

        try:
            self.refresh()
            self.window._game_changed()
            self.window._refresh_project_status()

            message = (
                "Game setup unchanged."
                if result.version == session.version
                else "Game setup saved."
            )

            self.window.statusBar().showMessage(message)

        except Exception as exc:
            QMessageBox.warning(
                self.window,
                "Setup saved; refresh required",
                "The saved project remains available.\n"
                "Project ID: " + result.reference.project_id
                + "\nInterface refresh failed: " + str(exc),
            )

        finally:
            self._busy = False

        return result


    def install_lifecycle_menus(self):
        """Install lifecycle actions in PostgreSQL mode only."""
        from PySide6.QtGui import QAction

        file_menus = [
            action.menu()
            for action in self.window.workspace_menus.actions()
            if action.text().replace("&", "") == "File"
        ]

        if len(file_menus) != 1 or file_menus[0] is None:
            raise RuntimeError("Cannot locate workspace File menu.")

        header_menu = self.window.project_menu_button.menu()

        if header_menu is None:
            raise RuntimeError("Cannot locate header Project menu.")

        self.lifecycle_actions = []

        file_menu = file_menus[0]

        exit_actions = [
            action
            for action in file_menu.actions()
            if action.text().replace("&", "") == "Exit"
        ]

        if len(exit_actions) != 1:
            raise RuntimeError("Cannot locate File menu Exit action.")

        exit_action = exit_actions[0]

        for menu in (file_menu, header_menu):
            if menu is header_menu:
                menu.addSeparator()

            archive = QAction(
                "Archive Active Project…", menu
            )
            archive.setObjectName("archiveActiveProject")
            archive.setStatusTip(
                "Archive the active project without deleting history."
            )
            archive.triggered.connect(
                lambda checked=False: self.archive_active_project()
            )

            archived = QAction("Archived Projects…", menu)
            archived.setObjectName("archivedProjects")
            archived.setStatusTip(
                "Browse and restore archived projects."
            )
            archived.triggered.connect(
                lambda checked=False: self.archived_projects_dialog()
            )

            if menu is file_menu:
                menu.insertAction(exit_action, archive)
                menu.insertAction(exit_action, archived)
                menu.insertSeparator(exit_action)
            else:
                menu.addAction(archive)
                menu.addAction(archived)

            self.lifecycle_actions.append((archive, archived))
            menu.aboutToShow.connect(self.update_lifecycle_actions)

        self.update_lifecycle_actions()

    def update_lifecycle_actions(self):
        available = (
            not self._busy
            and not self.adapter._busy
            and not self.adapter.recovery_required
        )

        active = self.adapter.session is not None

        for archive, archived in self.lifecycle_actions:
            archive.setEnabled(available and active)
            archived.setEnabled(available)

    def _lifecycle_available(self):
        return (
            not self._busy
            and not self.adapter._busy
            and not self.adapter.recovery_required
        )

    def _archive_decision(self, session):
        answer = QMessageBox.question(
            self.window,
            "Unsaved project changes",
            "Save changes before archiving this project?\\n\\n"
            "Discard archives the last saved revision. "
            "Cancel leaves the editor unchanged.",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )

        return {
            QMessageBox.StandardButton.Save:
                SelectionDecision.SAVE,
            QMessageBox.StandardButton.Discard:
                SelectionDecision.DISCARD,
        }.get(answer, SelectionDecision.CANCEL)

    def _remove_archived_selector_entry(self, project_id):
        """Remove a committed archive from the local active inventory."""
        identity = str(project_id)

        self.projects = tuple(
            project
            for project in self.projects
            if str(project.reference.project_id) != identity
        )

        with QSignalBlocker(self.combo):
            for index in range(self.combo.count() - 1, 0, -1):
                reference = self.combo.itemData(index)

                if (
                    reference is not None
                    and str(reference.project_id) == identity
                ):
                    self.combo.removeItem(index)

        self.sync_selection()

    def _refresh_after_lifecycle(self, result, operation):
        """Do not report a committed transition as a failed write."""
        try:
            self.refresh()
            self.window.statusBar().showMessage(
                operation + ": " + result.name
            )
        except Exception as exc:
            fallback_error = None

            try:
                if result.status == "archived":
                    self._remove_archived_selector_entry(
                        result.token.project_id
                    )
                else:
                    self.sync_selection()
            except Exception as fallback_exc:
                fallback_error = str(fallback_exc)

                # Never leave an uncertain selector available.
                combo = getattr(self, "combo", None)

                if combo is not None:
                    combo.setEnabled(False)

            message = (
                "The database operation committed successfully.\\n"
                "Project ID: " + str(result.token.project_id)
                + "\\nSelector refresh failed: " + str(exc)
            )

            if fallback_error is not None:
                message += (
                    "\\nLocal selector recovery failed: "
                    + fallback_error
                )

            QMessageBox.warning(
                self.window,
                operation + " — refresh required",
                message,
            )

    def archive_active_project(self):
        """Confirm and archive through the accepted lifecycle service."""
        if not self._lifecycle_available():
            return None

        session = self.adapter.session

        if session is None:
            return None

        self._busy = True

        try:
            answer = QMessageBox.question(
                self.window,
                "Archive active project",
                "Archive this project?\\n\\n"
                + session.document["name"]
                + "\\n\\nThe project will be removed from the "
                "active selector. Saved history is preserved, "
                "and the project can be restored later.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )

            if answer != QMessageBox.StandardButton.Yes:
                return None

            try:
                result = self.lifecycle.archive_active(
                    decide=self._archive_decision
                )
            except Exception as exc:
                QMessageBox.warning(
                    self.window,
                    "Archive failed",
                    str(exc),
                )
                return None

            if result is None:
                return None

            self._refresh_after_lifecycle(
                result, "Project archived"
            )

            return result

        finally:
            self._busy = False
            self.update_lifecycle_actions()

    def archived_projects_dialog(self):
        """Browse and restore an observed archived project."""
        from PySide6.QtWidgets import QDialog
        from .archived_projects_dialog import ArchivedProjectsDialog

        if not self._lifecycle_available():
            return None

        self._busy = True

        try:
            dialog = ArchivedProjectsDialog(
                self.window,
                self.lifecycle.list_archived,
            )

            if dialog.exec() != QDialog.DialogCode.Accepted:
                return None

            selected = dialog.selected_project

            if selected is None:
                return None

            answer = QMessageBox.question(
                self.window,
                "Restore archived project",
                "Restore this project?\\n\\n"
                + selected.name
                + "\\n\\nSaved revisions will be preserved. "
                "The project will return to the active inventory "
                "without replacing the current editor session.",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )

            if answer != QMessageBox.StandardButton.Yes:
                return None

            try:
                result = self.lifecycle.restore_project(
                    selected.token
                )
            except Exception as exc:
                QMessageBox.warning(
                    self.window,
                    "Restore failed",
                    str(exc),
                )
                return None

            self._refresh_after_lifecycle(
                result, "Project restored"
            )

            return result

        finally:
            self._busy = False
            self.update_lifecycle_actions()

    def unavailable(self, feature):
        QMessageBox.information(
            self.window,
            feature,
            feature + " is not yet enabled for "
            "the PostgreSQL workspace."
        )

    def confirm_close(self):
        if self._busy or self.adapter.recovery_required:
            return False

        try:
            if not self.adapter.is_dirty:
                return True

            decision = self.decide()

            if decision == SelectionDecision.CANCEL:
                return False

            if decision == SelectionDecision.DISCARD:
                return True

            self.adapter.save()
            return not self.adapter.is_dirty

        except Exception as exc:
            QMessageBox.warning(
                self.window, "Cannot close project", str(exc)
            )
            return False


def wire_postgresql(MainWindow):
    """Install handlers before the existing UI captures callbacks."""

    original_init = MainWindow.__init__
    original_close = MainWindow.closeEvent

    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self.production_workspace = ProductionWorkspace(self)

    def open_project(self):
        return self.production_workspace.open_dialog()

    def save_project(self, save_as=False):
        if save_as:
            return self.production_workspace.save_as_project()

        return self.production_workspace.save()

    def gated(feature):
        def handler(self, *_args, **_kwargs):
            return self.production_workspace.unavailable(
                feature
            )
        return handler

    def close_event(self, event):
        integration = getattr(
            self, "production_workspace", None
        )

        if integration is not None:
            if not integration.confirm_close():
                event.ignore()
                return

        original_close(self, event)

    MainWindow.__init__ = init
    MainWindow.open_project_dialog = open_project
    MainWindow.new_project_dialog = lambda self: self.production_workspace.new_project()
    MainWindow.save_project_dialog = save_project
    MainWindow.edit_game_setup = lambda self: self.production_workspace.edit_game_setup()
    MainWindow.closeEvent = close_event

    for method, feature in {
        "choose_scan": "Choose Scan",
        "choose_mapping": "Choose Mapping",
        "edit_mapping": "Edit Mapping",
        "publish_project_mapping": "Publish Mapping",
        "print_calibrated_playslip": "Calibrated Printing",
    }.items():
        setattr(MainWindow, method, gated(feature))
