"""Generate a full ticket from descriptive historical rankings."""
from collections import Counter
from dataclasses import replace
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from .historical_intelligence import WeightingMode


def rank_candidates(snapshot):
    weights = Counter()
    counts = Counter()
    for row, weight in snapshot.weighted_rows:
        weights[row.combination] += weight
        counts[row.combination] += 1
    return tuple(sorted(weights, key=lambda n: (-weights[n], -counts[n], n)))


def install_magic_ticket(editor, provider, icon):
    from .historical_wand_integration import default_filters
    button = QPushButton("Magic Ticket", editor)
    button.setIcon(icon)
    button.setToolTip("Fill five panels with distinct historically ranked numbers. Not a prediction.")
    heading = editor.layout().itemAt(0).layout()
    index = heading.indexOf(editor.full_slip_randomizer)
    if index < 0:
        raise RuntimeError("Cannot locate full ticket randomizer")
    heading.insertWidget(index + 1, button)
    editor.magic_ticket_button = button

    def generate():
        panels = tuple(editor.panels)
        filters = [replace(default_filters(p), weighting=WeightingMode.RECENCY) for p in panels]
        draws = [p.draw.currentData() for p in panels]
        candidates = []
        cache = {}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for f in filters:
                if f not in cache:
                    cache[f] = rank_candidates(provider(f))
                choice = next((n for n in cache[f] if n not in candidates), None)
                if choice is None:
                    raise ValueError("Not enough distinct historical combinations for this date and session.")
                candidates.append(choice)
            for p, draw in zip(panels, draws):
                if min(p.play_type.findData("straight"), p.amount.findData("1.00"), p.draw.findData(draw)) < 0:
                    raise ValueError("Unsupported ticket configuration")
        except Exception as error:
            QMessageBox.warning(editor, "Magic Ticket unavailable", str(error))
            return
        finally:
            QApplication.restoreOverrideCursor()
        answer = QMessageBox.question(editor, "Magic Ticket",
            "Replace all five panels with historically ranked combinations?\n\n"
            + "\n".join(f"{p.letter}: {n}" for p, n in zip(panels, candidates))
            + "\n\nStraight, $1 per panel, existing draw selections. Reset global options. "
            "Historical frequency does not improve drawing odds. No printing or purchase.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        editor.clear_all()
        for p, n, draw in zip(panels, candidates, draws):
            p.enabled.setChecked(True)
            p.manual.setChecked(True)
            p.play_type.setCurrentIndex(p.play_type.findData("straight"))
            p.amount.setCurrentIndex(p.amount.findData("1.00"))
            p.draw.setCurrentIndex(p.draw.findData(draw))
            p.set_digits(n)
            p._panel_toggled(True)
        editor._changed()

    button.clicked.connect(generate)
