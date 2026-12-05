"""Read-only daily results, independent of the research calendar."""
from datetime import datetime
from zoneinfo import ZoneInfo

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot, Qt
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton

PICK_GAMES = {"pick2": 2, "pick3": 3, "pick4": 4, "pick5": 5}


def florida_today():
    return datetime.now(ZoneInfo("America/New_York")).date()


def load_results(game, day):
    from .persistence.connection import Database
    with Database().transaction() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        rows = conn.execute("""
            SELECT c.draw_period, c.bonus_status,
                   array_agg(n.number_value ORDER BY n.position)
                     FILTER (WHERE n.pool_code='main' AND n.number_role='main') AS digits,
                   array_agg(n.position ORDER BY n.position)
                     FILTER (WHERE n.pool_code='main' AND n.number_role='main') AS positions,
                   array_agg(n.number_value)
                     FILTER (WHERE n.pool_code='fireball' AND n.number_role='bonus' AND n.position=1) AS fireballs
            FROM lottery.current_draw_results c
            JOIN lottery.games g ON g.id=c.game_id
            JOIN lottery.jurisdictions j ON j.id=g.jurisdiction_id
            LEFT JOIN lottery.draw_numbers n ON n.revision_id=c.revision_id
            WHERE j.code='US-FL' AND g.code=%s AND c.draw_date=%s
              AND c.verification_status IN ('official','reconciled')
              AND c.draw_period IN ('midday','evening')
            GROUP BY c.draw_id,c.draw_period,c.bonus_status
        """, (game, day)).fetchall()
    results = {}
    for row in rows:
        digits = row["digits"] or []
        if (row["positions"] != list(range(1, PICK_GAMES[game]+1))
                or any(type(n) is not int or not 0 <= n <= 9 for n in digits)
                or row["draw_period"] in results):
            raise ValueError("Invalid or duplicate published result")
        bonus = row["fireballs"] or []
        fireball = (bonus[0] if row["bonus_status"] in ("official","reconciled")
                    and len(bonus)==1 and 0 <= bonus[0] <= 9 else None)
        results[row["draw_period"]] = (" ".join(map(str,digits)), fireball)
    return results


class ResultSignals(QObject):
    done = Signal(object, object, object)


class ResultJob(QRunnable):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.signals = ResultSignals()

    def run(self):
        try:
            self.signals.done.emit(self.key, load_results(*self.key), None)
        except Exception as exc:
            self.signals.done.emit(self.key, {}, str(exc))


class SyncJob(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = ResultSignals()

    def run(self):
        try:
            from .pick3_sync import synchronize
            self.signals.done.emit(None, synchronize(), None)
        except Exception as exc:
            self.signals.done.emit(None, None, str(exc))


class SyncJob(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = ResultSignals()

    def run(self):
        try:
            from .pick3_sync import synchronize
            self.signals.done.emit(None, synchronize(), None)
        except Exception as exc:
            self.signals.done.emit(None, None, str(exc))


class TodayResults(QWidget):
    def __init__(self, window, parent):
        super().__init__(parent)
        self.host_window = window
        self.key = None
        self.job = None
        self.setObjectName("todayResults")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.heading)
        self.labels = {}
        for period in ("midday","evening"):
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label, 1)
            self.labels[period] = label
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.setToolTip("Check locally stored official results")
        layout.addWidget(self.refresh_button)
        self.sync_job = None
        self.sync_status = QLabel("Pick 3 sync pending")
        self.sync_status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.sync_status)
        self.refresh_button.setToolTip("Download official Pick 3 results and refresh local display")
        self.refresh_button.clicked.connect(self.start_sync)
        window.game_selector.currentIndexChanged.connect(self.start_sync)
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(15 * 60 * 1000)
        self.sync_timer.timeout.connect(self.start_sync)
        self.sync_timer.start()
        QTimer.singleShot(0, self.start_sync)
        window.game_selector.currentIndexChanged.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.setInterval(60000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)
        self.sync_job = None
        self.sync_status = QLabel("Pick 3 API: waiting")
        layout.addWidget(self.sync_status)
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(900000)
        self.sync_timer.timeout.connect(self.sync)
        self.sync_timer.start()
        self.refresh_button.clicked.connect(self.sync)
        window.game_selector.currentIndexChanged.connect(self.sync)
        QTimer.singleShot(0, self.sync)

    @Slot()
    def sync(self):
        if self.host_window.game_selector.currentData() != "pick3" or self.sync_job is not None:
            return
        self.sync_status.setText("Pick 3 API: updating")
        self.sync_job = SyncJob()
        self.sync_job.signals.done.connect(self.sync_completed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.sync_job)

    @Slot(object, object, object)
    def sync_completed(self, key, result, error):
        self.sync_job = None
        self.sync_status.setText("Pick 3 API: failed" if error else f"Archive: {result[1]} · {result[0]} updated")
        self.sync_status.setToolTip(error or "Last successful API synchronization")
        self.refresh()


    @Slot()
    def start_sync(self):
        if self.host_window.game_selector.currentData() != "pick3":
            self.refresh()
            return
        if self.sync_job is not None:
            return
        self.sync_status.setText("Downloading Pick 3…")
        self.sync_job = SyncJob()
        self.sync_job.signals.done.connect(self.sync_completed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.sync_job)

    @Slot(object, object, object)
    def sync_completed(self, key, result, error):
        self.sync_job = None
        if error:
            self.sync_status.setText("Sync failed · local data")
            self.sync_status.setToolTip(error)
        else:
            changed, latest = result
            self.sync_status.setText(f"Archive: {latest:%b %d} · {changed} updated")
            self.sync_status.setToolTip("Checked " + datetime.now().isoformat(timespec="seconds"))
        self.refresh()

    @Slot()
    def refresh(self):
        game = self.host_window.game_selector.currentData()
        key = (game, florida_today())
        changed = key != self.key
        self.key = key
        self.setVisible(game in PICK_GAMES)
        if game not in PICK_GAMES:
            return
        self.heading.setText(f"Today · Pick {PICK_GAMES[game]} · {key[1]:%b %d}")
        if changed:
            for period, label in self.labels.items():
                label.setText(period.title() + ": Checking…")
        if self.job is not None:
            return
        self.job = ResultJob(key)
        self.job.signals.done.connect(self.completed, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(self.job)

    @Slot(object, object, object)
    def completed(self, key, results, error):
        self.job = None
        if key != self.key or key != (self.host_window.game_selector.currentData(), florida_today()):
            self.refresh()
            return
        for period, label in self.labels.items():
            if error:
                value = "Data unavailable"
            elif period not in results:
                value = "Not in local archive"
            else:
                digits, fireball = results[period]
                value = digits + "  |  FB " + (str(fireball) if fireball is not None else "—")
            label.setText(period.title() + ": " + value)
            label.setToolTip(error or "Official/reconciled results in local archive; not a live feed.")


def install_today_results(window):
    tabs = window.tabs
    parent = tabs.parentWidget()
    layout = parent.layout()
    strip = TodayResults(window, parent)
    layout.insertWidget(layout.indexOf(tabs), strip)
    window.today_results = strip
    return strip
