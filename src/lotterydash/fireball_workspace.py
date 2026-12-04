"""Independent Fireball research workspace; no wager changes."""
from datetime import date
from collections import Counter
from itertools import groupby
from PySide6.QtCore import Qt, QTimer, QRunnable, QThreadPool, QObject, Signal, QSettings
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton, QTableWidget, QTableWidgetItem, QSpinBox, QDoubleSpinBox
from .fireball_intelligence import FireballRepository, summarize, calendar_distance
from .magic_ticket_settings import load_settings

class NumericItem(QTableWidgetItem):
    def __init__(self, text, value):
        super().__init__(text)
        self.setData(Qt.ItemDataRole.UserRole, value)

    def __lt__(self, other):
        return self.data(Qt.ItemDataRole.UserRole) < other.data(Qt.ItemDataRole.UserRole)


def populate_fireball_table(table, stats, count):
    header = table.horizontalHeader()
    column, order = header.sortIndicatorSection(), header.sortIndicatorOrder()
    table.setSortingEnabled(False)
    try:
        table.clearContents()
        for row, (i, n, weight, share) in enumerate(stats):
            for col, (label, value) in enumerate((
                (str(i), i), (str(n), n), (f"{weight:.4f}", weight),
                (f"{share:.2%}" if count else "—", share),
            )):
                table.setItem(row, col, NumericItem(label, value))
    finally:
        header.setSortIndicator(column, order)
        table.setSortingEnabled(True)


def with_previous_occurrences(records):
    """Count matching digits on strictly earlier dates in the filtered sample."""
    counts = Counter()
    for _, group in groupby(sorted(records, key=lambda r: r[0]), key=lambda r: r[0]):
        same_day = tuple(group)
        for record in same_day:
            yield (*record, counts[record[2]])
        counts.update(record[2] for record in same_day)


def populate_history(table, records):
    header = table.horizontalHeader()
    column, order = header.sortIndicatorSection(), header.sortIndicatorOrder()
    table.setSortingEnabled(False)
    try:
        table.clearContents()
        table.setRowCount(len(records))
        for row, (day, session, digit, distance, weight, previous) in enumerate(records):
            for col, (label, value) in enumerate((
                (day.isoformat(), day.toordinal()), (session.title(), session),
                (str(digit), digit), (str(distance), distance),
                (f"{weight:.6f}", weight), (str(previous), previous),
            )):
                table.setItem(row, col, NumericItem(label, value))
    finally:
        header.setSortIndicator(column, order)
        table.setSortingEnabled(True)


class Signals(QObject):
    done = Signal(int, object, object)

class Job(QRunnable):
    def __init__(self, token, target, session, options):
        super().__init__()
        self.token, self.target, self.session, self.options = token, target, session, options
        self.signals = Signals()
    def run(self):
        try:
            cutoff = min(date.today(), date.fromisoformat(self.options["end"])) if self.options["end"] else date.today()
            rows, conflicts = FireballRepository().load(self.target, self.session, date.fromisoformat(self.options["start"]), cutoff, radius=self.options["fireball_radius"])
            result = (summarize(rows, cutoff, self.options["half_life"], target=self.target, proximity_half_life=self.options["fireball_proximity"]), len(rows), conflicts)
            records = tuple(
                (day, session, digit, calendar_distance(day, self.target),
                 summarize(((day, session, digit),), cutoff, self.options["half_life"],
                           target=self.target, proximity_half_life=self.options["fireball_proximity"])[digit][2])
                for day, session, digit in rows
            )
            self.signals.done.emit(self.token, (*result, tuple(with_previous_occurrences(records))), None)
        except Exception as exc:
            self.signals.done.emit(self.token, None, str(exc))

def install_fireball_workspace(window):
    pane = QWidget(window.tabs)
    layout = QVBoxLayout(pane)
    layout.addWidget(QLabel("Fireball Intelligence — shared by Pick 2, Pick 3, Pick 4 and Pick 5"))
    info = QLabel("One Fireball digit per drawing session. A Fireball replaces one winning-number position at a time; it is not a player-selected digit. Historical frequencies are descriptive. Fireball weights are independent of winning-number weights. Adjust the Fireball-specific settings below.")
    info.setWordWrap(True)
    layout.addWidget(info)
    controls = QHBoxLayout()
    target_label = QLabel()
    controls.addWidget(target_label)
    session = QComboBox()
    for label, value in (("Both sessions","both"),("Midday","midday"),("Evening","evening")):
        session.addItem(label,value)
    controls.addWidget(session)
    refresh = QPushButton("Refresh")
    controls.addWidget(refresh)
    layout.addLayout(controls)
    weights = QHBoxLayout()
    settings = QSettings("LotteryDash", "LotteryDash")
    radius = QSpinBox()
    radius.setRange(0, 183)
    radius.setValue(settings.value("fireball/radius", 30, type=int))
    proximity = QDoubleSpinBox()
    proximity.setRange(0.5, 183)
    proximity.setValue(settings.value("fireball/proximity", 7.0, type=float))
    recency = QDoubleSpinBox()
    recency.setRange(0.1, 100)
    recency.setValue(settings.value("fireball/recency", 10.0, type=float))
    for label, control in (("Calendar window ± days", radius), ("Calendar half-life (days)", proximity), ("Recency half-life (years)", recency)):
        weights.addWidget(QLabel(label))
        weights.addWidget(control)
    layout.addLayout(weights)
    status = QLabel()
    status.setWordWrap(True)
    layout.addWidget(status)
    table = QTableWidget(10,4)
    table.setHorizontalHeaderLabels(["Digit","Occurrences","Weighted count","Weighted share"])
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
    table.setSortingEnabled(True)
    table.horizontalHeader().setSectionsClickable(True)
    table.horizontalHeader().setSortIndicatorShown(True)
    layout.addWidget(table, 1)
    layout.addWidget(QLabel("Historical Fireball drawing records"))
    history = QTableWidget(0, 6)
    history.setHorizontalHeaderLabels(["Drawing date", "Session", "Fireball", "Calendar distance (days)", "Historical weight", "Previous occurrences"])
    history.horizontalHeaderItem(5).setToolTip(
        "Occurrences of this Fireball digit on strictly earlier drawing dates "
        "within the current calendar window, historical range and session filters."
    )
    history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    history.horizontalHeader().setSortIndicator(4, Qt.SortOrder.DescendingOrder)
    history.setSortingEnabled(True)
    history.horizontalHeader().setSectionsClickable(True)
    history.horizontalHeader().setSortIndicatorShown(True)
    history.horizontalHeader().setStretchLastSection(True)
    layout.addWidget(history, 2)
    target = getattr(window.panel_editor, "magic_ticket_target_date", None)
    state = {"token":0, "jobs":{}}
    timer = QTimer(pane)
    timer.setSingleShot(True)
    timer.setInterval(200)
    def selected_date():
        return target.date().toPython() if target is not None else date.today()
    def schedule(*args):
        state["token"] += 1
        table.clearContents()
        history.setRowCount(0)
        target_label.setText("Target: " + selected_date().isoformat())
        status.setText("Waiting for historical results…")
        if window.tabs.currentWidget() is pane:
            timer.start()
    def completed(token, result, error):
        state["jobs"].pop(token,None)
        if token != state["token"]:
            return
        if error:
            status.setText("Fireball data unavailable: " + error)
            return
        stats, count, conflicts, records = result
        populate_fireball_table(table, stats, count)
        populate_history(history, records)
        status.setText(f"{count} recorded sessions; {conflicts} conflicting sessions excluded." if count else f"No matching Fireball results; {conflicts} conflicts excluded.")
    def run():
        token = state["token"]
        options = dict(load_settings())
        options.update(half_life=recency.value(), fireball_radius=radius.value(), fireball_proximity=proximity.value())
        job = Job(token, selected_date(), session.currentData(), options)
        state["jobs"][token] = job
        job.signals.done.connect(completed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(job)
    timer.timeout.connect(run)
    session.currentIndexChanged.connect(schedule)
    refresh.clicked.connect(schedule)
    for key, control in (("radius", radius), ("proximity", proximity), ("recency", recency)):
        control.valueChanged.connect(lambda value, k=key: settings.setValue("fireball/"+k, value))
        control.valueChanged.connect(schedule)
    if target is not None:
        target.dateChanged.connect(schedule)
    window.tabs.addTab(pane,"Fireball")
    window.tabs.currentChanged.connect(lambda _: schedule() if window.tabs.currentWidget() is pane else None)
    schedule()
    return pane
