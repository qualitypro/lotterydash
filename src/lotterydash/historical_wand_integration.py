"""Panel-specific historical intelligence controls."""

from datetime import date
import logging

from PySide6.QtCore import Qt, QPointF, QLineF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPen, QColor
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QMessageBox,
)

from .historical_intelligence import IntelligenceFilter
from .historical_interactive_dialog import (
    InteractiveHistoricalIntelligenceDialog,
)


def wand_icon():
    """Draw a compact vector-style wand without external assets."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    pen = QPen(QColor("#3468ad"))
    pen.setWidthF(4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)

    painter.setPen(pen)
    painter.drawLine(QLineF(7, 26, 22, 11))

    pen.setColor(QColor("#c18b26"))
    pen.setWidthF(2)
    painter.setPen(pen)

    for x, y in ((24, 5), (12, 7), (27, 18)):
        painter.drawLine(
            QPointF(x - 3, y),
            QPointF(x + 3, y),
        )
        painter.drawLine(
            QPointF(x, y - 3),
            QPointF(x, y + 3),
        )

    painter.end()
    return QIcon(pixmap)


def default_filters(panel, today=None, *, target=None):
    today = today or date.today()
    target = target or today

    session = panel.draw.currentData()

    sessions = (
        (session,)
        if session in ("midday", "evening")
        else ("midday", "evening")
    )

    return IntelligenceFilter(
        as_of=today,
        month=target.month,
        day=target.day,
        sessions=sessions,
    )


class HistoricalWandIntegration:
    """Install one historical intelligence action per panel."""

    def __init__(
        self,
        editor,
        snapshot_provider,
        parent=None,
        *,
        dialog_factory=None,
    ):
        if not callable(snapshot_provider):
            raise TypeError("Snapshot provider must be callable")

        if getattr(editor, "_historical_wand_integration", None):
            raise RuntimeError("Historical controls already installed")

        self.editor = editor
        self.snapshot_provider = snapshot_provider
        self.parent = parent or editor
        self.dialog_factory = (
            dialog_factory
            or InteractiveHistoricalIntelligenceDialog
        )

        self.buttons = {}
        self._busy = False

        panels = tuple(editor.panels)

        if tuple(p.letter for p in panels) != tuple("ABCDE"):
            raise RuntimeError("Expected five Pick 3 panels")

        sheet_layout = panels[0].parentWidget().layout()
        header = sheet_layout.itemAt(0).widget()
        header_layout = header.layout()

        if header_layout.itemAt(2).widget().text() != "⤨":
            raise RuntimeError("Unexpected playslip header layout")

        for panel in panels:
            row = panel.layout()

            if row.indexOf(panel.randomizer) < 0:
                raise RuntimeError("Cannot locate randomizer")

        heading = QLabel("✦")
        heading.setObjectName("columnHeader")
        heading.setFixedWidth(30)
        heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        heading.setToolTip("Historical Intelligence")

        header_layout.insertWidget(3, heading)

        for panel in panels:
            button = QPushButton(panel)
            button.setIcon(wand_icon())
            button.setFixedWidth(30)

            button.setObjectName(
                f"historicalWandPanel{panel.letter}"
            )

            button.setAccessibleName(
                f"Historical Intelligence for Panel {panel.letter}"
            )

            button.setToolTip(
                f"Inspect historical drawing statistics "
                f"for Panel {panel.letter}"
            )

            button.setAutoDefault(False)
            button.setDefault(False)

            row = panel.layout()

            row.insertWidget(
                row.indexOf(panel.randomizer) + 1,
                button,
            )

            button.clicked.connect(
                lambda checked=False, target=panel:
                    self.open_panel(target)
            )

            self.buttons[panel.letter] = button

        from .magic_ticket import install_magic_ticket
        install_magic_ticket(editor, snapshot_provider, wand_icon())
        editor._historical_wand_integration = self

    def open_panel(self, panel):
        if self._busy:
            return None

        if not any(panel is item for item in self.editor.panels):
            raise ValueError("Unknown originating panel")

        self._busy = True
        dialog = None

        try:
            calendar = getattr(self.editor, "magic_ticket_target_date", None)
            target = calendar.date().toPython() if calendar is not None else date.today()
            dialog = self.dialog_factory(
                self.editor,
                panel,
                default_filters(panel, target=target),
                self.snapshot_provider,
                self.parent,
            )

            return dialog.exec()

        except Exception as error:
            logging.getLogger(__name__).exception("Historical Intelligence launch failed for panel %s", panel.letter)
            QMessageBox.warning(
                self.parent,
                "Historical Intelligence unavailable",
                "Historical drawing data could not be loaded. "
                f"Details: {type(error).__name__}: {error}\\n"
                "No playslip changes were requested by opening "
                "this window.",
            )

            return None

        finally:
            if dialog is not None:
                dialog.deleteLater()

            self._busy = False


def install(editor, snapshot_provider, parent=None):
    existing = getattr(
        editor,
        "_historical_wand_integration",
        None,
    )

    if existing is not None:
        return existing

    return HistoricalWandIntegration(
        editor,
        snapshot_provider,
        parent,
    )
