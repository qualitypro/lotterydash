"""Native Historical Intelligence dialog for one Pick 3 panel.

Consumes immutable analytical snapshots.
No direct database, printing or ticket-purchase operations.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QGroupBox,
    QScrollArea,
    QWidget,
)

from .historical_intelligence_details import IntelligenceSnapshot
from .historical_combination_chart import CombinationBubbleChart
from .historical_digit_chart import DigitBubbleChart
from .historical_combination_action import CombinationPlayAction
from .historical_digit_action import DigitPlayAction
from .historical_panel_transfer import HistoricalPanelTransfer


class HistoricalIntelligenceDialog(QDialog):
    """Historical analysis bound to an originating editor panel."""

    transferFinished = Signal(object)
    combinationInspectionRequested = Signal(str)
    digitInspectionRequested = Signal(int)

    def __init__(
        self,
        editor,
        panel,
        snapshot,
        parent=None,
        *,
        confirm=None,
    ):
        super().__init__(parent or editor)

        if not isinstance(snapshot, IntelligenceSnapshot):
            raise TypeError("Expected IntelligenceSnapshot")

        self.editor = editor
        self.panel = panel
        self.snapshot = None

        self.controller = HistoricalPanelTransfer(
            editor,
            panel,
            confirm=confirm,
        )

        self.setObjectName("historicalIntelligenceDialog")
        self.setWindowTitle(
            f"Historical Intelligence — Panel {panel.letter}"
        )

        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setModal(True)
        self.resize(1000, 850)
        self.setMinimumSize(680, 520)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(10)

        heading = QLabel(
            f"Historical Intelligence · Panel {panel.letter}"
        )
        heading.setObjectName("sectionTitle")
        outer.addWidget(heading)

        self.context_label = QLabel()
        self.context_label.setWordWrap(True)
        self.context_label.setObjectName(
            "historicalIntelligenceContext"
        )
        outer.addWidget(self.context_label)

        self.sample_label = QLabel()
        self.sample_label.setWordWrap(True)
        self.sample_label.setObjectName(
            "historicalIntelligenceSample"
        )
        outer.addWidget(self.sample_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 4, 0)
        content_layout.setSpacing(12)

        combination_group = QGroupBox(
            "Historical combinations"
        )
        combination_layout = QVBoxLayout(combination_group)

        self.combination_chart = CombinationBubbleChart()
        self.combination_chart.setMinimumHeight(250)

        self.combination_action = CombinationPlayAction(
            self.combination_chart,
            self.controller,
        )

        combination_layout.addWidget(
            self.combination_chart, 1
        )
        combination_layout.addWidget(
            self.combination_action
        )

        content_layout.addWidget(combination_group)

        digit_group = QGroupBox(
            "Individual digit intelligence"
        )
        digit_layout = QVBoxLayout(digit_group)

        self.digit_chart = DigitBubbleChart()
        self.digit_chart.setMinimumHeight(250)

        self.digit_action = DigitPlayAction(
            self.digit_chart,
            self.controller,
        )

        digit_layout.addWidget(self.digit_chart, 1)
        digit_layout.addWidget(self.digit_action)

        content_layout.addWidget(digit_group)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        disclaimer = QLabel(
            "Historical frequencies describe past drawings. "
            "They do not increase the probability of winning "
            "a future drawing. Transferring numbers does not "
            "save, print or purchase a ticket."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setObjectName("mutedLabel")
        outer.addWidget(disclaimer)

        footer = QHBoxLayout()

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        footer.addWidget(self.status_label, 1)

        self.close_button = QPushButton("Close")
        self.close_button.setAutoDefault(False)
        self.close_button.setDefault(False)
        self.close_button.clicked.connect(self.reject)

        footer.addWidget(self.close_button)
        outer.addLayout(footer)

        self.combination_action.transferFinished.connect(
            self._transfer_finished
        )
        self.digit_action.transferFinished.connect(
            self._transfer_finished
        )

        self.combination_chart.drilldownRequested.connect(
            self.combinationInspectionRequested.emit
        )
        self.digit_chart.drilldownRequested.connect(
            self.digitInspectionRequested.emit
        )

        self.set_snapshot(snapshot)

    def set_snapshot(self, snapshot):
        if not isinstance(snapshot, IntelligenceSnapshot):
            raise TypeError("Expected IntelligenceSnapshot")

        filters = snapshot.filters
        result = snapshot.summary

        self.snapshot = snapshot

        month = (
            str(filters.month)
            if filters.month is not None
            else "All"
        )

        day = (
            str(filters.day)
            if filters.day is not None
            else "All"
        )

        sessions = ", ".join(
            session.title()
            for session in filters.sessions
        )

        positions = (
            "All positions"
            if set(filters.positions) == {1, 2, 3}
            else "Positions " + ", ".join(
                str(p) for p in filters.positions
            )
        )

        weighting = (
            f"Recency weighted "
            f"({filters.half_life_years:g}-year half-life)"
            if filters.weighting.value == "recency"
            else "Unweighted"
        )

        self.context_label.setText(
            f"Month: {month}  ·  Day: {day}  ·  "
            f"{sessions}\n"
            f"{weighting}  ·  "
            f"{filters.match_mode.value.title()} combinations"
            f"  ·  {positions}"
        )

        if result.drawing_count:
            self.sample_label.setText(
                f"{result.drawing_count:,} historical drawings"
                f"  ·  {result.digit_count:,} digit observations"
                f"  ·  {result.first_date} to {result.last_date}"
            )
        else:
            self.sample_label.setText(
                "No historical drawings match this selection."
            )

        self.combination_chart.set_result(
            result,
            match_mode=filters.match_mode.value,
            animate=False,
        )

        self.digit_chart.set_result(
            result,
            position_label=positions,
            animate=False,
        )

        for action in (
            self.combination_action,
            self.digit_action,
        ):
            action.last_result = None
            action.feedback.clear()
            action.refresh()

        self.status_label.clear()

    def _transfer_finished(self, result):
        self.status_label.setText(result.message)
        self.transferFinished.emit(result)
