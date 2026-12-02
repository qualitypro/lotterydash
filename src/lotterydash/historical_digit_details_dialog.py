"""Native read-only historical digit intelligence dialog."""

from PySide6.QtCore import Qt, QSize, QRectF, Signal

from PySide6.QtGui import (
    QColor,
    QPainter,
    QPen,
    QPalette,
)

from PySide6.QtWidgets import (
    QWidget,
    QDialog,
    QLabel,
    QComboBox,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QGroupBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
    QScrollArea,
    QToolTip,
)

from .historical_combination_details_dialog import (
    ComparisonChart,
    NumericItem,
    comparison_value,
    comparison_tooltip,
    format_value,
)


MEASURES = (
    ("Weighted share", "share"),
    ("Raw share", "raw_share"),
    ("Occurrence count", "count"),
    ("Weighted count", "weighted_count"),
)


class PositionHeatmapChart(QWidget):

    digitSelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._heatmap_data = None
        self._selected_digit = 0
        self._measure_key = "share"
        self._cell_regions = []

        self.setMouseTracking(True)
        self.setMinimumHeight(170)
        self.setAccessibleName(
            "Historical digit position heatmap"
        )

    def sizeHint(self):
        return QSize(640, 200)

    @property
    def heatmap_data(self):
        return self._heatmap_data

    @property
    def selected_digit(self):
        return self._selected_digit

    def set_data(self, heatmap, digit, measure_key):
        self._heatmap_data = heatmap
        self._selected_digit = digit
        self._measure_key = measure_key
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)

        try:
            if not painter.isActive():
                return

            painter.setRenderHint(
                QPainter.RenderHint.Antialiasing
            )

            palette = self.palette()

            base = palette.color(
                QPalette.ColorRole.Base
            )

            foreground = palette.color(
                QPalette.ColorRole.Text
            )

            accent = palette.color(
                QPalette.ColorRole.Highlight
            )

            painter.fillRect(self.rect(), base)

            self._cell_regions = []

            data = self._heatmap_data

            if data is None:
                return

            left = 70.0
            top = 28.0

            cell_width = max(
                1.0,
                (self.width() - left - 12) / 10,
            )

            cell_height = max(
                1.0,
                (self.height() - top - 30) / 3,
            )

            values = [
                comparison_value(
                    cell,
                    self._measure_key,
                )
                for row in data.cells
                for cell in row
            ]

            maximum = max(values, default=0.0)

            painter.setPen(foreground)

            for column, digit in enumerate(data.digits):

                rect = QRectF(
                    left + column * cell_width,
                    2,
                    cell_width,
                    24,
                )

                painter.drawText(
                    rect,
                    Qt.AlignmentFlag.AlignCenter,
                    str(digit),
                )

            for row_index, position in enumerate(
                data.positions
            ):

                y = top + row_index * cell_height

                painter.setPen(foreground)

                painter.drawText(
                    QRectF(3, y, left - 7, cell_height),
                    Qt.AlignmentFlag.AlignCenter,
                    f"Pos {position}",
                )

                for column, cell in enumerate(
                    data.cells[row_index]
                ):

                    digit = data.digits[column]

                    value = comparison_value(
                        cell,
                        self._measure_key,
                    )

                    ratio = (
                        value / maximum
                        if maximum > 0
                        else 0.0
                    )

                    blend = 0.12 + 0.78 * ratio

                    color = QColor(
                        round(
                            base.red() * (1 - blend)
                            + accent.red() * blend
                        ),
                        round(
                            base.green() * (1 - blend)
                            + accent.green() * blend
                        ),
                        round(
                            base.blue() * (1 - blend)
                            + accent.blue() * blend
                        ),
                    )

                    rect = QRectF(
                        left + column * cell_width + 2,
                        y + 2,
                        max(1, cell_width - 4),
                        max(1, cell_height - 4),
                    )

                    painter.setBrush(color)

                    if digit == self._selected_digit:
                        painter.setPen(
                            QPen(QColor("#d5a13a"), 2)
                        )
                    else:
                        painter.setPen(
                            Qt.PenStyle.NoPen
                        )

                    painter.drawRoundedRect(
                        rect, 4, 4
                    )

                    luminance = (
                        0.299 * color.red()
                        + 0.587 * color.green()
                        + 0.114 * color.blue()
                    )

                    painter.setPen(
                        QColor("#17202a")
                        if luminance > 150
                        else QColor("#ffffff")
                    )

                    painter.drawText(
                        rect,
                        Qt.AlignmentFlag.AlignCenter,
                        format_value(
                            value,
                            self._measure_key,
                        ),
                    )

                    self._cell_regions.append(
                        (rect, digit, position, cell)
                    )

            painter.setPen(foreground)

            painter.drawText(
                QRectF(
                    4,
                    self.height() - 24,
                    self.width() - 8,
                    20,
                ),
                Qt.AlignmentFlag.AlignCenter,
                "All positions | "
                "Each row has its own denominator",
            )

        finally:
            painter.end()

    def mouseMoveEvent(self, event):

        for rect, digit, position, cell in (
            self._cell_regions
        ):

            if rect.contains(event.position()):

                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    f"Digit {digit}, position {position}\n"
                    + comparison_tooltip(cell),
                    self,
                )

                return

        QToolTip.hideText()

    def mousePressEvent(self, event):

        if event.button() != Qt.MouseButton.LeftButton:
            return

        for rect, digit, _, _ in self._cell_regions:

            if rect.contains(event.position()):
                self.digitSelected.emit(digit)
                return


class DigitRankingChart(QWidget):

    digitSelected = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._ranking_rows = ()
        self._measure_key = "share"
        self._selected_digit = 0
        self._bar_regions = []

        self.setMinimumHeight(290)
        self.setMouseTracking(True)
        self.setAccessibleName(
            "Ranked historical digit frequencies"
        )

    def sizeHint(self):
        return QSize(440, 320)

    @property
    def ranking_rows(self):
        return self._ranking_rows

    def set_data(self, rows, digit, measure_key):

        self._ranking_rows = tuple(
            sorted(
                rows,
                key=lambda row: (
                    -comparison_value(row, measure_key),
                    -row.count,
                    int(row.label),
                ),
            )
        )

        self._selected_digit = digit
        self._measure_key = measure_key

        self.update()

    def paintEvent(self, event):

        painter = QPainter(self)

        try:
            if not painter.isActive():
                return

            painter.setRenderHint(
                QPainter.RenderHint.Antialiasing
            )

            palette = self.palette()

            base = palette.color(
                QPalette.ColorRole.Base
            )

            foreground = palette.color(
                QPalette.ColorRole.Text
            )

            accent = palette.color(
                QPalette.ColorRole.Highlight
            )

            painter.fillRect(self.rect(), base)

            self._bar_regions = []

            rows = self._ranking_rows

            if not rows:
                return

            maximum = max(
                (
                    comparison_value(
                        row,
                        self._measure_key,
                    )
                    for row in rows
                ),
                default=0.0,
            )

            row_height = max(
                1.0,
                (self.height() - 12) / len(rows),
            )

            available = max(
                1.0,
                self.width() - 122,
            )

            for index, row in enumerate(rows):

                y = 6 + index * row_height

                value = comparison_value(
                    row,
                    self._measure_key,
                )

                ratio = (
                    value / maximum
                    if maximum > 0
                    else 0.0
                )

                selected = (
                    int(row.label)
                    == self._selected_digit
                )

                painter.setPen(foreground)

                painter.drawText(
                    QRectF(3, y, 26, row_height),
                    Qt.AlignmentFlag.AlignCenter,
                    row.label,
                )

                color = QColor(accent)

                color.setAlpha(
                    255 if selected else 135
                )

                painter.setBrush(color)
                painter.setPen(Qt.PenStyle.NoPen)

                if value > 0:

                    painter.drawRoundedRect(
                        QRectF(
                            34,
                            y + 4,
                            available * ratio,
                            max(1, row_height - 8),
                        ),
                        3,
                        3,
                    )

                else:

                    painter.setPen(foreground)

                    painter.drawLine(
                        34,
                        round(y + 5),
                        34,
                        round(y + row_height - 5),
                    )

                painter.setPen(foreground)

                painter.drawText(
                    QRectF(
                        self.width() - 82,
                        y,
                        78,
                        row_height,
                    ),
                    Qt.AlignmentFlag.AlignVCenter
                    | Qt.AlignmentFlag.AlignRight,
                    format_value(
                        value,
                        self._measure_key,
                    ),
                )

                self._bar_regions.append(
                    (
                        QRectF(
                            0,
                            y,
                            self.width(),
                            row_height,
                        ),
                        row,
                    )
                )

        finally:
            painter.end()

    def mouseMoveEvent(self, event):

        for rect, row in self._bar_regions:

            if rect.contains(event.position()):

                QToolTip.showText(
                    event.globalPosition().toPoint(),
                    comparison_tooltip(row),
                    self,
                )

                return

        QToolTip.hideText()

    def mousePressEvent(self, event):

        if event.button() != Qt.MouseButton.LeftButton:
            return

        for rect, row in self._bar_regions:

            if rect.contains(event.position()):

                self.digitSelected.emit(
                    int(row.label)
                )

                return


def _group(title, widget):

    group = QGroupBox(title)

    layout = QVBoxLayout(group)

    layout.addWidget(widget)

    return group


def _table(headers):

    table = QTableWidget(0, len(headers))

    table.setHorizontalHeaderLabels(headers)

    table.setAlternatingRowColors(True)

    table.setEditTriggers(
        QAbstractItemView.EditTrigger.NoEditTriggers
    )

    table.setSelectionBehavior(
        QAbstractItemView.SelectionBehavior.SelectRows
    )

    table.verticalHeader().setVisible(False)

    table.horizontalHeader().setSectionResizeMode(
        QHeaderView.ResizeMode.ResizeToContents
    )

    table.horizontalHeader().setStretchLastSection(
        True
    )

    return table


class DigitDetailsDialog(QDialog):

    def __init__(self, snapshot, digit, parent=None):

        super().__init__(parent)

        self.snapshot = snapshot

        self.details = snapshot.digit_details(digit)

        self._ranking_data = tuple(
            snapshot.digit_details(value).frequency
            for value in range(10)
        )

        self._heatmap_data = (
            snapshot.position_heatmap()
        )

        self.setObjectName(
            "historicalDigitDetailsDialog"
        )

        self.setWindowTitle(
            "LotteryDash — Historical Digit Intelligence"
        )

        self.resize(1080, 820)
        self.setMinimumSize(680, 520)

        root = QVBoxLayout(self)

        heading = QLabel(
            "Historical Digit Intelligence"
        )

        font = heading.font()
        font.setPointSize(font.pointSize() + 5)
        font.setBold(True)
        heading.setFont(font)

        root.addWidget(heading)

        controls = QHBoxLayout()

        controls.addWidget(QLabel("Digit:"))

        self.digit_selector = QComboBox()

        for value in range(10):
            self.digit_selector.addItem(
                str(value),
                value,
            )

        self.digit_selector.setCurrentIndex(
            int(digit)
        )

        controls.addWidget(self.digit_selector)

        controls.addSpacing(12)

        controls.addWidget(QLabel("Measure:"))

        self.measure_selector = QComboBox()

        for label, key in MEASURES:
            self.measure_selector.addItem(
                label,
                key,
            )

        controls.addWidget(self.measure_selector)

        controls.addStretch()

        root.addLayout(controls)

        self.sample_label = QLabel()
        self.sample_label.setWordWrap(True)

        root.addWidget(self.sample_label)

        summary = QGridLayout()

        self.stat_labels = {}

        for index, (key, title) in enumerate((
            ("digit", "Selected digit"),
            ("count", "Digit occurrences"),
            ("drawings", "Matching drawings"),
            ("weighted_count", "Weighted count"),
            ("share", "Weighted share"),
            ("raw_share", "Raw share"),
        )):

            value_label = QLabel("—")

            value_font = value_label.font()

            value_font.setBold(True)

            value_font.setPointSize(
                value_font.pointSize() + 3
            )

            value_label.setFont(value_font)

            value_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            self.stat_labels[key] = value_label

            summary.addWidget(
                _group(title, value_label),
                index // 3,
                index % 3,
            )

        root.addLayout(summary)

        self.tabs = QTabWidget()

        overview = QWidget()

        overview_layout = QVBoxLayout(overview)

        self.heatmap_chart = PositionHeatmapChart()

        overview_layout.addWidget(
            _group(
                "Position frequency heatmap",
                self.heatmap_chart,
            )
        )

        self.ranking_chart = DigitRankingChart()

        self.position_chart = ComparisonChart("bar")
        self.session_chart = ComparisonChart("bar")

        comparison_layout = QHBoxLayout()

        comparison_layout.addWidget(
            _group(
                "Historical digit ranking",
                self.ranking_chart,
            ),
            1,
        )

        side = QVBoxLayout()

        side.addWidget(
            _group(
                "Selected digit by position",
                self.position_chart,
            )
        )

        side.addWidget(
            _group(
                "Selected digit by draw session",
                self.session_chart,
            )
        )

        comparison_layout.addLayout(side, 1)

        overview_layout.addLayout(comparison_layout)

        self.annual_chart = ComparisonChart("line")

        overview_layout.addWidget(
            _group(
                "Annual historical frequency",
                self.annual_chart,
            )
        )

        overview_layout.addStretch()

        scroll = QScrollArea()

        scroll.setWidgetResizable(True)

        scroll.setWidget(overview)

        self.tabs.addTab(scroll, "Overview")

        history_page = QWidget()

        history_layout = QVBoxLayout(history_page)

        self.history_label = QLabel()

        history_layout.addWidget(self.history_label)

        self.history_table = _table((
            "Date",
            "Session",
            "Combination",
            "Fireball",
            "Matching positions",
            "Occurrences",
            "Drawing weight",
        ))

        history_layout.addWidget(self.history_table)

        self.tabs.addTab(
            history_page,
            "Occurrence history",
        )

        self.statistics_table = _table((
            "Category",
            "Label",
            "Count",
            "Weighted count",
            "Sample size",
            "Sample weight",
            "Raw share",
            "Weighted share",
        ))

        self.tabs.addTab(
            self.statistics_table,
            "Detailed statistics",
        )

        root.addWidget(self.tabs, 1)

        disclaimer = QLabel(
            "Historical frequencies are descriptive, "
            "not predictions of future lottery results."
        )

        disclaimer.setWordWrap(True)

        root.addWidget(disclaimer)

        footer = QHBoxLayout()

        footer.addStretch()

        close_button = QPushButton("Close")

        close_button.clicked.connect(self.accept)

        footer.addWidget(close_button)

        root.addLayout(footer)

        self.digit_selector.currentIndexChanged.connect(
            self._refresh_digit
        )

        self.measure_selector.currentIndexChanged.connect(
            self._refresh_charts
        )

        self.heatmap_chart.digitSelected.connect(
            self.select_digit
        )

        self.ranking_chart.digitSelected.connect(
            self.select_digit
        )

        self._refresh_digit()

    @property
    def selected_digit(self):

        return self.digit_selector.currentData()

    @property
    def selected_measure(self):

        return self.measure_selector.currentData()

    def select_digit(self, digit):

        if type(digit) is not int or not 0 <= digit <= 9:
            raise ValueError("Digit must be 0–9")

        self.digit_selector.setCurrentIndex(digit)

    def _refresh_digit(self, *_):

        self.details = self.snapshot.digit_details(
            self.selected_digit
        )

        detail = self.details
        frequency = detail.frequency
        summary = self.snapshot.summary
        filters = self.snapshot.filters

        positions = ", ".join(
            str(value)
            for value in filters.positions
        )

        sessions = ", ".join(filters.sessions)

        weighting = filters.weighting.value

        if weighting == "recency":
            weighting += (
                f" ({filters.half_life_years:g}-year half-life)"
            )

        if summary.drawing_count == 0:

            prefix = "No matching historical drawings"

        else:

            prefix = (
                f"{summary.drawing_count:,} drawings | "
                f"{summary.digit_count:,} digit observations"
            )

        self.sample_label.setText(
            f"{prefix}\n"
            f"Positions: {positions} | "
            f"Sessions: {sessions} | "
            f"Weighting: {weighting}"
        )

        values = {
            "digit": str(detail.digit),
            "count": f"{frequency.count:,}",
            "drawings": f"{len(detail.occurrences):,}",
            "weighted_count":
                f"{frequency.weighted_count:,.3f}",
            "share": f"{frequency.share:.2%}",
            "raw_share": f"{frequency.raw_share:.2%}",
        }

        for key, value in values.items():

            self.stat_labels[key].setText(value)

        self._refresh_charts()
        self._refresh_history()
        self._refresh_statistics()

    def _refresh_charts(self, *_):

        detail = self.details

        measure_key = self.selected_measure

        self.heatmap_chart.set_data(
            self._heatmap_data,
            detail.digit,
            measure_key,
        )

        self.ranking_chart.set_data(
            self._ranking_data,
            detail.digit,
            measure_key,
        )

        self.position_chart.set_data(
            detail.positions,
            measure_key,
        )

        self.session_chart.set_data(
            detail.sessions,
            measure_key,
        )

        self.annual_chart.set_data(
            detail.annual,
            measure_key,
        )

    def _refresh_history(self):

        table = self.history_table

        rows = self.details.occurrences

        table.setSortingEnabled(False)

        table.setUpdatesEnabled(False)

        try:

            table.setRowCount(len(rows))

            for index, row in enumerate(rows):

                values = (
                    QTableWidgetItem(
                        row.draw_date.isoformat()
                    ),
                    QTableWidgetItem(
                        row.session.title()
                    ),
                    QTableWidgetItem(
                        row.combination
                    ),
                    QTableWidgetItem(
                        "—"
                        if row.fireball is None
                        else str(row.fireball)
                    ),
                    QTableWidgetItem(
                        ", ".join(
                            map(
                                str,
                                row.matching_positions,
                            )
                        )
                    ),
                    NumericItem(
                        str(len(row.matching_positions)),
                        len(row.matching_positions),
                    ),
                    NumericItem(
                        f"{row.weight:.6f}",
                        row.weight,
                    ),
                )

                for column, item in enumerate(values):

                    table.setItem(
                        index,
                        column,
                        item,
                    )

        finally:

            table.setUpdatesEnabled(True)
            table.setSortingEnabled(True)

        self.history_label.setText(
            f"{len(rows):,} matching drawings | "
            f"{self.details.frequency.count:,} "
            "digit occurrences"
        )

    def _refresh_statistics(self):

        table = self.statistics_table

        detail = self.details

        rows = [("Overall", detail.frequency)]

        for category, comparisons in (
            ("Position", detail.positions),
            ("Session", detail.sessions),
            ("Year", detail.annual),
            ("Digit ranking", self._ranking_data),
        ):

            rows.extend(
                (category, row)
                for row in comparisons
            )

        table.setSortingEnabled(False)

        table.setRowCount(len(rows))

        for index, (category, row) in enumerate(rows):

            items = (
                QTableWidgetItem(category),
                QTableWidgetItem(row.label),
                NumericItem(
                    f"{row.count:,}",
                    row.count,
                ),
                NumericItem(
                    f"{row.weighted_count:,.4f}",
                    row.weighted_count,
                ),
                NumericItem(
                    f"{row.denominator_count:,}",
                    row.denominator_count,
                ),
                NumericItem(
                    f"{row.denominator_weight:,.4f}",
                    row.denominator_weight,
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

                table.setItem(
                    index,
                    column,
                    item,
                )

        table.setSortingEnabled(True)


def open_digit_details(snapshot, digit, parent=None):

    dialog = DigitDetailsDialog(
        snapshot,
        digit,
        parent,
    )

    return dialog.exec()
