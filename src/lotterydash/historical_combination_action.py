"""Explicit transfer action for historical combination charts."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from .historical_combination_chart import CombinationBubbleChart
from .historical_panel_transfer import (
    HistoricalPanelTransfer,
    TransferStatus,
    TransferResult,
    capture_editor,
    valid_digits,
)


from .historical_ordering_dialog import (
    choose_ordering,
    permutation_choices,
    requires_ordering,
)


class CombinationPlayAction(QWidget):
    """Bind one chart to one originating playslip panel."""

    transferFinished = Signal(object)

    def __init__(self, chart, controller, parent=None):
        super().__init__(parent)

        if not isinstance(chart, CombinationBubbleChart):
            raise TypeError("Expected a combination bubble chart")

        if not isinstance(controller, HistoricalPanelTransfer):
            raise TypeError("Expected a historical panel transfer controller")

        self.chart = chart
        self.controller = controller
        self.last_result = None
        self._busy = False

        self.setObjectName("historicalCombinationPlayAction")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        row = QHBoxLayout()

        self.selection_label = QLabel()
        self.selection_label.setObjectName(
            "historicalCombinationSelection"
        )

        row.addWidget(self.selection_label, 1)

        self.play_button = QPushButton("Play these numbers")
        self.play_button.setObjectName(
            "historicalCombinationPlayButton"
        )
        self.play_button.setAutoDefault(False)
        self.play_button.setDefault(False)
        self.play_button.setAccessibleName(
            "Transfer selected historical combination"
        )

        row.addWidget(self.play_button)
        layout.addLayout(row)

        self.feedback = QLabel()
        self.feedback.setObjectName(
            "historicalCombinationTransferFeedback"
        )
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

        disclaimer = QLabel(
            "Historical frequencies describe past drawings, "
            "not future winning probabilities."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setObjectName("mutedLabel")
        layout.addWidget(disclaimer)

        self.chart.selectionChanged.connect(
            self._selection_changed
        )

        self.play_button.clicked.connect(
            self._transfer_selected
        )

        self.refresh()

    def selected_digits(self):
        value = self.chart.selected_combination

        if not valid_digits(value):
            return None

        if value not in {
            bubble.label for bubble in self.chart.bubbles
        }:
            return None

        return value

    def refresh(self):
        value = self.selected_digits()
        letter = self.controller.panel.letter

        self.selection_label.setText(
            f"Panel {letter} · Selected: {value}"
            if value is not None
            else f"Panel {letter} · No combination selected"
        )

        self.play_button.setEnabled(
            value is not None and not self._busy
        )

        self.play_button.setToolTip(
            f"Transfer {value} to Panel {letter}"
            if value is not None
            else "Select a historical combination first"
        )

    def _selection_changed(self, *_):
        self.feedback.clear()
        self.last_result = None
        self.refresh()

    def _protected_transfer(self, digits):
        """Resolve Box ordering before using the transfer controller."""

        controller = self.controller
        panel = controller.panel

        def result(status, message):
            return TransferResult(
                status,
                panel.letter,
                digits,
                message,
            )

        # Preserve all existing panel protections before
        # opening an additional modal dialog.
        error = controller._protection_error(digits)

        if error:
            return result(TransferStatus.BLOCKED, error)

        match_mode = self.chart._match_mode
        play_type = panel.play_type.currentData()

        try:
            ordering_required = requires_ordering(
                match_mode, play_type
            )
        except ValueError as exc:
            return result(
                TransferStatus.INVALID,
                str(exc),
            )

        chart_before = tuple(self.chart.bubbles)

        def is_current():
            return (
                self.selected_digits() == digits
                and self.chart._match_mode == match_mode
                and tuple(self.chart.bubbles) == chart_before
                and self.isEnabled()
                and self.chart.isEnabled()
            )

        if not is_current():
            return result(TransferStatus.STALE, "Historical selection is no longer current.")

        if not ordering_required:
            return controller.transfer(digits, is_current=is_current)

        before = capture_editor(controller.editor)

        ordering = choose_ordering(
            digits,
            panel.letter,
            play_type,
            self,
        )

        if ordering is None:
            return result(
                TransferStatus.CANCELLED,
                "Number ordering selection cancelled.",
            )

        if (
            capture_editor(controller.editor) != before
            or self.selected_digits() != digits
            or self.chart._match_mode != match_mode
            or tuple(self.chart.bubbles) != chart_before
            or not self.isEnabled()
            or not self.chart.isEnabled()
        ):
            return result(
                TransferStatus.STALE,
                "Editor or historical selection changed "
                "during ordering selection.",
            )

        if ordering not in permutation_choices(digits):
            return result(
                TransferStatus.INVALID,
                "Selected ordering is not a valid "
                "permutation of the historical combination.",
            )

        # The original controller retains replacement
        # confirmation and its own stale-state protections.
        return controller.transfer(ordering, is_current=is_current)

    def _transfer_selected(self, *_):
        if self._busy:
            return None

        digits = self.selected_digits()

        if digits is None:
            self.refresh()
            return None

        self._busy = True
        self.refresh()

        try:
            result = self._protected_transfer(digits)
            self.last_result = result

            self.feedback.setText(result.message)

            self.feedback.setProperty(
                "transferStatus",
                result.status.value,
            )

            self.transferFinished.emit(result)

            return result

        finally:
            self._busy = False
            self.refresh()
