"""Generate a full ticket from descriptive historical rankings."""
from collections import Counter
from datetime import date
from .magic_ticket_settings import configure, load_settings
from .historical_intelligence_details import IntelligenceSnapshot
from dataclasses import replace
from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QDateEdit, QHBoxLayout, QLabel
from .historical_intelligence import WeightingMode


def rank_candidates(snapshot, strategy='exact'):
    if strategy == 'position':
        from itertools import product
        weights = [{r.label:r.share for r in rows} for rows in snapshot.summary.position_frequencies]
        if not snapshot.summary.drawing_count:
            return ()
        return tuple(sorted((''.join(n) for n in product('0123456789', repeat=3) if all(weights[i][d]>0 for i,d in enumerate(n))), key=lambda n: (-weights[0][n[0]]*weights[1][n[1]]*weights[2][n[2]], n)))
    weights = Counter()
    counts = Counter()
    for row, weight in snapshot.weighted_rows:
        weights[row.combination] += weight
        counts[row.combination] += 1
    ranked = tuple(sorted(weights, key=lambda n: (-weights[n], -counts[n], n)))
    if strategy == 'box':
        groups = Counter()
        for n in ranked: groups[''.join(sorted(n))] += weights[n]
        seen = set()
        result = []
        for n in sorted(ranked, key=lambda n: (-groups[''.join(sorted(n))], -weights[n], n)):
            key = ''.join(sorted(n))
            if key not in seen:
                seen.add(key)
                result.append(n)
        return tuple(result)
    return ranked


def install_magic_ticket(editor, provider, icon):
    from .historical_wand_integration import default_filters
    button = QPushButton("Magic Ticket", editor)
    button.setIcon(icon)
    button.setCheckable(True)
    button.setToolTip("Enable automatic Magic Ticket generation when the target date changes.")
    button.setToolTip("Fill five panels with distinct historically ranked numbers. Not a prediction.")
    heading = editor.layout().itemAt(0).layout()
    index = heading.indexOf(editor.full_slip_randomizer)
    if index < 0:
        raise RuntimeError("Cannot locate full ticket randomizer")
    heading.insertWidget(index + 1, button)
    editor.magic_ticket_button = button
    settings_button = QPushButton('⚙', editor)
    settings_button.setAccessibleName('Magic Ticket Settings')
    settings_button.setToolTip('Magic Ticket Settings')
    def edit_settings():
        before = load_settings()
        configure(editor)
        if button.isChecked() and before != load_settings():
            schedule()
    settings_button.clicked.connect(edit_settings)
    heading.insertWidget(index + 2, settings_button)

    date_row = QHBoxLayout()
    date_row.addWidget(QLabel('Target drawing date', editor))
    target_date = QDateEdit(QDate.currentDate(), editor)
    target_date.setCalendarPopup(True)
    target_date.setDisplayFormat('MMM d, yyyy')
    target_date.setDateRange(QDate.currentDate(), QDate(9999, 12, 31))
    target_date.setToolTip('Select the intended drawing date for historical calendar matching. Does not schedule a purchase.')
    date_row.addWidget(target_date)
    status = QLabel('Manual mode', editor)
    status.setWordWrap(True)
    date_row.addWidget(status, 1)
    editor.layout().insertLayout(1, date_row)
    editor.magic_ticket_target_date = target_date

    timer = QTimer(editor)
    timer.setSingleShot(True)
    timer.setInterval(200)
    editor.magic_ticket_result_date = None
    editor.magic_ticket_state = 'manual'
    def report_failure(message):
        editor.magic_ticket_state = 'failed'
        previous = editor.magic_ticket_result_date
        status.setText(f'Magic Ticket — {target_date.date().toString("MMM d, yyyy")} not generated. Previous result: {previous or "none"}. {message}')
    def schedule(*_):
        if button.isChecked():
            editor.magic_ticket_state = 'pending'
            status.setText(f'Magic Ticket — updating for {target_date.date().toString("MMM d, yyyy")}…')
            timer.start()
    def generate():
        if not button.isChecked():
            return
        if not editor.isEnabled():
            report_failure('Ticket editor unavailable.')
            return
        try:
            generate_ticket()
        except Exception as error:
            report_failure(str(error))
    def generate_ticket():
        panels = tuple(editor.panels)
        options = load_settings()
        target_date.setMinimumDate(QDate.currentDate())
        target = target_date.date().toPython()
        start = date.fromisoformat(options["start"])
        end = min(date.today(), date.fromisoformat(options["end"])) if options["end"] else date.today()
        if start > end:
            report_failure("Invalid historical date range.")
            return
        global_options = editor.global_options()
        wager = options["wager"]
        filters = []
        for p in panels:
            f = default_filters(p)
            # The main-window target date is authoritative for Magic Ticket.
            month, day = target.month, target.day
            sessions = f.sessions if options["session"] == "panel" else (("midday","evening") if options["session"] == "both" else (options["session"],))
            filters.append(replace(f, as_of=end, year_from=start.year, year_until=end.year, month=month, day=day, sessions=sessions, weighting=WeightingMode(options["weighting"]), half_life_years=options["half_life"]))
        draws = [p.draw.currentData() for p in panels]
        candidates = []
        cache = {}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for f in filters:
                if f not in cache:
                    snapshot = provider(f)
                    snapshot = IntelligenceSnapshot((row for row in snapshot.observations if start <= row.draw_date <= end), f)
                    cache[f] = rank_candidates(snapshot, options['ranking'])
                choice = next((n for n in cache[f] if not options['unique'] or (n not in candidates and (options['ranking'] != 'box' or ''.join(sorted(n)) not in {''.join(sorted(c)) for c in candidates}))), None)
                if choice is None:
                    raise ValueError("Not enough distinct historical combinations for this date and session.")
                candidates.append(choice)
            for p, draw in zip(panels, draws):
                if min(p.play_type.findData("straight"), p.amount.findData(wager), p.draw.findData(draw)) < 0:
                    raise ValueError("Unsupported ticket configuration")
        except Exception as error:
            report_failure(str(error))
            return
        finally:
            QApplication.restoreOverrideCursor()
        editor.clear_all()
        for p, n, draw in zip(panels, candidates, draws):
            p.enabled.setChecked(True)
            p.manual.setChecked(True)
            p.play_type.setCurrentIndex(p.play_type.findData("straight"))
            p.amount.setCurrentIndex(p.amount.findData(wager))
            p.draw.setCurrentIndex(p.draw.findData(draw))
            p.set_digits(n)
            p._panel_toggled(True)
        if options['preserve']:
            editor.set_global_options(global_options)
        editor.magic_ticket_result_date = target.isoformat()
        editor.magic_ticket_state = 'ready'
        editor._changed()
        status.setText(f'Magic Ticket active — {target:%b %d, %Y}; historical ranking, not prediction.')

    def toggle(active):
        button.setText('Magic Ticket: ON' if active else 'Magic Ticket')
        if active:
            schedule()
        else:
            timer.stop()
            editor.magic_ticket_state = 'manual'
            status.setText('Manual mode')
    button.toggled.connect(toggle)
    target_date.dateChanged.connect(schedule)
    target_date.calendarWidget().clicked.connect(schedule)
    target_date.editingFinished.connect(schedule)
    timer.timeout.connect(generate)
