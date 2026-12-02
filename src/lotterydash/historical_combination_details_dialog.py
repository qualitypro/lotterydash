"""Native historical combination analytics.

Presentation-only widgets consuming the accepted analytical
snapshot. No database access, ticket mutation or printing.
"""

from __future__ import annotations

from dataclasses import replace
from math import isfinite

from PySide6.QtCore import (
    Qt,
    QRectF,
    QPointF,
    QSize,
)

from PySide6.QtGui import (
    QColor,
    QPainter,
    QPen,
    QPalette,
    QPolygonF,
)

from PySide6.QtWidgets import (
    QWidget,
    QDialog,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QGroupBox,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QDialogButtonBox,
    QTabWidget,
)

from .historical_intelligence import MatchMode
from .historical_intelligence_details import IntelligenceSnapshot


def comparison_value(row, metric):
    """Return a display value without recalculating analytics."""

    if metric == "count":
        return float(row.count)

    if metric == "weighted_count":
        return float(row.weighted_count)

    if metric == "share":
        return float(row.share) * 100.0

    if metric == "raw_share":
        return float(row.raw_share) * 100.0

    raise ValueError(f"Unsupported metric: {metric}")


def format_value(value, metric):

    if metric == "count":
        return f"{value:,.0f}"

    if metric in ("share", "raw_share"):
        return f"{value:.2f}%"

    return f"{value:,.3f}"


def comparison_tooltip(row):

    return (
        f"{row.label}\n"
        f"Occurrences: {row.count:,}\n"
        f"Weighted occurrences: {row.weighted_count:.4f}\n"
        f"Sample size: {row.denominator_count:,}\n"
        f"Raw frequency: {row.raw_share:.4%}\n"
        f"Weighted frequency: {row.share:.4%}"
    )


class ComparisonChart(QWidget):
    """Responsive native line, bar and doughnut charts."""

    METRICS = (
        "count",
        "weighted_count",
        "share",
        "raw_share",
    )

    KINDS = ("line", "bar", "donut")

    def __init__(self, kind, parent=None):

        super().__init__(parent)

        if kind not in self.KINDS:
            raise ValueError("Unsupported chart kind")

        self.kind = kind
        self.rows = ()
        self.chart_metric = "count"
        self._hits = []

        self.setMinimumSize(280, 180)
        self.setMouseTracking(True)

        self.setAccessibleName(
            f"Historical {kind} comparison chart"
        )

    def sizeHint(self):

        return QSize(440, 245)

    @property
    def values(self):

        return tuple(
            comparison_value(row, self.chart_metric)
            for row in self.rows
        )

    def set_data(self, rows, metric="count"):

        if metric not in self.METRICS:
            raise ValueError("Unsupported chart metric")

        if self.kind == "donut" and metric not in (
            "count", "weighted_count"
        ):
            raise ValueError(
                "Distribution requires additive values"
            )

        rows = tuple(rows)

        for row in rows:

            value = comparison_value(row, metric)

            if not isfinite(value) or value < 0:
                raise ValueError("Invalid chart value")

        self.rows = rows
        self.chart_metric = metric

        self.update()

    def _colors(self):

        palette = self.palette()

        return (
            palette.color(QPalette.ColorRole.Base),
            palette.color(QPalette.ColorRole.Text),
            palette.color(QPalette.ColorRole.Highlight),
        )

    def paintEvent(self, event):

        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        base, text, accent = self._colors()

        painter.fillRect(self.rect(), base)

        self._hits = []

        values = self.values

        if not values or max(values) <= 0:

            painter.setPen(text)

            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No matching historical occurrences",
            )

            return

        if self.kind == "line":
            self._paint_line(painter, values, text, accent)

        elif self.kind == "bar":
            self._paint_bars(painter, values, text, accent)

        else:
            self._paint_donut(painter, values, text)

    def _paint_line(self, painter, values, text, accent):

        area = QRectF(
            65,
            18,
            max(1, self.width() - 85),
            max(1, self.height() - 55),
        )

        maximum = max(values)

        grid = QColor(text)
        grid.setAlpha(45)

        for tick in range(5):

            fraction = tick / 4
            y = area.bottom() - area.height() * fraction

            painter.setPen(QPen(grid, 1))

            painter.drawLine(
                QPointF(area.left(), y),
                QPointF(area.right(), y),
            )

            painter.setPen(text)

            painter.drawText(
                QRectF(2, y - 10, 57, 20),
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter,
                format_value(
                    maximum * fraction,
                    self.chart_metric,
                ),
            )

        points = []

        for index, value in enumerate(values):

            fraction = (
                index / (len(values) - 1)
                if len(values) > 1
                else 0.5
            )

            x = area.left() + area.width() * fraction

            y = (
                area.bottom()
                - area.height() * value / maximum
            )

            points.append(QPointF(x, y))

            self._hits.append(
                (
                    QRectF(x - 7, y - 9, 14, 18),
                    self.rows[index],
                )
            )

        painter.setPen(QPen(accent, 2))

        if len(points) > 1:

            painter.drawPolyline(
                QPolygonF(points)
            )

        painter.setBrush(accent)

        for point in points:

            painter.drawEllipse(point, 2.8, 2.8)

        painter.setPen(text)

        step = max(1, (len(points) + 5) // 6)

        indexes = list(
            range(0, len(points), step)
        )

        if len(points) - 1 not in indexes:
            indexes.append(len(points) - 1)

        for index in indexes:

            x = points[index].x()

            painter.drawText(
                QRectF(
                    x - 24,
                    area.bottom() + 6,
                    48,
                    22,
                ),
                Qt.AlignmentFlag.AlignCenter,
                self.rows[index].label,
            )

    def _paint_bars(self, painter, values, text, accent):

        area = QRectF(
            48,
            10,
            max(1, self.width() - 142),
            max(1, self.height() - 20),
        )

        maximum = max(values)
        row_height = area.height() / len(values)

        for index, value in enumerate(values):

            y = area.top() + index * row_height

            bar = QRectF(
                area.left(),
                y + row_height * 0.18,
                area.width() * value / maximum,
                row_height * 0.64,
            )

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent)

            painter.drawRoundedRect(bar, 3, 3)

            painter.setPen(text)

            painter.drawText(
                QRectF(0, y, 42, row_height),
                Qt.AlignmentFlag.AlignCenter,
                self.rows[index].label,
            )

            painter.drawText(
                QRectF(
                    area.right() + 7,
                    y,
                    83,
                    row_height,
                ),
                Qt.AlignmentFlag.AlignVCenter
                | Qt.AlignmentFlag.AlignLeft,
                format_value(value, self.chart_metric),
            )

            self._hits.append(
                (
                    QRectF(
                        0,
                        y,
                        self.width(),
                        row_height,
                    ),
                    self.rows[index],
                )
            )

    def _paint_donut(self, painter, values, text):

        total = sum(values)

        colors = (
            QColor("#4386BD"),
            QColor("#429E8B"),
            QColor("#B48747"),
            QColor("#9168BA"),
        )

        diameter = max(
            30,
            min(
                self.width() * 0.46,
                self.height() - 36,
            ),
        )

        circle = QRectF(
            14,
            (self.height() - diameter) / 2,
            diameter,
            diameter,
        )

        start = 90 * 16
        remaining = 360 * 16

        painter.setPen(Qt.PenStyle.NoPen)

        for index, value in enumerate(values):

            span = (
                remaining
                if index == len(values) - 1
                else round(value / total * 360 * 16)
            )

            span = max(0, min(remaining, span))

            painter.setBrush(
                colors[index % len(colors)]
            )

            painter.drawPie(circle, start, -span)

            start -= span
            remaining -= span

        inner = circle.adjusted(
            diameter * 0.23,
            diameter * 0.23,
            -diameter * 0.23,
            -diameter * 0.23,
        )

        painter.setBrush(
            self.palette().color(
                QPalette.ColorRole.Base
            )
        )

        painter.drawEllipse(inner)

        painter.setPen(text)

        painter.drawText(
            inner,
            Qt.AlignmentFlag.AlignCenter,
            format_value(total, self.chart_metric),
        )

        legend_x = circle.right() + 16

        for index, value in enumerate(values):

            y = 24 + index * 48

            painter.setPen(Qt.PenStyle.NoPen)

            painter.setBrush(
                colors[index % len(colors)]
            )

            painter.drawRoundedRect(
                QRectF(legend_x, y, 10, 10),
                2,
                2,
            )

            painter.setPen(text)

            painter.drawText(
                QRectF(
                    legend_x + 16,
                    y - 5,
                    self.width() - legend_x - 18,
                    20,
                ),
                Qt.AlignmentFlag.AlignVCenter,
                self.rows[index].label.title(),
            )

            painter.drawText(
                QRectF(
                    legend_x,
                    y + 13,
                    self.width() - legend_x - 4,
                    22,
                ),
                Qt.AlignmentFlag.AlignVCenter,
                (
                    f"{format_value(value, self.chart_metric)}"
                    f" ({value / total:.1%})"
                ),
            )

            self._hits.append(
                (
                    QRectF(
                        legend_x,
                        y - 5,
                        self.width() - legend_x,
                        42,
                    ),
                    self.rows[index],
                )
            )

    def mouseMoveEvent(self, event):

        point = event.position()

        for area, row in self._hits:

            if area.contains(point):

                self.setToolTip(
                    comparison_tooltip(row)
                )

                return

        self.setToolTip("")


class NumericItem(QTableWidgetItem):
    """Keep numeric table sorting numeric."""

    def __init__(self, text, value):

        super().__init__(text)

        self.setData(
            Qt.ItemDataRole.UserRole,
            value,
        )

    def __lt__(self, other):

        left = self.data(
            Qt.ItemDataRole.UserRole
        )

        right = other.data(
            Qt.ItemDataRole.UserRole
        )

        if left is not None and right is not None:
            return left < right

        return super().__lt__(other)


class CombinationDetailsDialog(QDialog):
    """Expanded analytics for a selected historical combination."""

    def __init__(self, snapshot, combination, parent=None):

        super().__init__(parent)

        self._original_snapshot = snapshot
        self.snapshot = snapshot
        self.combination = str(combination)

        self.details = None

        self.setObjectName(
            "historicalCombinationDetailsDialog"
        )

        self.setWindowTitle(
            f"LotteryDash — Combination {self.combination}"
        )

        self.resize(1100, 780)
        self.setMinimumSize(720, 600)

        root = QVBoxLayout(self)

        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        heading = QLabel(
            f"Historical combination {self.combination}"
        )

        font = heading.font()
        font.setPointSize(font.pointSize() + 5)
        font.setBold(True)
        heading.setFont(font)

        root.addWidget(heading)

        self.context_label = QLabel()
        self.context_label.setWordWrap(True)

        root.addWidget(self.context_label)

        controls = QHBoxLayout()

        controls.addWidget(QLabel("Match mode"))

        self.mode = QComboBox()

        self.mode.addItem("Exact order", "exact")
        self.mode.addItem("Any order (Box)", "box")

        controls.addWidget(self.mode)

        controls.addSpacing(18)
        controls.addWidget(QLabel("Chart measure"))

        self.metric_selector = QComboBox()

        self.metric_selector.addItem(
            "Occurrences", "count"
        )

        self.metric_selector.addItem(
            "Weighted occurrences", "weighted_count"
        )

        self.metric_selector.addItem(
            "Weighted frequency (%)", "share"
        )

        self.metric_selector.addItem(
            "Raw frequency (%)", "raw_share"
        )

        controls.addWidget(self.metric_selector)
        controls.addStretch()

        root.addLayout(controls)

        stats = QGridLayout()

        self.stat_labels = {}

        for index, (key, title) in enumerate(
            (
                ("sample", "Historical drawings"),
                ("exact", "Exact occurrences"),
                ("box", "Box occurrences"),
                ("frequency", "Selected frequency"),
            )
        ):

            group = QGroupBox(title)
            layout = QVBoxLayout(group)

            label = QLabel("—")

            label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            value_font = label.font()

            value_font.setPointSize(
                value_font.pointSize() + 5
            )

            value_font.setBold(True)

            label.setFont(value_font)

            layout.addWidget(label)

            self.stat_labels[key] = label

            stats.addWidget(group, 0, index)

        root.addLayout(stats)

        self.tabs = QTabWidget()

        root.addWidget(self.tabs, 1)

        overview = QWidget()

        overview_layout = QGridLayout(overview)

        self.timeline = ComparisonChart("line")
        self.permutations = ComparisonChart("bar")
        self.sessions = ComparisonChart("donut")
        self.session_rates = ComparisonChart("bar")

        for index, (title, widget) in enumerate(
            (
                ("Annual timeline", self.timeline),
                (
                    "Exact permutation comparison",
                    self.permutations,
                ),
                (
                    "Session occurrence distribution",
                    self.sessions,
                ),
                (
                    "Session frequency within each sample",
                    self.session_rates,
                ),
            )
        ):

            group = QGroupBox(title)
            layout = QVBoxLayout(group)

            layout.addWidget(widget)

            overview_layout.addWidget(
                group,
                index // 2,
                index % 2,
            )

        self.tabs.addTab(overview, "Overview")

        history = QWidget()
        history_layout = QVBoxLayout(history)

        self.history_label = QLabel()

        history_layout.addWidget(self.history_label)

        self.history = QTableWidget(0, 5)

        self.history.setHorizontalHeaderLabels(
            (
                "Drawing date",
                "Session",
                "Combination",
                "Fireball",
                "Recency weight",
            )
        )

        self.history.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.history.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.history.setAlternatingRowColors(True)

        self.history.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        history_layout.addWidget(self.history)

        self.tabs.addTab(
            history,
            "Occurrence history",
        )

        self.comparison_table = QTableWidget(0, 6)

        self.comparison_table.setHorizontalHeaderLabels(
            (
                "Group",
                "Occurrences",
                "Sample size",
                "Weighted count",
                "Raw frequency",
                "Weighted frequency",
            )
        )

        self.comparison_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.comparison_table.setAlternatingRowColors(True)

        self.comparison_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        self.tabs.addTab(
            self.comparison_table,
            "Detailed statistics",
        )

        notice = QLabel(
            "Historical frequencies describe past results. "
            "They do not predict independent future drawings."
        )

        notice.setWordWrap(True)

        root.addWidget(notice)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close
        )

        buttons.rejected.connect(self.reject)

        root.addWidget(buttons)

        mode = getattr(
            snapshot.filters.match_mode,
            "value",
            snapshot.filters.match_mode,
        )

        self.mode.setCurrentIndex(
            self.mode.findData(mode)
        )

        weighting = getattr(
            snapshot.filters.weighting,
            "value",
            snapshot.filters.weighting,
        )

        if weighting == "recency":

            self.metric_selector.setCurrentIndex(
                self.metric_selector.findData("weighted_count")
            )

        self.mode.currentIndexChanged.connect(
            self._refresh_details
        )

        self.metric_selector.currentIndexChanged.connect(
            self._refresh_charts
        )

        self._refresh_details()

    def _refresh_details(self, *_):

        mode = MatchMode(self.mode.currentData())

        original = self._original_snapshot

        if mode == original.filters.match_mode:

            self.snapshot = original

        else:

            self.snapshot = IntelligenceSnapshot(
                original.observations,
                replace(
                    original.filters,
                    match_mode=mode,
                ),
            )

        self.details = self.snapshot.combination_details(
            self.combination
        )

        detail = self.details
        filters = self.snapshot.filters
        summary = self.snapshot.summary

        scope = (
            f"{filters.month:02d}/{filters.day:02d}"
            if filters.month is not None
            and filters.day is not None
            else "Historical date selection"
        )

        sessions = (
            ", ".join(filters.sessions)
            if filters.sessions
            else "All sessions"
        )

        weighting = getattr(
            filters.weighting,
            "value",
            filters.weighting,
        )

        self.context_label.setText(
            f"Scope: {scope} | "
            f"Sessions: {sessions} | "
            f"Weighting: {weighting} | "
            f"Half-life: {filters.half_life_years:g} years | "
            f"Data: {summary.first_date or '—'} "
            f"through {summary.last_date or '—'}"
        )

        self.stat_labels["sample"].setText(
            f"{summary.drawing_count:,}"
        )

        self.stat_labels["exact"].setText(
            f"{detail.exact_frequency.count:,}"
        )

        self.stat_labels["box"].setText(
            f"{detail.box_frequency.count:,}"
        )

        self.stat_labels["frequency"].setText(
            f"{detail.frequency.share:.4%}"
        )

        self.stat_labels["frequency"].setToolTip(
            comparison_tooltip(detail.frequency)
        )

        self._refresh_charts()
        self._refresh_history()
        self._refresh_comparison_table()

    def _refresh_charts(self, *_):

        if self.details is None:
            return

        metric = self.metric_selector.currentData()

        detail = self.details

        self.timeline.set_data(
            detail.annual,
            metric,
        )

        self.permutations.set_data(
            detail.permutations,
            metric,
        )

        distribution_metric = (
            "weighted_count"
            if metric in ("weighted_count", "share")
            else "count"
        )

        self.sessions.set_data(
            detail.sessions,
            distribution_metric,
        )

        rate_metric = (
            "share"
            if metric in ("weighted_count", "share")
            else "raw_share"
        )

        self.session_rates.set_data(
            detail.sessions,
            rate_metric,
        )

    def _refresh_history(self):

        occurrences = self.details.occurrences

        self.history.setSortingEnabled(False)

        self.history.setRowCount(
            len(occurrences)
        )

        for index, row in enumerate(occurrences):

            items = (
                QTableWidgetItem(
                    row.draw_date.isoformat()
                ),
                QTableWidgetItem(
                    row.session.title()
                ),
                QTableWidgetItem(
                    row.combination
                ),
                NumericItem(
                    "—"
                    if row.fireball is None
                    else str(row.fireball),
                    -1
                    if row.fireball is None
                    else row.fireball,
                ),
                NumericItem(
                    f"{row.weight:.6f}",
                    row.weight,
                ),
            )

            for column, item in enumerate(items):

                self.history.setItem(
                    index,
                    column,
                    item,
                )

        self.history.setSortingEnabled(True)

        self.history.sortItems(
            0,
            Qt.SortOrder.DescendingOrder,
        )

        self.history_label.setText(
            f"{len(occurrences):,} matching drawings"
        )

    def _refresh_comparison_table(self):

        detail = self.details

        rows = [
            ("Exact", detail.exact_frequency),
            ("Box", detail.box_frequency),
        ]

        rows.extend(
            (f"Session: {row.label}", row)
            for row in detail.sessions
        )

        rows.extend(
            (f"Permutation: {row.label}", row)
            for row in detail.permutations
        )

        rows.extend(
            (f"Year: {row.label}", row)
            for row in detail.annual
        )

        table = self.comparison_table

        table.setSortingEnabled(False)
        table.setRowCount(len(rows))

        for index, (label, row) in enumerate(rows):

            items = (
                QTableWidgetItem(label),
                NumericItem(
                    str(row.count),
                    row.count,
                ),
                NumericItem(
                    str(row.denominator_count),
                    row.denominator_count,
                ),
                NumericItem(
                    f"{row.weighted_count:.6f}",
                    row.weighted_count,
                ),
                NumericItem(
                    f"{row.raw_share:.4%}",
                    row.raw_share,
                ),
                NumericItem(
                    f"{row.share:.4%}",
                    row.share,
                ),
            )

            for column, item in enumerate(items):

                item.setToolTip(
                    comparison_tooltip(row)
                )

                table.setItem(
                    index,
                    column,
                    item,
                )

        table.setSortingEnabled(True)


def open_combination_details(snapshot, combination, parent=None):
    """Open the native modal dialog using an existing snapshot."""

    dialog = CombinationDetailsDialog(
        snapshot,
        combination,
        parent,
    )

    return dialog.exec()
