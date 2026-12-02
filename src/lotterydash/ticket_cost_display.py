"""Read-only live ticket purchase cost display."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLayout,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QDialog,
    QDialogButtonBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from .ticket_pricing import (
    PanelSelection,
    TicketOptions,
    price_ticket,
)


def capture_ticket(window):
    """Read current controls without changing editor state."""

    game = window.game_selector.currentData()

    if window.project is None:
        return price_ticket("pick3")

    if game != "pick3":
        return price_ticket(game)

    editor = window.panel_editor

    panels = tuple(
        PanelSelection(
            letter=panel.letter,
            active=panel.enabled.isChecked(),
            mode=panel.mode(),
            digits=panel.digits_text(),
            play_type=panel.play_type.currentData(),
            amount=panel.amount.currentData(),
            draw=panel.draw.currentData(),
            fireball=panel.fireball.isChecked(),
        )
        for panel in editor.panels
    )

    options = editor.global_options()

    return price_ticket(
        game,
        panels,
        TicketOptions(
            days=options["days"],
            fireball=options["fireball"],
            quick_picks=str(options["quick_picks"]),
        ),
    )


def line_display(line):
    if not line.available:
        return "Unavailable"

    if line.minimum != line.maximum:
        return (
            f"${line.minimum:.2f} - "
            f"${line.maximum:.2f}"
        )

    prefix = "Est. " if line.provisional else ""

    return f"{prefix}${line.minimum:.2f}"


class TicketCostDisplay(QFrame):
    """Compact header display with a read-only breakdown."""

    def __init__(self, window):
        super().__init__(window)

        self.window_owner = window
        self.result = None
        self._signature = None

        self.setObjectName("ticketCostDisplay")
        self.setAccessibleName("Ticket purchase cost")

        self.setStyleSheet("""
            QFrame#ticketCostDisplay {
                background: #f0f7f4;
                border: 1px solid #b8d9ca;
                border-radius: 6px;
            }
            QLabel#ticketCostQuestion {
                color: #425b50;
                font-size: 10px;
                border: none;
                background: transparent;
            }
            QLabel#ticketCostAmount {
                color: #17664b;
                font-size: 22px;
                font-weight: 700;
                border: none;
                background: transparent;
            }
            QLabel#ticketCostStatus {
                color: #425b50;
                font-size: 10px;
                border: none;
                background: transparent;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(2)

        self.question = QLabel(
            "How much will it cost to play this ticket?"
        )
        self.question.setObjectName("ticketCostQuestion")
        layout.addWidget(self.question)

        row = QHBoxLayout()
        row.setSpacing(8)

        self.amount = QLabel("$0.00")
        self.amount.setObjectName("ticketCostAmount")
        self.amount.setAccessibleName(
            "Current estimated ticket purchase cost"
        )
        self.amount.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )

        row.addWidget(self.amount)
        row.addStretch()

        self.details = QPushButton("Breakdown")
        self.details.setObjectName("subtleButton")
        self.details.setToolTip(
            "Show the individual ticket cost calculations"
        )
        self.details.clicked.connect(self.show_breakdown)

        row.addWidget(self.details)
        layout.addLayout(row)

        self.status = QLabel("No payable selections")
        self.status.setObjectName("ticketCostStatus")
        layout.addWidget(self.status)

        # Periodic reconciliation covers signal-blocked
        # project restoration and transactional recovery.
        self.timer = QTimer(self)
        self.timer.setInterval(150)
        self.timer.timeout.connect(self.refresh)

        self.refresh()
        self.timer.start()

    def refresh(self, *_):
        window = self.window_owner

        if getattr(window, "_loading_project", False):
            return

        try:
            result = capture_ticket(window)
        except (ValueError, TypeError, KeyError, AttributeError):
            self.result = None
            self._signature = None
            self.amount.setText("Pricing unavailable")
            self.status.setText("Editor state unavailable")
            self.details.setEnabled(False)
            return

        signature = (
            result,
            window.project is None,
        )

        if signature == self._signature:
            return

        self._signature = signature
        self.result = result

        self.amount.setText(result.display)
        self.details.setEnabled(True)

        if window.project is None:
            status = "No active project"
        elif not result.available:
            status = "Review cost breakdown"
        elif not result.exact:
            status = "Provisional purchase estimate"
        elif result.total == 0:
            status = "No payable selections"
        else:
            status = "Calculated purchase cost"

        self.status.setText(status)

        tooltip = "\n".join(result.notes)

        self.setToolTip(
            tooltip or "Estimated retailer purchase cost"
        )

    def show_breakdown(self):
        self.refresh()

        result = self.result

        if result is None:
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Ticket purchase cost")
        dialog.resize(620, 380)

        layout = QVBoxLayout(dialog)

        heading = QLabel(result.display)
        heading.setStyleSheet(
            "font-size: 24px; font-weight: 700;"
        )
        layout.addWidget(heading)

        description = QLabel(
            "Estimated purchase cost based on "
            "the current ticket selections."
        )
        description.setWordWrap(True)
        layout.addWidget(description)

        table = QTableWidget(len(result.lines), 3)
        table.setHorizontalHeaderLabels(
            ["Selection", "Cost", "Details"]
        )

        table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        table.verticalHeader().setVisible(False)

        header = table.horizontalHeader()

        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )

        for index, line in enumerate(result.lines):
            table.setItem(
                index, 0, QTableWidgetItem(line.label)
            )

            amount = QTableWidgetItem(line_display(line))
            amount.setTextAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
            )

            table.setItem(index, 1, amount)
            table.setItem(
                index, 2, QTableWidgetItem(line.note)
            )

        table.resizeRowsToContents()
        layout.addWidget(table)

        disclaimer = QLabel(
            "The lottery retailer determines the final "
            "purchase price and ticket eligibility."
        )
        disclaimer.setWordWrap(True)
        layout.addWidget(disclaimer)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close
        )
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)

        dialog.exec()


def install_ticket_cost_display(window):
    """Install once, preserving existing header controls."""

    existing = getattr(
        window, "ticket_cost_display", None
    )

    if existing is not None:
        return existing

    title = window.project_title

    layout = next(
        (
            candidate
            for candidate in window.findChildren(QLayout)
            if candidate.indexOf(title) >= 0
            and hasattr(candidate, "insertWidget")
        ),
        None,
    )

    if layout is None:
        raise RuntimeError(
            "Cannot locate project header layout"
        )

    display = TicketCostDisplay(window)

    layout.addWidget(display)

    window.ticket_cost_display = display

    return display
