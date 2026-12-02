"""Explicit historical-number transfer into an existing Pick 3 panel.

Historical statistics are descriptive, not predictive.
This module does not save, purchase, print or access a database.
"""

from dataclasses import dataclass
from enum import Enum

from PySide6.QtWidgets import QMessageBox


class TransferStatus(str, Enum):
    APPLIED = "applied"
    UNCHANGED = "unchanged"
    CANCELLED = "cancelled"
    BLOCKED = "blocked"
    INVALID = "invalid"
    STALE = "stale"


@dataclass(frozen=True, slots=True)
class TransferResult:
    status: TransferStatus
    panel: str
    digits: str
    message: str

    @property
    def applied(self):
        return self.status == TransferStatus.APPLIED


def valid_digits(value):
    return (
        isinstance(value, str)
        and len(value) == 3
        and all(c in "0123456789" for c in value)
    )


def capture_editor(editor):
    """Capture exact visible panel state, including partial positions."""

    return (
        tuple(
            (
                panel.letter,
                panel.enabled.isChecked(),
                panel.mode(),
                tuple(box.text() for box in panel.digit_boxes),
                panel.play_type.currentData(),
                panel.amount.currentData(),
                panel.draw.currentData(),
                panel.fireball.isChecked(),
            )
            for panel in editor.panels
        ),
        dict(editor.global_options()),
    )


def confirm_replacement(panel, previous, proposed):
    visible = "".join(digit or "–" for digit in previous)

    answer = QMessageBox.question(
        panel,
        "Play These Numbers",
        f"Replace Panel {panel.letter} numbers?\n\n"
        f"Existing: {visible}\n"
        f"Selected: {proposed}\n\n"
        "Other panel settings will remain unchanged.\n"
        "This does not save, print or purchase a ticket.",
        QMessageBox.StandardButton.Yes |
        QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )

    return answer == QMessageBox.StandardButton.Yes


class HistoricalPanelTransfer:
    """Transfer controller bound to one originating panel."""

    def __init__(self, editor, panel, *, confirm=None):
        if not any(item is panel for item in editor.panels):
            raise ValueError("Panel does not belong to this editor")

        self.editor = editor
        self.panel = panel
        self.confirm = confirm or confirm_replacement

    def _result(self, status, digits, message):
        return TransferResult(
            status,
            self.panel.letter,
            digits if isinstance(digits, str) else "",
            message,
        )

    def _protection_error(self, digits):
        panel = self.panel

        if not any(p is panel for p in self.editor.panels):
            return "Originating panel is no longer available."

        if not self.editor.isEnabled() or not panel.isEnabled():
            return "The playslip editor is disabled."

        if not panel.enabled.isChecked():
            return "Activate the originating panel first."

        if panel.mode() != "manual":
            return "Switch the originating panel to manual mode first."

        if not all(box.isEnabled() for box in panel.digit_boxes):
            return "The originating digit controls are disabled."

        gap = False

        for item in self.editor.panels:
            if not item.enabled.isChecked():
                gap = True
            elif gap:
                return "Panels must be active consecutively from A."

        kind = panel.play_type.currentData()

        if kind in ("box", "straight_box") and len(set(digits)) == 1:
            return "This combination is incompatible with the selected play type."

        if kind == "straight_box" and panel.amount.currentData() != "1.00":
            return "Straight/Box requires the supported $1 wager."

        return None

    def transfer(self, digits, *, is_current=None):
        """Apply digits only while the caller's research remains current."""
        if not valid_digits(digits):
            return self._result(
                TransferStatus.INVALID,
                digits,
                "Expected exactly three ASCII digits.",
            )

        error = self._protection_error(digits)

        if error:
            return self._result(
                TransferStatus.BLOCKED, digits, error
            )

        before = capture_editor(self.editor)

        previous = tuple(
            box.text() for box in self.panel.digit_boxes
        )

        if previous == tuple(digits):
            return self._result(
                TransferStatus.UNCHANGED,
                digits,
                "The originating panel already contains these numbers.",
            )

        if any(previous):
            if not self.confirm(self.panel, previous, digits):
                return self._result(
                    TransferStatus.CANCELLED,
                    digits,
                    "Replacement cancelled.",
                )

        # A modal confirmation may run a nested Qt event loop.
        # Refuse to apply a selection against changed editor state.
        if capture_editor(self.editor) != before:
            return self._result(
                TransferStatus.STALE,
                digits,
                "Editor state changed during confirmation.",
            )

        error = self._protection_error(digits)

        if error:
            return self._result(
                TransferStatus.BLOCKED, digits, error
            )

        if is_current is not None and not is_current():
            return self._result(
                TransferStatus.STALE, digits,
                "Historical selection changed during confirmation.",
            )

        # Reuse the accepted editor notification mechanism.
        self.panel.set_digits(digits)

        return self._result(
            TransferStatus.APPLIED,
            digits,
            f"Panel {self.panel.letter} updated.",
        )
