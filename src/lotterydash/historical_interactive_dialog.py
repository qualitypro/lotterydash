"""Interactive historical analysis for an originating Pick 3 panel.

Snapshot loading is delegated to an injected read-only provider.
Historical statistics are descriptive, not predictive.
"""

from calendar import month_name, monthrange
from dataclasses import replace

from PySide6.QtCore import QDate, QObject, QRunnable, QThreadPool, QTimer, Signal, Slot
from .reactive_requests import LatestRequest

from PySide6.QtWidgets import (
    QComboBox,
    QCalendarWidget,
    QToolButton,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QPushButton,
)

from .historical_intelligence import (
    IntelligenceFilter,
    MatchMode,
    WeightingMode,
)

from .historical_intelligence_details import (
    IntelligenceSnapshot,
)

from .historical_intelligence_dialog import (
    HistoricalIntelligenceDialog,
)

from .historical_combination_details_dialog import (
    CombinationDetailsDialog,
)

from .historical_digit_details_dialog import (
    DigitDetailsDialog,
)


class _ResearchSignals(QObject):
    completed = Signal(object, object, object)


class _ResearchJob(QRunnable):
    def __init__(self, token, provider):
        super().__init__()
        self.token = token
        self.provider = provider
        self.signals = _ResearchSignals()

    def run(self):
        try:
            snapshot = self.provider(self.token.key)
            if not isinstance(snapshot, IntelligenceSnapshot) or snapshot.filters != self.token.key:
                raise ValueError("Provider returned an invalid historical snapshot")
        except Exception as error:
            self.signals.completed.emit(self.token, None, str(error))
        else:
            self.signals.completed.emit(self.token, snapshot, None)


class InteractiveHistoricalIntelligenceDialog(
    HistoricalIntelligenceDialog
):
    """Extend the accepted modal without modifying its source."""

    def __init__(
        self,
        editor,
        panel,
        filters,
        snapshot_provider,
        parent=None,
        *,
        confirm=None,
    ):
        if not isinstance(filters, IntelligenceFilter):
            raise TypeError("Expected IntelligenceFilter")

        if not callable(snapshot_provider):
            raise TypeError("Expected callable snapshot provider")

        self.snapshot_provider = snapshot_provider
        self.initial_filters = filters
        self._loading = False

        snapshot = IntelligenceSnapshot((), filters)

        super().__init__(
            editor,
            panel,
            snapshot,
            parent,
            confirm=confirm,
        )

        self.setObjectName(
            "interactiveHistoricalIntelligenceDialog"
        )

        self.resize(1050, 900)

        self.filter_group = QGroupBox("Explore past drawings")
        grid = QGridLayout(self.filter_group)

        self.month = QComboBox()
        self.month.addItem("All months", None)

        for value in range(1, 13):
            self.month.addItem(month_name[value], value)

        self.day = QComboBox()

        self.session = QComboBox()

        self.session.addItem(
            "All sessions", ("midday", "evening")
        )
        self.session.addItem("Midday", ("midday",))
        self.session.addItem("Evening", ("evening",))

        self.weighting = QComboBox()

        self.weighting.addItem(
            "Recency weighted", WeightingMode.RECENCY
        )
        self.weighting.addItem(
            "Unweighted", WeightingMode.UNWEIGHTED
        )

        self.half_life = QDoubleSpinBox()
        self.half_life.setRange(0.1, 100.0)
        self.half_life.setDecimals(1)
        self.half_life.setSingleStep(1.0)
        self.half_life.setSuffix(" years")

        self.position = QComboBox()

        for label, positions in (
            ("All positions", (1, 2, 3)),
            ("First digit", (1,)),
            ("Second digit", (2,)),
            ("Third digit", (3,)),
            ("First and second", (1, 2)),
            ("First and third", (1, 3)),
            ("Second and third", (2, 3)),
        ):
            self.position.addItem(label, positions)

        self.match_mode = QComboBox()

        self.match_mode.addItem(
            "Exact order", MatchMode.EXACT
        )
        self.match_mode.addItem(
            "Any order (Box)", MatchMode.BOX
        )

        controls = (
            ("Month", self.month),
            ("Day", self.day),
            ("Drawing session", self.session),
            ("Weighting", self.weighting),
            ("Weight half-life", self.half_life),
            ("Digit positions", self.position),
            ("Combination matching", self.match_mode),
        )

        for index, (label, widget) in enumerate(controls):
            row = index // 3
            column = (index % 3) * 2

            grid.addWidget(QLabel(label), row, column)
            grid.addWidget(widget, row, column + 1)

        self.apply_button = QPushButton("Apply filters")
        self.reset_button = QPushButton("Reset filters")

        for button in (
            self.apply_button,
            self.reset_button,
        ):
            button.setAutoDefault(False)
            button.setDefault(False)

        grid.addWidget(self.reset_button, 2, 4)
        grid.addWidget(self.apply_button, 2, 5)

        self.filter_feedback = QLabel()
        self.filter_feedback.setWordWrap(True)

        grid.addWidget(self.filter_feedback, 3, 0, 1, 6)

        self.calendar = QCalendarWidget()
        self.calendar.setGridVisible(False)
        self.calendar.setToolTip("Choose a month and day. The calendar year does not restrict historical results.")
        self.calendar.setSelectedDate(QDate(2000, filters.month or filters.as_of.month, min(filters.day or 1, monthrange(2000, filters.month or filters.as_of.month)[1])))
        self.calendar.hide()
        calendar_button = QPushButton("Choose month and day from calendar")
        calendar_button.setCheckable(True)
        calendar_button.toggled.connect(self.calendar.setVisible)
        grid.addWidget(calendar_button, 4, 0, 1, 6)
        grid.addWidget(self.calendar, 5, 0, 1, 6)
        self.calendar.clicked.connect(self._calendar_selected)
        self.calendar.clicked.connect(lambda *_: calendar_button.setChecked(False))
        filter_toggle = QToolButton()
        filter_toggle.setText("Show research filters")
        filter_toggle.setCheckable(True)
        filter_toggle.toggled.connect(self.filter_group.setVisible)
        filter_toggle.toggled.connect(lambda checked: filter_toggle.setText("Hide research filters" if checked else "Show research filters"))
        self.layout().insertWidget(1, filter_toggle)
        self.layout().insertWidget(2, self.filter_group)
        self.filter_group.hide()

        self._populate_controls(filters)

        self.month.currentIndexChanged.connect(
            self._month_changed
        )

        self.weighting.currentIndexChanged.connect(
            self._weighting_changed
        )

        for widget in (
            self.month,
            self.day,
            self.session,
            self.weighting,
            self.position,
            self.match_mode,
        ):
            widget.currentIndexChanged.connect(
                self._mark_pending
            )

        self.half_life.valueChanged.connect(
            self._mark_pending
        )

        self.apply_button.clicked.connect(
            self.apply_filters
        )

        self.reset_button.clicked.connect(
            self.reset_filters
        )

        self.combinationInspectionRequested.connect(
            self.open_combination_inspection
        )

        self.digitInspectionRequested.connect(
            self.open_digit_inspection
        )

        self._requests = LatestRequest()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(180)
        self._refresh_timer.timeout.connect(self.apply_filters)
        self.finished.connect(self._stop_refresh)
        self.apply_button.setText("Retry refresh")
        self._jobs = {}
        self._initial_load = True
        self._set_research_ready(False)
        self.status_label.setText("Loading historical drawings…")
        self.filter_feedback.setText("Loading historical drawings…")
        self._refresh_timer.start()

        from .historical_action_visibility import (
            install_visible_actions,
        )
        install_visible_actions(self)

    def _calendar_selected(self, selected):
        self._loading = True
        try:
            self._select(self.month, selected.month())
            self._populate_days(selected.day())
        finally:
            self._loading = False
        self._mark_pending()

    def _load_snapshot(self, filters):
        snapshot = self.snapshot_provider(filters)

        if not isinstance(snapshot, IntelligenceSnapshot):
            raise TypeError(
                "Provider must return IntelligenceSnapshot"
            )

        if snapshot.filters != filters:
            raise ValueError(
                "Provider returned mismatched filters"
            )

        return snapshot

    @staticmethod
    def _select(widget, value):
        for index in range(widget.count()):
            candidate = widget.itemData(index)

            if isinstance(value, tuple):
                if tuple(candidate) == value:
                    widget.setCurrentIndex(index)
                    return
            elif candidate == value:
                widget.setCurrentIndex(index)
                return

        raise ValueError(f"Unsupported filter value: {value}")

    def _populate_days(self, selected=None):
        month = self.month.currentData()

        maximum = (
            monthrange(2000, month)[1]
            if month is not None
            else 31
        )

        previous = self.day.blockSignals(True)

        try:
            self.day.clear()
            self.day.addItem("All days", None)

            for value in range(1, maximum + 1):
                self.day.addItem(str(value), value)

            if selected is not None:
                selected = min(selected, maximum)

            self._select(self.day, selected)

        finally:
            self.day.blockSignals(previous)

    def _populate_controls(self, filters):
        self._loading = True

        try:
            self._select(self.month, filters.month)
            self._populate_days(filters.day)

            self._select(
                self.session,
                tuple(sorted(filters.sessions, reverse=True)),
            )

            self._select(
                self.weighting, filters.weighting
            )

            self.half_life.setValue(
                filters.half_life_years
            )

            self._select(
                self.position,
                tuple(sorted(filters.positions)),
            )

            self._select(
                self.match_mode,
                filters.match_mode,
            )

            self._weighting_changed()

        finally:
            self._loading = False

    def _month_changed(self, *_):
        if self._loading:
            return

        self._populate_days(
            self.day.currentData()
        )

        self._mark_pending()

    def _weighting_changed(self, *_):
        self.half_life.setEnabled(
            self.weighting.currentData()
            == WeightingMode.RECENCY
        )

    def selected_filters(self):
        return replace(
            self.initial_filters,
            month=self.month.currentData(),
            day=self.day.currentData(),
            sessions=tuple(self.session.currentData()),
            weighting=WeightingMode(
                self.weighting.currentData()
            ),
            half_life_years=self.half_life.value(),
            positions=tuple(self.position.currentData()),
            match_mode=MatchMode(
                self.match_mode.currentData()
            ),
        )

    def _set_research_ready(self, ready):
        for widget in (self.combination_action, self.digit_action,
                       self.combination_chart, self.digit_chart):
            widget.setEnabled(ready)

    def _mark_pending(self, *_):
        if self._loading or self._requests.closed:
            return
        self._requests.invalidate()
        self._refresh_timer.stop()
        pending = self._initial_load or self.selected_filters() != self.snapshot.filters
        self._set_research_ready(not pending)
        if not pending:
            self.combination_action.refresh()
            self.digit_action.refresh()
        self.status_label.setText("Updating historical research…" if pending else "Historical research ready.")
        self.apply_button.hide()
        self.filter_feedback.setText(
            "Updating historical research…" if pending
            else "Historical filters are current."
        )
        if pending:
            self._refresh_timer.start()

    def apply_filters(self, *_):
        if self._loading or self._requests.closed:
            return False
        self._refresh_timer.stop()
        requested = self.selected_filters()
        if not self._initial_load and requested == self.snapshot.filters:
            self._mark_pending()
            return True
        token = self._requests.begin(requested)
        self._set_research_ready(False)
        self.apply_button.hide()
        self.filter_feedback.setText("Updating historical research…")
        job = _ResearchJob(token, self.snapshot_provider)
        self._jobs[token.generation] = job
        job.signals.completed.connect(self._research_completed)
        QThreadPool.globalInstance().start(job)
        return True

    @Slot(object, object, object)
    def _research_completed(self, token, snapshot, error):
        self._jobs.pop(token.generation, None)
        if not self._requests.finish(token):
            return
        if token.key != self.selected_filters():
            return
        if error is not None:
            import logging
            logging.getLogger(__name__).error("Historical query failed: %s", error)
            self.status_label.setText(f"Historical data unavailable: {error}")
            self.filter_feedback.setText("Unable to refresh historical data. Please retry.")
            self.apply_button.setEnabled(True)
            self.apply_button.show()
            self.filter_group.show()
            return
        self._initial_load = False
        self.set_snapshot(snapshot)
        self._mark_pending()

    def _stop_refresh(self, *_):
        self._refresh_timer.stop()
        self._requests.close()

    def reset_filters(self, *_):
        self._populate_controls(self.initial_filters)
        self._mark_pending()
        return True

    def create_combination_inspection(self, combination):
        if self.selected_filters() != self.snapshot.filters:
            return None

        if combination not in {
            bubble.label
            for bubble in self.combination_chart.bubbles
        }:
            return None

        return CombinationDetailsDialog(
            self.snapshot,
            combination,
            self,
        )

    def create_digit_inspection(self, digit):
        if self.selected_filters() != self.snapshot.filters:
            return None

        if type(digit) is not int or not 0 <= digit <= 9:
            return None

        if not self.snapshot.summary.drawing_count:
            return None

        return DigitDetailsDialog(
            self.snapshot,
            digit,
            self,
        )

    def open_combination_inspection(self, combination):
        dialog = self.create_combination_inspection(
            combination
        )

        if dialog is not None:
            try:
                return dialog.exec()
            finally:
                dialog.deleteLater()

    def open_digit_inspection(self, digit):
        dialog = self.create_digit_inspection(digit)

        if dialog is not None:
            try:
                return dialog.exec()
            finally:
                dialog.deleteLater()
