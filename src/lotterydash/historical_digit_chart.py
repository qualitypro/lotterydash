"""Native historical digit-frequency visualization.

This widget displays descriptive historical statistics.
It does not calculate future winning probabilities,
modify playslips, or perform database operations.
"""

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

from PySide6.QtWidgets import QWidget, QToolTip


@dataclass(frozen=True, slots=True)
class DigitBubble:

    digit: int
    count: int
    weighted_count: float
    share: float

    def __post_init__(self):

        if type(self.digit) is not int:
            raise ValueError("Invalid digit")

        if not 0 <= self.digit <= 9:
            raise ValueError("Invalid digit")

        if type(self.count) is not int:
            raise ValueError("Invalid count")

        if self.count < 0:
            raise ValueError("Invalid count")

        if (
            not isfinite(self.weighted_count)
            or self.weighted_count < 0
        ):
            raise ValueError("Invalid weighted count")

        if (
            not isfinite(self.share)
            or not 0 <= self.share <= 1
        ):
            raise ValueError("Invalid share")

        if self.count == 0 and (
            self.weighted_count != 0
            or self.share != 0
        ):
            raise ValueError(
                "Zero count has nonzero frequency"
            )

        if self.count > 0 and (
            self.weighted_count <= 0
            or self.share <= 0
        ):
            raise ValueError(
                "Observed digit has zero frequency"
            )

    @classmethod
    def from_frequency(cls, frequency):

        label = str(frequency.label)

        if len(label) != 1 or label not in "0123456789":
            raise ValueError("Invalid frequency label")

        return cls(
            digit=int(label),
            count=frequency.count,
            weighted_count=frequency.weighted_count,
            share=frequency.share,
        )


@dataclass(frozen=True, slots=True)
class DigitGeometry:

    bubble: DigitBubble
    x: float
    y: float
    radius: float

    def contains(self, point):

        return (
            (point.x() - self.x) ** 2
            + (point.y() - self.y) ** 2
            <= max(7.0, self.radius) ** 2
        )


@dataclass(frozen=True, slots=True)
class DigitPlot:

    left: float
    right: float
    top: float
    bottom: float
    maximum_share: float

    def y_for(self, share):

        return self.bottom - (
            share / self.maximum_share
        ) * (self.bottom - self.top)


def ranked_digits(bubbles):

    return tuple(sorted(
        (
            bubble for bubble in bubbles
            if bubble.count > 0
        ),
        key=lambda bubble: (
            -bubble.weighted_count,
            -bubble.count,
            bubble.digit,
        ),
    ))


def make_plot(bubbles, width, height):

    if width < 100 or height < 100:
        return None

    maximum = max(
        (bubble.share for bubble in bubbles),
        default=0.0,
    )

    scale = min(
        1.0,
        max(
            0.20,
            ceil((maximum * 1.10) / 0.05) * 0.05,
        ),
    )

    return DigitPlot(
        left=52.0,
        right=width - 16.0,
        top=42.0,
        bottom=height - 65.0,
        maximum_share=scale,
    )


def digit_layout(
    bubbles,
    width,
    height,
    *,
    display_shares=None,
    axis_maximum=None,
):

    bubbles = tuple(bubbles)

    plot = make_plot(bubbles, width, height)

    if plot is None:
        return ()

    if axis_maximum is not None:

        plot = DigitPlot(
            plot.left,
            plot.right,
            plot.top,
            plot.bottom,
            axis_maximum,
        )

    if plot.bottom <= plot.top:
        return ()

    spacing = (plot.right - plot.left) / 10

    maximum_radius = min(
        27.0,
        spacing * 0.40,
        (plot.bottom - plot.top) * 0.12,
    )

    maximum_share = max(
        (bubble.share for bubble in bubbles),
        default=0.0,
    )

    result = []

    for bubble in bubbles:

        share = (
            display_shares.get(
                bubble.digit,
                bubble.share,
            )
            if display_shares is not None
            else bubble.share
        )

        radius = (
            maximum_radius * sqrt(
                bubble.share / maximum_share
            )
            if maximum_share > 0 and bubble.share > 0
            else min(5.0, maximum_radius)
        )

        result.append(
            DigitGeometry(
                bubble=bubble,
                x=plot.left + (
                    bubble.digit + 0.5
                ) * spacing,
                y=plot.y_for(share),
                radius=radius,
            )
        )

    return tuple(result)


class DigitBubbleChart(QWidget):

    selectionChanged = Signal(int)
    drilldownRequested = Signal(int)

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setObjectName(
            "historicalDigitBubbleChart"
        )

        self.setAccessibleName(
            "Historical individual digit frequencies"
        )

        self.setAccessibleDescription(
            "Ten digits in numerical order. "
            "Vertical position represents historical "
            "frequency. Use arrow keys to select "
            "a digit and Enter to inspect details."
        )

        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )

        self.setMouseTracking(True)

        self._bubbles = ()
        self._selected = None
        self._hovered = None
        self._position_label = "All positions"
        self._progress = 1.0
        self._old_shares = {}
        self._old_axis = 0.20

        self._animation = QPropertyAnimation(
            self,
            b"transitionProgress",
            self,
        )

        self._animation.setDuration(280)

        self._animation.setEasingCurve(
            QEasingCurve.Type.OutCubic
        )

    def sizeHint(self):

        return QSize(760, 380)

    def minimumSizeHint(self):

        return QSize(440, 260)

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
    def bubbles(self):

        return self._bubbles

    @property
    def selected_digit(self):

        return self._selected

    @property
    def has_observations(self):

        return any(
            bubble.count > 0
            for bubble in self._bubbles
        )

    @property
    def ranking(self):

        return ranked_digits(self._bubbles)

    @property
    def top_three_digits(self):

        ranked = self.ranking

        if len(ranked) < 3:
            return ()

        return tuple(
            bubble.digit
            for bubble in ranked[:3]
        )

    def set_frequencies(
        self,
        frequencies,
        *,
        position_label="All positions",
        animate=True,
    ):

        self.set_bubbles(
            tuple(
                DigitBubble.from_frequency(item)
                for item in frequencies
            ),
            position_label=position_label,
            animate=animate,
        )

    def set_result(
        self,
        result,
        *,
        position_label="All positions",
        animate=True,
    ):

        self.set_frequencies(
            result.digits,
            position_label=position_label,
            animate=animate,
        )

    def _target_axis(self):

        plot = make_plot(
            self._bubbles,
            self.width(),
            self.height(),
        )

        return (
            plot.maximum_share
            if plot is not None
            else 0.20
        )

    def _display_axis(self):

        return self._old_axis + (
            self._target_axis() - self._old_axis
        ) * self._progress

    def _display_shares(self):

        return {
            bubble.digit: (
                self._old_shares.get(
                    bubble.digit,
                    0.0,
                )
                + (
                    bubble.share
                    - self._old_shares.get(
                        bubble.digit,
                        0.0,
                    )
                ) * self._progress
            )
            for bubble in self._bubbles
        }

    def set_bubbles(
        self,
        bubbles,
        *,
        position_label="All positions",
        animate=True,
    ):

        bubbles = tuple(bubbles)

        if not all(
            isinstance(bubble, DigitBubble)
            for bubble in bubbles
        ):
            raise TypeError("Invalid digit record")

        if len(bubbles) != 10 or {
            bubble.digit for bubble in bubbles
        } != set(range(10)):

            raise ValueError(
                "Exactly ten unique digits required"
            )

        total = sum(
            bubble.share for bubble in bubbles
        )

        observed = any(
            bubble.count > 0 for bubble in bubbles
        )

        if observed and abs(total - 1.0) > 1e-8:

            raise ValueError(
                "Digit frequencies must sum to one"
            )

        if not observed and total != 0:

            raise ValueError(
                "Empty frequencies must sum to zero"
            )

        if not isinstance(position_label, str):
            raise TypeError("Invalid position label")

        if not position_label.strip():
            raise ValueError("Invalid position label")

        previous = self._selected

        old_shares = self._display_shares()
        old_axis = self._display_axis()

        self._animation.stop()

        self._old_shares = old_shares
        self._old_axis = old_axis

        self._bubbles = tuple(sorted(
            bubbles,
            key=lambda bubble: bubble.digit,
        ))

        self._position_label = position_label
        self._hovered = None

        ranking = self.ranking

        self._selected = (
            previous
            if previous is not None and observed
            else ranking[0].digit
            if ranking
            else None
        )

        if self._selected != previous:

            self.selectionChanged.emit(
                self._selected
                if self._selected is not None
                else -1
            )

        if animate and observed:

            self._set_progress(0.0)

            self._animation.setStartValue(0.0)
            self._animation.setEndValue(1.0)
            self._animation.start()

        else:

            self._set_progress(1.0)

        self.update()

    def geometries(self):

        return digit_layout(
            self._bubbles,
            self.width(),
            self.height(),
            display_shares=self._display_shares(),
            axis_maximum=self._display_axis(),
        )

    def select_digit(self, digit):

        if (
            type(digit) is not int
            or not 0 <= digit <= 9
            or not self.has_observations
        ):
            return False

        if digit != self._selected:

            self._selected = digit
            self.selectionChanged.emit(digit)
            self.update()

        return True

    def request_drilldown(self):

        if (
            self._selected is None
            or not self.has_observations
        ):
            return False

        self.drilldownRequested.emit(
            self._selected
        )

        return True

    def _hit(self, point):

        for geometry in self.geometries():

            if geometry.contains(point):
                return geometry.bubble

        return None

    def mousePressEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            bubble = self._hit(event.position())

            if (
                bubble is not None
                and self.select_digit(bubble.digit)
            ):

                self.setFocus()
                event.accept()
                return

        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):

        if event.button() == Qt.MouseButton.LeftButton:

            bubble = self._hit(event.position())

            if (
                bubble is not None
                and self.select_digit(bubble.digit)
            ):

                self.request_drilldown()
                event.accept()
                return

        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):

        bubble = self._hit(event.position())

        self._hovered = (
            bubble.digit
            if bubble is not None
            else None
        )

        if bubble is not None:

            ranking = {
                item.digit: index + 1
                for index, item in enumerate(
                    self.ranking
                )
            }

            rank = ranking.get(
                bubble.digit,
                "Not observed",
            )

            self.setCursor(
                Qt.CursorShape.PointingHandCursor
            )

            QToolTip.showText(
                event.globalPosition().toPoint(),
                (
                    f"Digit: {bubble.digit}\n"
                    f"Position: {self._position_label}\n"
                    f"Occurrences: {bubble.count:,}\n"
                    f"Weighted count: "
                    f"{bubble.weighted_count:.4f}\n"
                    f"Historical share: "
                    f"{bubble.share:.4%}\n"
                    f"Historical rank: {rank}"
                ),
                self,
            )

        else:

            self.unsetCursor()
            QToolTip.hideText()

        self.update()

        super().mouseMoveEvent(event)

    def leaveEvent(self, event):

        self._hovered = None

        self.unsetCursor()
        QToolTip.hideText()

        self.update()

        super().leaveEvent(event)

    def keyPressEvent(self, event):

        if not self.has_observations:

            super().keyPressEvent(event)
            return

        digit = (
            self._selected
            if self._selected is not None
            else 0
        )

        key = event.key()

        if key in (
            Qt.Key.Key_Right,
            Qt.Key.Key_Down,
        ):

            self.select_digit((digit + 1) % 10)

        elif key in (
            Qt.Key.Key_Left,
            Qt.Key.Key_Up,
        ):

            self.select_digit((digit - 1) % 10)

        elif key == Qt.Key.Key_Home:

            self.select_digit(0)

        elif key == Qt.Key.Key_End:

            self.select_digit(9)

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

            base = palette.color(
                QPalette.ColorRole.Base
            )

            text = palette.color(
                QPalette.ColorRole.Text
            )

            accent = palette.color(
                QPalette.ColorRole.Highlight
            )

            accent_text = palette.color(
                QPalette.ColorRole.HighlightedText
            )

            painter.fillRect(self.rect(), base)

            plot = make_plot(
                self._bubbles,
                self.width(),
                self.height(),
            )

            if plot is None:
                return

            if plot.bottom <= plot.top:
                return

            plot = DigitPlot(
                plot.left,
                plot.right,
                plot.top,
                plot.bottom,
                self._display_axis(),
            )

            grid_color = QColor(text)
            grid_color.setAlpha(40)

            reference_color = QColor(text)
            reference_color.setAlpha(150)

            painter.setFont(self.font())

            for index in range(5):

                share = (
                    plot.maximum_share * index / 4
                )

                y = plot.y_for(share)

                painter.setPen(
                    QPen(grid_color, 1)
                )

                painter.drawLine(
                    QPointF(plot.left, y),
                    QPointF(plot.right, y),
                )

                painter.setPen(text)

                painter.drawText(
                    QRectF(0, y - 10, 46, 20),
                    Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignVCenter,
                    f"{share:.1%}",
                )

            reference_y = plot.y_for(0.10)

            painter.setPen(
                QPen(
                    reference_color,
                    1.3,
                    Qt.PenStyle.DashLine,
                )
            )

            painter.drawLine(
                QPointF(
                    plot.left,
                    reference_y,
                ),
                QPointF(
                    plot.right,
                    reference_y,
                ),
            )

            painter.setPen(text)

            painter.drawText(
                QRectF(
                    plot.left,
                    4,
                    plot.right - plot.left,
                    24,
                ),
                Qt.AlignmentFlag.AlignCenter,
                "Historical digit frequency",
            )

            for geometry in self.geometries():

                bubble = geometry.bubble

                selected = (
                    bubble.digit == self._selected
                )

                hovered = (
                    bubble.digit == self._hovered
                )

                radius = geometry.radius

                center = QPointF(
                    geometry.x,
                    geometry.y,
                )

                painter.setPen(
                    QPen(grid_color, 1)
                )

                painter.drawLine(
                    center,
                    QPointF(
                        geometry.x,
                        plot.bottom,
                    ),
                )

                if bubble.count == 0:

                    painter.setBrush(
                        Qt.BrushStyle.NoBrush
                    )

                    painter.setPen(
                        QPen(
                            accent if selected else text,
                            2.5 if selected else 1.2,
                        )
                    )

                else:

                    color = QColor(accent)

                    color.setAlpha(
                        255
                        if selected
                        else 225
                        if hovered
                        else 175
                    )

                    painter.setBrush(
                        QBrush(color)
                    )

                    painter.setPen(
                        QPen(
                            accent,
                            3.0 if selected else 1.0,
                        )
                    )

                painter.drawEllipse(
                    center,
                    radius,
                    radius,
                )

                if bubble.count > 0 and radius >= 10:

                    font = QFont(self.font())
                    font.setBold(True)

                    font.setPixelSize(
                        max(
                            9,
                            min(21, int(radius)),
                        )
                    )

                    painter.setFont(font)

                    painter.setPen(accent_text)

                    painter.drawText(
                        QRectF(
                            geometry.x - radius,
                            geometry.y - radius,
                            radius * 2,
                            radius * 2,
                        ),
                        Qt.AlignmentFlag.AlignCenter,
                        str(bubble.digit),
                    )

                font = QFont(self.font())

                font.setPixelSize(10)

                painter.setFont(font)
                painter.setPen(text)

                column_width = (
                    plot.right - plot.left
                ) / 10

                painter.drawText(
                    QRectF(
                        geometry.x - column_width / 2,
                        geometry.y - radius - 17,
                        column_width,
                        16,
                    ),
                    Qt.AlignmentFlag.AlignCenter,
                    f"{bubble.share:.1%}",
                )

                painter.drawText(
                    QRectF(
                        geometry.x - column_width / 2,
                        plot.bottom + 10,
                        column_width,
                        20,
                    ),
                    Qt.AlignmentFlag.AlignCenter,
                    str(bubble.digit),
                )

            painter.setFont(self.font())
            painter.setPen(text)

            footer = (
                f"{self._position_label} | "
                "Dashed line: 10% reference"
            )

            if not self.has_observations:

                footer = (
                    "No historical digit observations "
                    "match the selected filters."
                )

            painter.drawText(
                QRectF(
                    6,
                    self.height() - 27,
                    self.width() - 12,
                    22,
                ),
                Qt.AlignmentFlag.AlignCenter,
                footer,
            )

        finally:

            painter.end()
