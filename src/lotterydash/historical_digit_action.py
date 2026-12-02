"""Explicit transfer of ranked historical digits into a Pick 3 panel.

Historical frequencies are descriptive.
Ranking does not imply future winning probabilities.
"""

from PySide6.QtCore import Signal, QEvent
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from .historical_digit_chart import DigitBubbleChart
from .historical_panel_transfer import (
    HistoricalPanelTransfer,
    valid_digits,
)


class DigitPlayAction(QWidget):
    """Bind ranked historical digits to one originating panel."""

    transferFinished = Signal(object)

    def __init__(self, chart, controller, parent=None):
        super().__init__(parent)

        if not isinstance(chart, DigitBubbleChart):
            raise TypeError("Expected a historical digit chart")

        if not isinstance(controller, HistoricalPanelTransfer):
            raise TypeError("Expected a historical transfer controller")

        self.chart = chart
        self.controller = controller
        self.last_result = None
        self._busy = False
        self._data_signature = None

        self.setObjectName("historicalDigitPlayAction")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        row = QHBoxLayout()

        self.selection_label = QLabel()
        self.selection_label.setObjectName(
            "historicalDigitRankedSelection"
        )

        row.addWidget(self.selection_label, 1)

        self.play_button = QPushButton("Play these numbers")
        self.play_button.setObjectName(
            "historicalDigitPlayButton"
        )
        self.play_button.setAccessibleName(
            "Transfer three highest-ranked historical digits"
        )
        self.play_button.setAutoDefault(False)
        self.play_button.setDefault(False)

        row.addWidget(self.play_button)
        layout.addLayout(row)

        self.feedback = QLabel()
        self.feedback.setObjectName(
            "historicalDigitTransferFeedback"
        )
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

        disclaimer = QLabel(
            "Digits are ordered by historical weighted frequency. "
            "This is not a prediction or a historical exact-order combination."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setObjectName("mutedLabel")
        layout.addWidget(disclaimer)

        self.chart.selectionChanged.connect(self.refresh)
        self.chart.installEventFilter(self)

        self.play_button.clicked.connect(
            self._transfer_ranked
        )

        self.refresh()

    def ranked_numbers(self):
        digits = tuple(self.chart.top_three_digits)

        if len(digits) != 3:
            return None

        if any(
            type(digit) is not int or not 0 <= digit <= 9
            for digit in digits
        ):
            return None

        if len(set(digits)) != 3:
            return None

        value = "".join(str(digit) for digit in digits)

        return value if valid_digits(value) else None

    def eventFilter(self, watched, event):
        # The accepted chart does not expose a dedicated
        # data-changed signal. Detect changed data during
        # its normal update/paint cycle without modifying it.
        if watched is self.chart and event.type() in (
            QEvent.Type.Paint,
            QEvent.Type.Show,
            QEvent.Type.UpdateRequest,
        ):
            signature = tuple(self.chart.bubbles)

            if signature != self._data_signature:
                self.refresh()

        return super().eventFilter(watched, event)

    def refresh(self, *_):
        signature = tuple(self.chart.bubbles)

        if signature != self._data_signature:
            self._data_signature = signature
            self.last_result = None
            self.feedback.clear()
            self.feedback.setProperty("transferStatus", "")

        value = self.ranked_numbers()
        letter = self.controller.panel.letter

        self.selection_label.setText(
            f"Panel {letter} · Ranked digits: {' · '.join(value)}"
            if value is not None
            else f"Panel {letter} · Insufficient historical digits"
        )

        self.play_button.setEnabled(
            value is not None and not self._busy
        )

        self.play_button.setToolTip(
            f"Transfer {value} to Panel {letter}"
            if value is not None
            else "At least three observed unique digits are required"
        )

    def _transfer_ranked(self, *_):
        if self._busy:
            return None

        value = self.ranked_numbers()

        if value is None:
            self.refresh()
            return None

        self._busy = True
        self.refresh()

        try:
            signature = tuple(self.chart.bubbles)

            def is_current():
                return (
                    self.ranked_numbers() == value
                    and tuple(self.chart.bubbles) == signature
                    and self.isEnabled()
                    and self.chart.isEnabled()
                )

            result = self.controller.transfer(value, is_current=is_current)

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
