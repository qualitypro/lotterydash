"""Persistent Magic Ticket configuration."""
from datetime import date
from PySide6.QtCore import QDate, QSettings
from PySide6.QtWidgets import (QDialog, QFormLayout, QComboBox, QDateEdit,
    QDoubleSpinBox, QCheckBox, QDialogButtonBox, QLabel, QMessageBox, QPushButton)

DEFAULTS = dict(start="1988-01-01", end="", calendar="today", month=1, day=1,
                session="panel", weighting="recency", half_life=10.0,
                ranking="exact", unique=True, wager="1.00", preserve=False)

def load_settings():
    store = QSettings("LotteryDash", "LotteryDash")
    return {k: store.value("magicTicket/"+k, v, type=type(v)) for k,v in DEFAULTS.items()}

def configure(parent):
    values = load_settings()
    dialog = QDialog(parent)
    dialog.setWindowTitle("Magic Ticket Settings")
    form = QFormLayout(dialog)
    controls = {}
    def combo(key, label, options):
        w = QComboBox()
        for title, value in options:
            w.addItem(title, value)
        w.setCurrentIndex(max(0,w.findData(values[key])))
        controls[key] = w
        form.addRow(label,w)
    for key,label in (("start","Historical start date"),("end","Historical end date")):
        w = QDateEdit()
        w.setCalendarPopup(True)
        w.setDisplayFormat("yyyy-MM-dd")
        w.setDate(QDate.fromString(values[key] or date.today().isoformat(),"yyyy-MM-dd"))
        w.setMaximumDate(QDate.currentDate())
        controls[key]=w
        form.addRow(label,w)
    combo("calendar","Calendar matching",[("Target drawing month and day","today"),("All dates in range","all"),("Custom month/day","custom")])
    combo("month","Custom month",[(str(i),i) for i in range(1,13)])
    combo("day","Custom day",[(str(i),i) for i in range(1,32)])
    combo("session","Research session",[("Match each panel","panel"),("Both sessions","both"),("Midday","midday"),("Evening","evening")])
    combo("weighting","Historical weighting",[("Recency weighted","recency"),("Equal frequency","unweighted")])
    half=QDoubleSpinBox()
    half.setRange(0.1,100)
    half.setValue(values["half_life"])
    half.setSuffix(" years")
    controls["half_life"]=half
    form.addRow("Recency half-life",half)
    combo("ranking","Ranking strategy",[("Exact combinations","exact"),("Any-order groups","box"),("Digit position frequency","position")])
    combo("wager","Straight wager",[("$0.50","0.50"),("$1.00","1.00")])
    for key,label in (("unique","Prevent duplicate combinations"),("preserve","Preserve global ticket options")):
        w=QCheckBox()
        w.setChecked(values[key])
        controls[key]=w
        form.addRow(label,w)
    note=QLabel("Historical rankings are descriptive, not predictions. All five panels use Straight plays and retain their draw selections.")
    note.setWordWrap(True)
    form.addRow(note)
    from .mathematical_methodology import show_methodology
    methodology = QPushButton("ƒ(x)  Mathematical Methodology", dialog)
    methodology.clicked.connect(lambda: show_methodology(dialog))
    form.addRow(methodology)
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
    form.addRow(buttons)
    def save():
        result={}
        for k,w in controls.items():
            if isinstance(w,QDateEdit): result[k]=w.date().toString("yyyy-MM-dd")
            elif isinstance(w,QComboBox): result[k]=w.currentData()
            elif isinstance(w,QCheckBox): result[k]=w.isChecked()
            else: result[k]=w.value()
        try:
            if result["start"]>result["end"]: raise ValueError("Start date must precede end date.")
            if result["calendar"]=="custom": date(2000,result["month"],result["day"])
        except ValueError as exc:
            QMessageBox.warning(dialog,"Invalid settings",str(exc))
            return
        store=QSettings("LotteryDash","LotteryDash")
        for k,v in result.items(): store.setValue("magicTicket/"+k,v)
        dialog.accept()
    buttons.accepted.connect(save)
    buttons.rejected.connect(dialog.reject)
    dialog.exec()
