from lotterydash.persistence.historical_models import HistoricalDrawQuery
from lotterydash.persistence.historical_query_filters import HistoricalSearchQuery, CombinationMode, CombinationFilter, NumberFilter
from lotterydash.persistence.repositories.historical_queries import PostgresHistoricalQueryRepository
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QComboBox,QSpinBox,QPushButton,QLabel,QTableWidget,QTableWidgetItem,QMessageBox,QFileDialog,QAbstractItemView)
from datetime import date
import csv
class Browser(QDialog):
    def __init__(self, reader, parent=None, game_id=2):
        super().__init__(parent); self.game_id=game_id; self.reader=reader; self.setWindowTitle('LotteryDash — Historical Results'); self.resize(1000,650); self.offset=0; self.page=None; self.active=None
        layout=QVBoxLayout(self); layout.addWidget(QLabel('Florida Pick 3 • Reconciled historical archive • Read-only archive'))
        form=QFormLayout(); layout.addLayout(form)
        self.start=QLineEdit(); self.end=QLineEdit(); self.start.setPlaceholderText('YYYY-MM-DD (optional)'); self.end.setPlaceholderText('YYYY-MM-DD (optional)')
        self.session=QComboBox(); self.session.addItems(['All','midday','evening']); self.month=QSpinBox(); self.month.setRange(0,12); self.month.setSpecialValueText('All'); self.day=QSpinBox(); self.day.setRange(0,31); self.day.setSpecialValueText('All')
        self.combo=QLineEdit(); self.combo.setMaxLength(3); self.mode=QComboBox(); self.mode.addItems(['Exact','Box']); self.digit=QSpinBox(); self.digit.setRange(-1,9); self.digit.setSpecialValueText('Any'); self.position=QSpinBox(); self.position.setRange(0,3); self.position.setSpecialValueText('Any'); self.fb=QSpinBox(); self.fb.setRange(-1,9); self.fb.setSpecialValueText('Any')
        for label,w in [('From',self.start),('Through',self.end),('Session',self.session),('Month',self.month),('Day',self.day),('Combination',self.combo),('Match',self.mode),('Digit',self.digit),('Digit position',self.position),('Fireball',self.fb)]: form.addRow(label,w)
        bar=QHBoxLayout(); layout.addLayout(bar)
        for label,fn in [('Search',self.search),('Reset',self.reset),('Export current page',self.export)]:
            btn=QPushButton(label); btn.clicked.connect(fn); bar.addWidget(btn)
        self.table=QTableWidget(0,5); self.table.setHorizontalHeaderLabels(['Date','Session','Numbers','Fireball','Verification']); self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); self.table.horizontalHeader().setStretchLastSection(True); self.table.cellDoubleClicked.connect(self.details); layout.addWidget(self.table)
        nav=QHBoxLayout(); layout.addLayout(nav); self.info=QLabel(); nav.addWidget(self.info); self.prev=QPushButton('Previous'); self.next=QPushButton('Next'); nav.addWidget(self.prev); nav.addWidget(self.next); self.prev.clicked.connect(lambda:self.move(-100)); self.next.clicked.connect(lambda:self.move(100)); self.reset()
    def filters(self):
        lo=date.fromisoformat(self.start.text().strip()) if self.start.text().strip() else None; hi=date.fromisoformat(self.end.text().strip()) if self.end.text().strip() else None
        if lo and hi and lo>hi: raise ValueError('Start date must precede end date')
        t=self.combo.text().strip(); combos=()
        if t:
            if len(t)!=3 or any(c not in '0123456789' for c in t): raise ValueError('Enter exactly three digits')
            combos=(CombinationFilter('main',tuple(map(int,t)),CombinationMode.BOX if self.mode.currentIndex() else CombinationMode.EXACT),)
        nums=[]
        if self.digit.value()>=0: nums.append(NumberFilter('main',self.digit.value(),self.position.value() or None))
        elif self.position.value(): raise ValueError('Select a digit for positional search')
        if self.fb.value()>=0: nums.append(NumberFilter('fireball',self.fb.value()))
        return dict(date_from=lo,date_until=hi,month=self.month.value() or None,day=self.day.value() or None,draw_periods=() if not self.session.currentIndex() else (self.session.currentText(),)),combos,tuple(nums)
    def load(self,active,offset):
        kw,combos,nums=active; page=self.reader.search_current_results(HistoricalSearchQuery(HistoricalDrawQuery(self.game_id,limit=100,offset=offset,**kw),combinations=combos,numbers=nums)); values=[]
        for record in page.records:
            r=record.revision; pools={p.code:p.values for p in r.result.pools}; values.append((str(record.draw.key.draw_date),record.draw.key.draw_period,''.join(map(str,pools['main'])),''.join(map(str,pools.get('fireball',()))),r.verification_status.value))
        self.table.setRowCount(len(values))
        for i,row in enumerate(values):
            for j,v in enumerate(row): self.table.setItem(i,j,QTableWidgetItem(v))
        self.table.resizeColumnsToContents(); self.active=active; self.offset=offset; self.page=page; self.values=values; self.info.setText(f'{page.total:,} results • Page {offset//100+1} of {max(1,(page.total+99)//100)}'); self.prev.setEnabled(offset>0); self.next.setEnabled(offset+len(values)<page.total)
    def search(self):
        try: self.load(self.filters(),0)
        except Exception as e: QMessageBox.warning(self,'Search failed',str(e))
    def move(self,delta):
        try: self.load(self.active,max(0,self.offset+delta))
        except Exception as e: QMessageBox.warning(self,'Search failed',str(e))
    def reset(self):
        for w in (self.start,self.end,self.combo): w.clear()
        for w in (self.session,self.mode): w.setCurrentIndex(0)
        for w in (self.month,self.day,self.position): w.setValue(0)
        for w in (self.digit,self.fb): w.setValue(-1)
        self.load(self.filters(),0)
    def export(self):
        if self.page is None: return
        path,_=QFileDialog.getSaveFileName(self,'Export current page','historical-results.csv','CSV (*.csv)')
        if path:
            try:
                with open(path,'w',newline='',encoding='utf-8') as f:
                    writer=csv.writer(f); writer.writerow(['date','session','numbers','fireball','verification']); writer.writerows(self.values)
            except OSError as e: QMessageBox.warning(self,'Export failed',str(e))
    def details(self,row,column):
        if self.page is None or not 0 <= row < len(self.page.records): return
        record=self.page.records[row]
        try:
            revisions=self.reader.list_revisions(record.draw.draw_id)
            lines=[str(record.draw.key.draw_date),record.draw.key.draw_period, 'Current revision: '+str(record.revision.revision_id)]
            for rev in revisions:
                lines.append(f"Revision {rev.revision_number}: {rev.publication_status.value} / {rev.verification_status.value} / {rev.bonus_status.value}")
                lines.extend(pool.code+': '+''.join(map(str,pool.values)) for pool in rev.result.pools)
                if rev.revision_reason: lines.append(rev.revision_reason)
            QMessageBox.information(self,'Drawing revision history','\n'.join(lines))
        except Exception as e: QMessageBox.warning(self,'Details unavailable',str(e))

def install_historical_action(menu, reader, parent):
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QStyle
    action=QAction(parent.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView),'Historical Results',parent)
    action.setObjectName('historicalResultsAction')
    def open_browser():
        try: Browser(reader,parent).exec()
        except Exception as e: QMessageBox.warning(parent,'Historical Results unavailable',str(e))
    action.triggered.connect(open_browser)
    menu.addAction(action)
    return action


def install_workspace_history(menu, parent):
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QStyle, QMessageBox
    action = QAction(parent.style().standardIcon(QStyle.StandardPixmap.SP_FileDialogDetailedView), "Historical Results", parent)
    action.setObjectName("historicalResultsAction")
    action.setToolTip("Browse verified historical drawings")
    def open_history():
        try:
            from .persistence.connection import Database
            from .persistence.repositories.historical_queries import (
                PostgresHistoricalQueryRepository,
            )

            database = Database()

            with database.transaction() as conn:
                conn.execute("SET TRANSACTION READ ONLY")

                row = conn.execute("""
                    SELECT g.id, g.code, j.code AS jurisdiction_code
                    FROM lottery.games g
                    JOIN lottery.jurisdictions j
                      ON j.id = g.jurisdiction_id
                    WHERE g.id = 4
                """).fetchone()

                if row is None:
                    raise RuntimeError(
                        "Florida Pick 3 is not configured."
                    )

                if isinstance(row, dict):
                    identity = (
                        row["id"],
                        row["code"],
                        row["jurisdiction_code"],
                    )
                else:
                    identity = tuple(row)

                if identity != (4, "pick3", "US-FL"):
                    raise RuntimeError(
                        "Historical game identity mismatch."
                    )

            reader = PostgresHistoricalQueryRepository(
                database=database
            )

            dialog = Browser(
                reader,
                parent=parent,
                game_id=4,
            )

            dialog.setWindowTitle(
                "LotteryDash — Historical Results"
            )

            dialog.exec()

        except Exception as exc:
            QMessageBox.critical(
                parent,
                "Historical Results",
                "Unable to open historical results: " + str(exc),
            )
    action.triggered.connect(open_history)
    menu.addAction(action)
    return action
