"""Independent Fireball research workspace; no wager changes."""
from datetime import date
from PySide6.QtCore import Qt, QTimer, QRunnable, QThreadPool, QObject, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton, QTableWidget, QTableWidgetItem
from .fireball_intelligence import FireballRepository, summarize, replacement_outcomes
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
            rows, conflicts = FireballRepository().load(self.target, self.session, date.fromisoformat(self.options["start"]), cutoff)
            result = (summarize(rows, cutoff, self.options["half_life"], target=self.target), len(rows), conflicts)
            self.signals.done.emit(self.token, result, None)
        except Exception as exc:
            self.signals.done.emit(self.token, None, str(exc))

def install_fireball_workspace(window):
    pane = QWidget(window.tabs)
    layout = QVBoxLayout(pane)
    layout.addWidget(QLabel("Fireball Intelligence — shared by Pick 2, Pick 3, Pick 4 and Pick 5"))
    info = QLabel("One Fireball digit per drawing session. A Fireball replaces one winning-number position at a time; it is not a player-selected digit. Historical frequencies are descriptive. Uses dates within ±30 calendar days across historical years, with a 7-day proximity half-life and the configured historical recency half-life.")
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
    layout.addWidget(table)
    for length in (2,3,4,5):
        digits = "12345"[:length]
        example = QLabel(f"Pick {length}: {digits} + Fireball 7 → " + ", ".join(replacement_outcomes(digits,7)))
        example.setWordWrap(True)
        layout.addWidget(example)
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
        stats, count, conflicts = result
        populate_fireball_table(table, stats, count)
        status.setText(f"{count} recorded sessions; {conflicts} conflicting sessions excluded." if count else f"No matching Fireball results; {conflicts} conflicts excluded.")
    def run():
        token = state["token"]
        job = Job(token, selected_date(), session.currentData(), load_settings())
        state["jobs"][token] = job
        job.signals.done.connect(completed)
        QThreadPool.globalInstance().start(job)
    timer.timeout.connect(run)
    session.currentIndexChanged.connect(schedule)
    refresh.clicked.connect(schedule)
    if target is not None:
        target.dateChanged.connect(schedule)
    window.tabs.addTab(pane,"Fireball")
    window.tabs.currentChanged.connect(lambda _: schedule() if window.tabs.currentWidget() is pane else None)
    schedule()
    return pane
