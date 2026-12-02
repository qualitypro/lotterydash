"""Explicit ordering selection for historical Pick 3 Box results.

This module does not modify the playslip, save projects,
access databases, print or purchase tickets.
"""

from itertools import permutations

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .historical_panel_transfer import valid_digits


ORDER_SENSITIVE_PLAY_TYPES = frozenset({
    "straight",
    "straight_box",
    "front_pair",
    "back_pair",
})

UNORDERED_PLAY_TYPES = frozenset({
    "box",
    "combo",
})

PLAY_LABELS = {
    "straight": "Straight",
    "straight_box": "Straight/Box",
    "front_pair": "Front Pair",
    "back_pair": "Back Pair",
    "box": "Box",
    "combo": "Combo",
}


def permutation_choices(digits):
    """Return unique three-character orderings."""

    if not valid_digits(digits):
        raise ValueError("Expected exactly three ASCII digits")

    return tuple(sorted({
        "".join(parts)
        for parts in permutations(digits)
    }))


def requires_ordering(match_mode, play_type):
    """Identify transfers requiring explicit ordering."""

    mode = getattr(match_mode, "value", match_mode)
    kind = getattr(play_type, "value", play_type)

    if mode not in ("exact", "box"):
        raise ValueError("Unsupported historical match mode")

    if kind not in PLAY_LABELS:
        raise ValueError("Unsupported destination play type")

    return (
        mode == "box"
        and kind in ORDER_SENSITIVE_PLAY_TYPES
    )


class HistoricalOrderingDialog(QDialog):
    """Choose an ordering without mutating the editor."""

    def __init__(
        self,
        digits,
        panel_letter,
        play_type,
        parent=None,
    ):
        super().__init__(parent)

        self.choices = permutation_choices(digits)

        if panel_letter not in tuple("ABCDE"):
            raise ValueError("Invalid originating panel")

        kind = getattr(play_type, "value", play_type)

        if kind not in ORDER_SENSITIVE_PLAY_TYPES:
            raise ValueError(
                "Ordering selection requires "
                "an order-sensitive play"
            )

        self.source_digits = digits
        self.panel_letter = panel_letter
        self.play_type = kind
        self._selected = None
        self._accepted_ordering = None

        self.setObjectName("historicalOrderingDialog")
        self.setWindowTitle("Choose number ordering")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.resize(460, 330)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        heading = QLabel("Choose number ordering")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)

        context = QLabel(
            f"Panel {panel_letter} · {PLAY_LABELS[kind]}"
        )
        layout.addWidget(context)

        source = QLabel(
            f"Historical Box combination: {digits}"
        )
        source.setObjectName("historicalOrderingSource")
        layout.addWidget(source)

        explanation = QLabel(
            "Select the exact ordering you want "
            "to transfer to the originating panel."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}

        grid = QGridLayout()
        grid.setSpacing(8)

        for index, value in enumerate(self.choices):
            button = QPushButton(value)
            button.setObjectName(
                f"historicalOrderingChoice{value}"
            )
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setDefault(False)
            button.setMinimumHeight(42)
            button.setAccessibleName(
                f"Select ordering {value}"
            )

            self.group.addButton(button)
            self.buttons[value] = button

            button.clicked.connect(
                lambda checked=False, v=value:
                    self.select_ordering(v)
            )

            grid.addWidget(
                button, index // 3, index % 3
            )

        layout.addLayout(grid)

        self.selection_label = QLabel(
            "No ordering selected."
        )
        self.selection_label.setObjectName(
            "historicalOrderingSelection"
        )
        layout.addWidget(self.selection_label)

        disclaimer = QLabel(
            "Historical Box frequency describes "
            "all matching arrangements together. "
            "It does not establish the frequency "
            "of any individual ordering or predict "
            "future results."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setObjectName("mutedLabel")
        layout.addWidget(disclaimer)

        layout.addStretch()

        footer = QHBoxLayout()

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.setDefault(False)
        self.cancel_button.clicked.connect(self.reject)

        self.play_button = QPushButton(
            "Play these numbers"
        )
        self.play_button.setAutoDefault(False)
        self.play_button.setDefault(False)
        self.play_button.setEnabled(False)
        self.play_button.clicked.connect(self.accept)

        footer.addWidget(self.cancel_button)
        footer.addStretch()
        footer.addWidget(self.play_button)

        layout.addLayout(footer)

        self.cancel_button.setFocus()

    @property
    def selected_ordering(self):
        return self._selected

    @property
    def accepted_ordering(self):
        return self._accepted_ordering

    def select_ordering(self, value):
        if value not in self.choices:
            return False

        self._selected = value
        self.buttons[value].setChecked(True)

        self.selection_label.setText(
            f"Selected ordering: {value}"
        )
        self.play_button.setEnabled(True)

        return True

    def accept(self):
        if self._selected not in self.choices:
            return

        self._accepted_ordering = self._selected
        super().accept()

    def reject(self):
        self._accepted_ordering = None
        super().reject()


def choose_ordering(
    digits,
    panel_letter,
    play_type,
    parent=None,
):
    """Return the explicitly accepted ordering or None."""

    dialog = HistoricalOrderingDialog(
        digits,
        panel_letter,
        play_type,
        parent,
    )

    try:
        result = dialog.exec()

        if result != QDialog.DialogCode.Accepted:
            return None

        return dialog.accepted_ordering

    finally:
        dialog.deleteLater()
