"""Searchable archived project inventory for the desktop workspace."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .repository_models import ProjectSummary


class ArchivedProjectsDialog(QDialog):
    """Read-only inventory browser returning an observed project summary."""

    def __init__(self, parent, load_projects):
        super().__init__(parent)

        self._load_projects = load_projects
        self._projects = {}
        self.selected_project = None
        self._loading = False
        self._inventory_error = None

        self.setWindowTitle("Archived Projects")
        self.setMinimumSize(720, 420)
        self.resize(980, 540)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        heading = QLabel("Archived Projects")
        heading.setObjectName("archivedProjectsHeading")

        font = heading.font()
        font.setBold(True)
        font.setPointSize(font.pointSize() + 3)
        heading.setFont(font)

        layout.addWidget(heading)

        description = QLabel(
            "Browse archived projects and restore them to the "
            "active inventory. Saved revisions are preserved."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        filters = QHBoxLayout()

        self.search = QLineEdit(self)
        self.search.setPlaceholderText(
            "Search project name, game or identity..."
        )
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName("Search archived projects")

        self.game_filter = QComboBox(self)
        self.game_filter.setAccessibleName("Filter by game")
        self.game_filter.addItem("All games", None)

        self.reset_button = QPushButton("Reset filters", self)
        self.refresh_button = QPushButton("Refresh", self)

        filters.addWidget(self.search, 1)
        filters.addWidget(self.game_filter)
        filters.addWidget(self.reset_button)
        filters.addWidget(self.refresh_button)

        layout.addLayout(filters)

        self.table = QTableWidget(0, 5, self)

        self.table.setHorizontalHeaderLabels([
            "Project name",
            "Game",
            "Revision",
            "Last modified",
            "Project identity",
        ])

        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(True)

        header = self.table.horizontalHeader()

        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )

        for column in (1, 2, 3):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(
            4, QHeaderView.ResizeMode.Interactive
        )

        self.table.setColumnWidth(4, 240)

        layout.addWidget(self.table, 1)

        self.status_label = QLabel(self)
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status_label)

        self.details_label = QLabel(
            "Select an archived project to restore.", self
        )
        self.details_label.setWordWrap(True)
        self.details_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.details_label)

        buttons = QHBoxLayout()
        buttons.addStretch()

        self.clear_button = QPushButton("Clear selection", self)
        self.close_button = QPushButton("Close", self)
        self.restore_button = QPushButton("Restore project...", self)

        self.restore_button.setEnabled(False)
        self.restore_button.setAutoDefault(False)
        self.close_button.setDefault(True)

        buttons.addWidget(self.clear_button)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.restore_button)

        layout.addLayout(buttons)

        self.search.textChanged.connect(self.apply_filters)
        self.game_filter.currentIndexChanged.connect(
            self.apply_filters
        )
        self.reset_button.clicked.connect(self.reset_filters)
        self.refresh_button.clicked.connect(self.refresh_inventory)
        self.clear_button.clicked.connect(self.clear_selection)
        self.close_button.clicked.connect(self.reject)
        self.restore_button.clicked.connect(self.accept_selection)

        self.table.itemSelectionChanged.connect(
            self.update_selection
        )

        self.refresh_inventory()
        self.search.setFocus()

    @staticmethod
    def game_name(project):
        return project.game_code or "Unknown game"

    def refresh_inventory(self):
        """Refresh without retaining stale selectable tokens."""

        if self._loading:
            return

        self._loading = True
        self.refresh_button.setEnabled(False)

        previous_game = self.game_filter.currentData()

        self._projects = {}
        self.selected_project = None

        self.table.clearSelection()
        self.table.setRowCount(0)
        self.restore_button.setEnabled(False)

        try:
            projects = tuple(self._load_projects())

            inventory = {}

            for project in projects:
                if not isinstance(project, ProjectSummary):
                    raise TypeError("Invalid archived project summary.")

                if project.status != "archived":
                    raise ValueError(
                        "Inventory contains a non-archived project."
                    )

                identity = str(project.token.project_id)

                if identity in inventory:
                    raise ValueError(
                        "Duplicate project identity in inventory."
                    )

                inventory[identity] = project

            self._projects = inventory

            games = sorted({
                self.game_name(project)
                for project in inventory.values()
            }, key=str.casefold)

            self.game_filter.blockSignals(True)

            try:
                self.game_filter.clear()
                self.game_filter.addItem("All games", None)

                for game in games:
                    self.game_filter.addItem(game, game)

                index = self.game_filter.findData(previous_game)
                self.game_filter.setCurrentIndex(max(0, index))

            finally:
                self.game_filter.blockSignals(False)

        except Exception as exc:
            self._projects = {}
            self._inventory_error = str(exc)
            self.show_inventory_error()
            return

        finally:
            self._loading = False
            self.refresh_button.setEnabled(True)

        self._inventory_error = None
        self.apply_filters()

    def show_inventory_error(self):
        self.table.clearSelection()
        self.table.setRowCount(0)
        self.selected_project = None
        self.restore_button.setEnabled(False)
        self.clear_button.setEnabled(False)

        self.status_label.setText(
            "Archived inventory unavailable: "
            + self._inventory_error
            + "\nUse Refresh to try again."
        )

        self.details_label.setText(
            "Restoration is unavailable until inventory loads."
        )

    def apply_filters(self, *_):
        if self._loading:
            return

        if self._inventory_error is not None:
            self.show_inventory_error()
            return

        query = self.search.text().strip().casefold()
        game = self.game_filter.currentData()

        visible = []

        for identity, project in self._projects.items():
            game_name = self.game_name(project)

            if game is not None and game_name != game:
                continue

            searchable = " ".join((
                project.name,
                game_name,
                identity,
            )).casefold()

            if query and query not in searchable:
                continue

            visible.append(project)

        self.selected_project = None

        self.table.setSortingEnabled(False)
        self.table.clearSelection()
        self.table.setRowCount(len(visible))

        for row, project in enumerate(visible):
            identity = str(project.token.project_id)

            name_item = QTableWidgetItem(project.name)
            name_item.setData(
                Qt.ItemDataRole.UserRole, identity
            )

            revision_item = QTableWidgetItem()
            revision_item.setData(
                Qt.ItemDataRole.DisplayRole,
                project.token.revision_number,
            )
            revision_item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
            )

            modified = project.updated_at.isoformat(
                sep=" ", timespec="seconds"
            )

            items = (
                name_item,
                QTableWidgetItem(self.game_name(project)),
                revision_item,
                QTableWidgetItem(modified),
                QTableWidgetItem(identity),
            )

            for column, item in enumerate(items):
                item.setToolTip(item.text())
                self.table.setItem(row, column, item)

        self.table.setSortingEnabled(True)
        self.clear_selection()

        total = len(self._projects)

        if total == 0:
            self.status_label.setText(
                "There are no archived projects."
            )
        elif not visible:
            self.status_label.setText(
                "No archived projects match the current filters."
            )
        else:
            self.status_label.setText(
                f"{len(visible)} of {total} archived projects"
            )

    def reset_filters(self):
        self.search.clear()
        self.game_filter.setCurrentIndex(0)
        self.apply_filters()

    def clear_selection(self):
        if self._inventory_error is not None:
            self.show_inventory_error()
            return

        self.table.clearSelection()
        self.selected_project = None
        self.restore_button.setEnabled(False)
        self.clear_button.setEnabled(False)
        self.details_label.setText(
            "Select an archived project to restore."
        )

    def update_selection(self):
        if self._inventory_error is not None:
            self.selected_project = None
            self.restore_button.setEnabled(False)
            self.clear_button.setEnabled(False)
            return

        rows = self.table.selectionModel().selectedRows()

        project = None

        if len(rows) == 1:
            item = self.table.item(rows[0].row(), 0)

            if item is not None:
                identity = item.data(Qt.ItemDataRole.UserRole)
                project = self._projects.get(identity)

        self.selected_project = project

        self.restore_button.setEnabled(project is not None)
        self.clear_button.setEnabled(project is not None)

        if project is None:
            self.details_label.setText(
                "Select an archived project to restore."
            )
            return

        self.details_label.setText(
            f"{project.name}\n"
            f"Game: {self.game_name(project)}"
            f" | Revision: {project.token.revision_number}\n"
            f"Identity: {project.token.project_id}"
        )

    def accept_selection(self):
        self.update_selection()

        if self.selected_project is not None:
            self.accept()

    def reject(self):
        self.selected_project = None
        super().reject()
