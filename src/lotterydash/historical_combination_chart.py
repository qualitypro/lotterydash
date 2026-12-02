"""Native, read-only historical combination visualization."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite, sqrt

from PySide6.QtCore import (
    Qt,
    QPointF,
    QRectF,
    QSize,
    Signal,
    Property,
    QPropertyAnimation,
    QEasingCurve,
)

from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QBrush,
    QPalette,
)

from PySide6.QtWidgets import (
    QWidget,
    QToolTip,
)


@dataclass(frozen=True, slots=True)
class CombinationBubble:

    label: str
    count: int
    weighted_count: float
    share: float

    def __post_init__(self):

        if (
            not isinstance(self.label, str)
            or len(self.label) != 3
            or any(
                c not in "0123456789"
                for c in self.label
            )
        ):
            raise ValueError("Invalid combination")

        if type(self.count) is not int or self.count < 1:
            raise ValueError("Invalid occurrence count")

        if (
            not isfinite(self.weighted_count)
            or self.weighted_count <= 0
        ):
            raise ValueError("Invalid weighted count")

        if (
            not isfinite(self.share)
            or not 0 < self.share <= 1
        ):
            raise ValueError("Invalid frequency share")

    @classmethod
    def from_frequency(cls, frequency):

        return cls(
            label=frequency.label,
            count=frequency.count,
            weighted_count=frequency.weighted_count,
            share=frequency.share,
        )


@dataclass(frozen=True, slots=True)
class BubbleGeometry:

    bubble: CombinationBubble
    x: float
    y: float
    radius: float

    def contains(self, point):

        return (
            (point.x() - self.x) ** 2
            + (point.y() - self.y) ** 2
            <= self.radius ** 2
        )


def bubble_layout(bubbles, width, height):

    """Deterministic responsive layout.

    Bubble area is proportional to frequency share.
    Every circle occupies its own non-overlapping cell.
    """

    bubbles = tuple(bubbles)

    if not bubbles or width <= 0 or height <= 0:
        return ()

    margin = min(18.0, width / 10, height / 10)

    usable_width = width - 2 * margin
    usable_height = height - 2 * margin

    if usable_width <= 0 or usable_height <= 0:
        return ()

    count = len(bubbles)

    columns = max(
        1,
        min(
            count,
            ceil(sqrt(
                count * usable_width / usable_height
            )),
        ),
    )

    rows = ceil(count / columns)

    cell_width = usable_width / columns
    cell_height = usable_height / rows

    maximum_radius = min(
        cell_width,
        cell_height,
    ) * 0.43

    maximum_share = max(
        bubble.share for bubble in bubbles
    )

    result = []

    for index, bubble in enumerate(bubbles):

        row, column = divmod(index, columns)

        row_count = min(
            columns,
            count - row * columns,
        )

        row_offset = (
            usable_width - row_count * cell_width
        ) / 2

        x = (
            margin
            + row_offset
            + (column + 0.5) * cell_width
        )

        y = margin + (row + 0.5) * cell_height

        radius = maximum_radius * sqrt(
            bubble.share / maximum_share
        )

        result.append(
            BubbleGeometry(
                bubble,
                x,
                y,
                radius,
            )
        )

    return tuple(result)


class CombinationBubbleChart(QWidget):

    selectionChanged = Signal(str)
    drilldownRequested = Signal(str)

    MAX_VISIBLE = 24

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setObjectName(
            "historicalCombinationBubbleChart"
        )

        self.setAccessibleName(
            "Historical combination frequencies"
        )

        self.setAccessibleDescription(
            "Select a historical combination. "
            "Use arrow keys to change selection. "
            "Press Enter to inspect historical details."
        )

        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )

        self.setMouseTracking(True)

        self._bubbles = ()
        self._selected = None
        self._hovered = None
        self._total_combinations = 0
        self._match_mode = "exact"
        self._progress = 1.0

        self._animation = QPropertyAnimation(
            self,
            b"transitionProgress",
            self,
        )

        self._animation.setDuration(220)

        self._animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )

    def sizeHint(self):

        return QSize(640, 340)

    def minimumSizeHint(self):

        return QSize(300, 220)

    def _get_progress(self):

        return self._progress

    def _set_progress(self, value):

        self._progress = float(value)
        self.update()

    transitionProgress = Property(
        float,
        _get_progress,
        _set_progress,
    )

    @property
    def selected_combination(self):

        return self._selected

    @property
    def bubbles(self):

        return self._bubbles

    @property
    def total_combinations(self):

        return self._total_combinations

    def set_result(
        self,
        result,
        *,
        match_mode="exact",
        limit=12,
        animate=True,
    ):

        bubbles = tuple(
            CombinationBubble.from_frequency(item)
            for item in result.combinations
            if item.count > 0 and item.share > 0
        )

        self.set_bubbles(
            bubbles,
            match_mode=match_mode,
            limit=limit,
            animate=animate,
        )

    def set_bubbles(
        self,
        bubbles,
        *,
        match_mode="exact",
        limit=12,
        animate=True,
    ):

        mode = getattr(
            match_mode,
            "value",
            match_mode,
        )

        if mode not in ("exact", "box"):
            raise ValueError("Invalid match mode")

        if (
            type(limit) is not int
            or not 1 <= limit <= self.MAX_VISIBLE
        ):
            raise ValueError("Invalid bubble limit")

        bubbles = tuple(bubbles)

        if not all(
            isinstance(b, CombinationBubble)
            for b in bubbles
        ):
            raise TypeError("Invalid bubble record")

        if len({
            b.label for b in bubbles
        }) != len(bubbles):
            raise ValueError("Duplicate combination")

        ordered = tuple(sorted(
            bubbles,
            key=lambda b: (
                -b.weighted_count,
                -b.count,
                b.label,
            ),
        ))

        old_selection = self._selected

        self._animation.stop()

        self._total_combinations = len(ordered)
        self._bubbles = ordered[:limit]
        self._match_mode = mode
        self._hovered = None

        labels = {
            b.label for b in self._bubbles
        }

        self._selected = (
            old_selection
            if old_selection in labels
            else (
                self._bubbles[0].label
                if self._bubbles
                else None
            )
        )

        if self._selected != old_selection:

            self.selectionChanged.emit(
                self._selected or ""
            )

        if animate and self._bubbles:

            self._set_progress(0.0)

            self._animation.setStartValue(0.0)
            self._animation.setEndValue(1.0)
            self._animation.start()

        else:

            self._set_progress(1.0)

        self.update()

    def geometries(self):

        height = max(
            0,
            self.height() - 32,
        )

        return bubble_layout(
            self._bubbles,
            self.width(),
            height,
        )

    def _hit(self, point):

        for geometry in self.geometries():

            if geometry.contains(point):
                return geometry.bubble

        return None

    def select_combination(self, label):

        if label not in {
            b.label for b in self._bubbles
        }:
            return False

        if label != self._selected:

            self._selected = label
            self.selectionChanged.emit(label)
            self.update()

        return True

    def request_drilldown(self):

        if self._selected is None:
            return False

        self.drilldownRequested.emit(
            self._selected
        )

        return True

    def mousePressEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            bubble = self._hit(event.position())

            if bubble is not None:

                self.setFocus()
                self.select_combination(bubble.label)

                event.accept()
                return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            bubble = self._hit(event.position())

            if bubble is not None:

                self.select_combination(bubble.label)
                self.request_drilldown()

                event.accept()
                return

        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):

        bubble = self._hit(event.position())

        label = (
            bubble.label
            if bubble is not None
            else None
        )

        if label != self._hovered:

            self._hovered = label
            self.update()

        if bubble is not None:

            self.setCursor(
                Qt.CursorShape.PointingHandCursor
            )

            QToolTip.showText(
                event.globalPosition().toPoint(),
                (
                    f"{bubble.label}\n"
                    f"Occurrences: {bubble.count:,}\n"
                    f"Weighted count: "
                    f"{bubble.weighted_count:.4f}\n"
                    f"Historical share: "
                    f"{bubble.share:.4%}\n"
                    "Double-click for historical details"
                ),
                self,
            )

        else:

            self.unsetCursor()
            QToolTip.hideText()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):

        self._hovered = None
        self.unsetCursor()

        QToolTip.hideText()

        self.update()

        super().leaveEvent(event)

    def keyPressEvent(self, event):

        labels = [
            b.label for b in self._bubbles
        ]

        if not labels:

            super().keyPressEvent(event)
            return

        index = (
            labels.index(self._selected)
            if self._selected in labels
            else 0
        )

        key = event.key()

        if key in (
            Qt.Key.Key_Right,
            Qt.Key.Key_Down,
        ):

            self.select_combination(
                labels[(index + 1) % len(labels)]
            )

        elif key in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Up,
        ):

            self.select_combination(
                labels[(index - 1) % len(labels)]
            )

        elif key == Qt.Key.Key_Home:

            self.select_combination(labels[0])

        elif key == Qt.Key.Key_End:

            self.select_combination(labels[-1])

        elif key in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
        ):

            self.request_drilldown()

        else:

            super().keyPressEvent(event)
            return

        event.accept()

    def paintEvent(self, event):

        painter = QPainter(self)

        try:

            painter.setRenderHint(
                QPainter.RenderHint.Antialiasing,
                True,
            )

            palette = self.palette()

            background = palette.color(
                QPalette.ColorRole.Base
            )

            foreground = palette.color(
                QPalette.ColorRole.Text
            )

            accent = palette.color(
                QPalette.ColorRole.Highlight
            )

            accent_text = palette.color(
                QPalette.ColorRole.HighlightedText
            )

            painter.fillRect(
                self.rect(),
                background,
            )

            if not self._bubbles:

                painter.setPen(foreground)

                painter.drawText(
                    self.rect(),
                    Qt.AlignmentFlag.AlignCenter,
                    "No historical combinations "
                    "match the selected filters.",
                )

                return

            painter.setOpacity(
                0.35 + 0.65 * self._progress
            )

            for geometry in self.geometries():

                bubble = geometry.bubble

                selected = (
                    bubble.label == self._selected
                )

                hovered = (
                    bubble.label == self._hovered
                )

                radius = geometry.radius

                color = QColor(accent)

                if not selected:

                    color.setAlpha(
                        220 if hovered else 165
                    )

                painter.setBrush(QBrush(color))

                painter.setPen(
                    QPen(
                        accent,
                        3.0 if selected else 1.0,
                    )
                )

                center = QPointF(
                    geometry.x,
                    geometry.y,
                )

                painter.drawEllipse(
                    center,
                    radius,
                    radius,
                )

                if radius < 12:
                    continue

                painter.setPen(
                    accent_text
                    if selected
                    else foreground
                )

                label_font = QFont(self.font())

                label_font.setBold(True)

                label_font.setPixelSize(
                    max(
                        9,
                        min(
                            25,
                            int(radius * 0.55),
                        ),
                    )
                )

                painter.setFont(label_font)

                label_rect = QRectF(
                    geometry.x - radius,
                    geometry.y - radius * 0.65,
                    radius * 2,
                    radius * 0.85,
                )

                painter.drawText(
                    label_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    bubble.label,
                )

                if radius >= 22:

                    share_font = QFont(self.font())

                    share_font.setPixelSize(
                        max(
                            8,
                            min(
                                13,
                                int(radius * 0.28),
                            ),
                        )
                    )

                    painter.setFont(share_font)

                    painter.drawText(
                        QRectF(
                            geometry.x - radius,
                            geometry.y + radius * 0.15,
                            radius * 2,
                            radius * 0.55,
                        ),
                        Qt.AlignmentFlag.AlignCenter,
                        f"{bubble.share:.2%}",
                    )

            painter.setOpacity(1.0)
            painter.setFont(self.font())
            painter.setPen(foreground)

            footer = (
                f"{len(self._bubbles)} of "
                f"{self._total_combinations} "
                f"{self._match_mode} combinations"
                "  |  Historical frequency"
            )

            painter.drawText(
                QRectF(
                    8,
                    self.height() - 30,
                    max(0, self.width() - 16),
                    24,
                ),
                Qt.AlignmentFlag.AlignCenter,
                footer,
            )

        finally:

            painter.end()
