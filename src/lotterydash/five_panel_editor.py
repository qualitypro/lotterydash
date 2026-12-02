"""Compact, independently editable five-row Pick 3 playslip editor."""
from decimal import Decimal
import secrets
from itertools import permutations

from PySide6.QtCore import Qt, QObject, QEvent, QSignalBlocker
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtCore import QRegularExpression
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QLineEdit,
    QComboBox, QCheckBox, QPushButton, QFrame, QHeaderView,
    QSizePolicy, QProgressBar, QButtonGroup, QRadioButton,
)
from .models import Pick3Play, PlayType, Draw


PLAY_HELP = {
    "straight": "STRAIGHT: Your three digits must match the drawn digits in the same order. Example: 123 wins only on 123.",
    "box": "BOX: Your digits can match in any order. Three distinct digits have 6 possible orders; one repeated digit gives 3. All three equal digits do not make a standard Box play.",
    "straight_box": "STRAIGHT/BOX: Combines an exact-order Straight play with a Box play. The selected wager is divided between the two components.",
    "combo": "COMBO: Covers each distinct arrangement of the three selected digits as a separate Straight combination. Cost depends on the number of combinations; verify the total before purchasing.",
    "front_pair": "FRONT PAIR: The first two selected digits must match the first two drawn digits in exact order. The third digit does not determine this pair win.",
    "back_pair": "BACK PAIR: The last two selected digits must match the last two drawn digits in exact order. The first digit does not determine this pair win.",
}

def visual_example(digits, play_type):
    """Return explanatory text only; not a prize or ticket-cost calculator."""
    digits = digits if len(digits) == 3 and digits.isascii() and digits.isdigit() else "123"
    arrangements = sorted({"".join(p) for p in permutations(digits)})
    if play_type == "straight":
        return f"Exact order only:  [ {digits} ]"
    if play_type == "box":
        if len(arrangements) == 1:
            return f"{digits}: all digits identical; standard Box is not applicable."
        return f"{len(arrangements)} possible orders:  " + "   ".join(arrangements)
    if play_type == "straight_box":
        return f"Straight: {digits}   |   Box: " + " · ".join(arrangements)
    if play_type == "combo":
        return f"{len(arrangements)} distinct Straight arrangements: " + " · ".join(arrangements)
    if play_type == "front_pair":
        return f"Match the first two digits: [ {digits[:2]} ] X"
    if play_type == "back_pair":
        return f"Match the last two digits: X [ {digits[1:]} ]"
    return "Select a play type to see an example."


class DigitBox(QLineEdit):
    """Single digit box with continuous typing, backspace, and paste."""
    def __init__(self, owner, index):
        super().__init__(owner)
        self.owner = owner
        self.index = index
        self.setMaxLength(1)
        self.setFixedWidth(28)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]?")))
        self.setPlaceholderText("–")
        self.textEdited.connect(self._edited)

    def _edited(self, text):
        if text and self.index < 2:
            self.owner.digit_boxes[self.index + 1].setFocus()
            self.owner.digit_boxes[self.index + 1].selectAll()
        self.owner._digits_changed()

    def keyPressEvent(self, event):
        from PySide6.QtGui import QKeySequence
        if event.matches(QKeySequence.StandardKey.Paste):
            from PySide6.QtWidgets import QApplication
            digits = ''.join(c for c in QApplication.clipboard().text() if c in '0123456789')
            if digits:
                self.owner.set_digits_from(self.index, digits[:3])
            return
        if event.key() == Qt.Key.Key_Backspace and not self.text() and self.index:
            previous = self.owner.digit_boxes[self.index - 1]
            previous.clear()
            previous.setFocus()
            self.owner._digits_changed()
            return
        if event.text() and event.text().isascii() and event.text().isdigit():
            self.setText(event.text())
            self._edited(event.text())
            return
        super().keyPressEvent(event)


class _HoverGuide(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            for panel in self.owner.panels:
                if watched in (*panel.digit_boxes, panel.play_type, panel.amount,
                               panel.draw, panel.fireball, panel.enabled,
                               panel.qp, panel.void):
                    self.owner.show_guide(panel)
                    break
        return False


class PanelEditor(QWidget):
    """One playslip row; explicit QP/VOID are separate from unused panels."""
    def __init__(self, letter, changed, parent=None):
        super().__init__(parent)
        self.letter = letter
        self.changed = changed
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 1, 3, 1)
        row.setSpacing(4)
        self.enabled = QCheckBox(letter)
        self.enabled.setFixedWidth(40)
        self.enabled.setToolTip('Check to use this panel. Unchecked means unused; VOID marks the actual VOID bubble.')
        row.addWidget(self.enabled)
        self.digit_boxes = [DigitBox(self, i) for i in range(3)]
        self.digits = self.digit_boxes[0]  # compatibility for legacy guide integrations
        for box in self.digit_boxes:
            row.addWidget(box)
        self.randomizer = QPushButton('⤨')
        self.randomizer.setFixedWidth(30)
        self.randomizer.setToolTip('Generate three independent random digits, including repeats and leading zeros')
        self.randomizer.clicked.connect(self.randomize)
        row.addWidget(self.randomizer)
        self.qp = QRadioButton('QP')
        self.void = QRadioButton('VOID')
        self.manual = QRadioButton('123')
        self.mode_group = QButtonGroup(self)
        for control in (self.manual, self.qp, self.void):
            self.mode_group.addButton(control)
            row.addWidget(control)
            control.toggled.connect(self._mode_changed)
            control.pressed.connect(self._capture_mode_transition)
            control.clicked.connect(self._confirm_mode_transition)
        self.manual.setChecked(True)
        self._previous_user_mode = 'manual'
        self._previous_user_active = False
        self.play_type = QComboBox()
        for value in PlayType:
            self.play_type.addItem(value.value.replace('_', ' ').title(), value.value)
        for i in range(self.play_type.count()):
            code = self.play_type.itemData(i)
            self.play_type.setItemData(i, PLAY_HELP.get(code, ''), Qt.ItemDataRole.ToolTipRole)
        self.play_type.currentIndexChanged.connect(self._update_play_help)
        self._update_play_help()
        self.play_type.setMinimumWidth(110)
        row.addWidget(self.play_type, 2)
        self.amount = QComboBox()
        for amount in ('1.00', '0.50'):
            self.amount.addItem('$' + amount, amount)
        self.amount.setFixedWidth(69)
        row.addWidget(self.amount)
        self.draw = QComboBox()
        for label, value in [('Midday','midday'), ('Evening','evening'), ('Both','both')]:
            self.draw.addItem(label, value)
        self.draw.setFixedWidth(88)
        self.draw.setCurrentIndex(1)
        row.addWidget(self.draw)
        self.fireball = QCheckBox()
        self.fireball.setFixedWidth(36)
        self.fireball.setToolTip('Global Fireball selection is managed below the panels')
        self.fireball.hide()
        reset = QPushButton('×')
        reset.setObjectName('subtleButton')
        reset.setFixedWidth(30)
        reset.clicked.connect(self.reset)
        row.addWidget(reset)
        self.status = QLabel('UNUSED')
        self.status.setFixedWidth(84)
        row.addWidget(self.status)
        self.enabled.toggled.connect(self._panel_toggled)
        for signal in (self.play_type.currentIndexChanged, self.amount.currentIndexChanged,
                       self.draw.currentIndexChanged):
            signal.connect(self.changed)
        self._panel_toggled(False, notify=False)

    def digits_text(self):
        return ''.join(box.text() for box in self.digit_boxes)

    def set_digits_from(self, start, digits):
        for i, digit in enumerate(digits):
            if start + i < 3:
                self.digit_boxes[start + i].setText(digit)
        self.digit_boxes[min(2, start + len(digits) - 1)].setFocus()
        self._digits_changed()

    def set_digits(self, digits):
        for i, box in enumerate(self.digit_boxes):
            box.setText(digits[i] if i < len(digits) else '')
        self._digits_changed()

    def randomize(self):
        self.enabled.setChecked(True)
        self.manual.setChecked(True)
        self.set_digits(''.join(str(secrets.randbelow(10)) for _ in range(3)))

    def _capture_mode_transition(self):
        """Remember the controls before a user changes mode."""
        self._previous_user_mode = self.mode()
        self._previous_user_active = self.enabled.isChecked()

    def _confirm_mode_transition(self, *_):
        """Resolve user mode changes without altering recovery paths."""
        from PySide6.QtWidgets import QMessageBox

        target = self.mode()
        previous = self._previous_user_mode

        if target not in ('qp', 'void'):
            return

        if not any(box.text() for box in self.digit_boxes):
            return

        answer = QMessageBox.question(
            self,
            "Change panel mode",
            f"Panel {self.letter}: clear the existing manual digits "
            f"and switch to {target.upper()}?",
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            widgets = (
                self.manual, self.qp, self.void,
                self.mode_group, self.enabled,
            )
            blockers = [QSignalBlocker(w) for w in widgets]

            try:
                getattr(self, previous).setChecked(True)
                self.enabled.setChecked(self._previous_user_active)
            finally:
                for blocker in reversed(blockers):
                    blocker.unblock()

            self._panel_toggled(self.enabled.isChecked())
            return

        self.set_digits('')

    def _mode_changed(self, *_):
        # LOTTERYDASH_EARLY_MODE_SIGNAL_GUARD
        if not all(hasattr(self, name) for name in ('play_type', 'amount', 'draw')):
            return
        if self.qp.isChecked() or self.void.isChecked():
            self.enabled.setChecked(True)
        self._panel_toggled(self.enabled.isChecked())

    def _panel_toggled(self, active, notify=True):
        mode = self.mode()
        for box in self.digit_boxes:
            box.setEnabled(active and mode == 'manual')
        self.randomizer.setEnabled(True)
        for control in (self.manual, self.qp, self.void):
            control.setEnabled(True)
        for control in (self.play_type, self.amount, self.draw):
            control.setEnabled(active and mode != 'void')
        self._refresh_status()
        if notify:
            self.changed()

    def mode(self):
        return 'qp' if self.qp.isChecked() else ('void' if self.void.isChecked() else 'manual')

    def _refresh_status(self):
        if not self.enabled.isChecked():
            status = 'UNUSED'
        elif self.mode() == 'void':
            status = 'VOID'
        elif self.mode() == 'qp':
            status = 'QP READY'
        elif len(self.digits_text()) == 3:
            status = 'READY'
        else:
            status = 'INCOMPLETE'
        self.status.setText(status)

    def _update_play_help(self, *_):
        self.play_type.setToolTip(PLAY_HELP.get(self.play_type.currentData(), 'Select play type.'))

    def _digits_changed(self, *_):
        self._refresh_status()
        self.changed()

    def reset(self):
        self.enabled.setChecked(False)
        self.manual.setChecked(True)
        self.set_digits('')
        self.play_type.setCurrentIndex(0)
        self.amount.setCurrentIndex(0)
        self.draw.setCurrentIndex(1)
        self._panel_toggled(False)

    def load_play(self, play):
        self.enabled.setChecked(True)
        self.set_digits(play.digits if play.mode == 'manual' else '')
        self.play_type.setCurrentIndex(self.play_type.findData(play.play_type.value))
        self.amount.setCurrentIndex(self.amount.findData(str(play.amount)))
        self.draw.setCurrentIndex(self.draw.findData(play.draw.value))
        {'qp':self.qp, 'void':self.void, 'manual':self.manual}[play.mode].setChecked(True)
        self._refresh_status()

    def get_play(self):
        if not self.enabled.isChecked():
            return None
        return Pick3Play(
            digits=self.digits_text() if self.mode() == 'manual' else '000',
            play_type=self.play_type.currentData(),
            amount=Decimal(self.amount.currentData()),
            draw=self.draw.currentData(),
            mode=self.mode(),
        )


class FivePanelEditor(QWidget):
    def __init__(self, on_change=None, parent=None):
        super().__init__(parent)
        self.on_change = on_change
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)
        heading = QHBoxLayout()
        title = QLabel("Prepare your Pick 3 ticket")
        title.setObjectName("sectionTitle")
        heading.addWidget(title)
        heading.addStretch()
        self.summary = QLabel("0 of 5 panels")
        self.summary.setObjectName("mutedLabel")
        heading.addWidget(self.summary)
        self.guide_toggle = QPushButton("How to play")
        self.guide_toggle.setObjectName("subtleButton")
        self.guide_toggle.setCheckable(True)
        self.guide_toggle.setChecked(False)
        self.guide_toggle.setToolTip("Expand or collapse the detailed play explanation.")
        heading.addWidget(self.guide_toggle)
        layout.addLayout(heading)
        instructions = QLabel("Check a panel to play it, then enter three digits or choose Quick Pick. Use the wand to explore past drawings.")
        instructions.setWordWrap(True)
        instructions.setObjectName("mutedLabel")
        layout.addWidget(instructions)

        sheet = QFrame()
        sheet.setObjectName("panelSheet")
        grid = QVBoxLayout(sheet)
        grid.setContentsMargins(2, 1, 2, 1)
        grid.setSpacing(0)
        headers = QWidget()
        labels = QHBoxLayout(headers)
        labels.setContentsMargins(1, 0, 1, 0)
        labels.setSpacing(4)
        explanations = {
            "Panel": "Check A–E to activate that playslip position. Unchecked panels are void, cleared, and omitted from saving and proofs.",
            "Numbers": "Three digits for the selected panel, including leading zeros such as 007.",
            "Play type": "Straight requires exact order; Box allows any order; Straight/Box combines both; Combo covers arrangements; Front/Back Pair use two digits. Hover over the selector for the chosen type.",
            "Wager": "Choose a $0.50 or $1.00 base wager. Combo and Fireball can increase total ticket cost.",
            "Draw": "Midday or Evening Pick 3 drawing. Verify the ticket date and purchase cut-off.",
            "Fireball": "Optional separately drawn digit that can replace one digit in the Pick 3 result. Adds cost and extra ways to win.",
        }
        for title, width, stretch in (
            ("Panel", 40, 0), ("Digits", 84, 0), ("⤨", 30, 0), ("123", 45, 0), ("QP", 35, 0), ("VOID", 55, 0), ("Play type", 110, 2),
            ("Wager", 69, 0), ("Draw", 88, 0),
            ("", 30, 0), ("Status", 84, 0),
        ):
            label = QLabel(title)
            label.setObjectName("columnHeader")
            label.setToolTip(explanations.get(title, "Panel action"))
            if width:
                label.setMinimumWidth(width)
                if stretch == 0:
                    label.setMaximumWidth(width)
            labels.addWidget(label, stretch)
        grid.addWidget(headers)
        self.panels = [PanelEditor(letter, self._changed) for letter in "ABCDE"]
        for index, panel in enumerate(self.panels):
            panel.setObjectName("panelRowEven" if index % 2 == 0 else "panelRowOdd")
            grid.addWidget(panel)
        layout.addWidget(sheet)
        global_row = QHBoxLayout()
        global_row.addWidget(QLabel('Ticket options:'))
        global_row.addWidget(QLabel('Draw days'))
        self.days = QComboBox()
        self.days.addItem('1 (default)', 1)
        for days in range(2, 15):
            self.days.addItem(str(days), days)
        global_row.addWidget(self.days)
        self.global_fireball = QCheckBox('Fireball')
        global_row.addWidget(self.global_fireball)
        global_row.addWidget(QLabel('Extra Quick Picks'))
        self.global_qp = QComboBox()
        for label, value in [('None', 'none'), ('$5', '5'), ('$10', '10')]:
            self.global_qp.addItem(label, value)
        global_row.addWidget(self.global_qp)
        global_row.addStretch()
        layout.addLayout(global_row)
        self.days.currentIndexChanged.connect(self._changed)
        self.global_fireball.toggled.connect(self._changed)
        self.global_qp.currentIndexChanged.connect(self._changed)
        self.progress = QProgressBar()
        self.progress.setRange(0, 5)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%v / 5 panels ready")
        self.progress.setMaximumHeight(12)
        self.progress.setToolTip("Number of checked panels with three digits. Final validation occurs when saving or exporting.")
        layout.addWidget(self.progress)
        self.guide = QFrame()
        self.guide.setObjectName("visualGuide")
        guide_layout = QVBoxLayout(self.guide)
        guide_layout.setContentsMargins(7, 4, 7, 4)
        guide_layout.setSpacing(1)
        self.guide_title = QLabel("Visual play guide")
        self.guide_title.setObjectName("columnHeader")
        self.guide_example = QLabel()
        self.guide_example.setWordWrap(True)
        self.guide_example.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.guide_explanation = QLabel()
        self.guide_explanation.setWordWrap(True)
        self.guide_explanation.setObjectName("mutedLabel")
        guide_layout.addWidget(self.guide_title)
        guide_layout.addWidget(self.guide_example)
        guide_layout.addWidget(self.guide_explanation)
        layout.addWidget(self.guide)
        self.guide.hide()
        self.guide_toggle.toggled.connect(self._toggle_guide)
        self._hover_guide = _HoverGuide(self)
        for panel in self.panels:
            for widget in (*panel.digit_boxes, panel.play_type, panel.amount,
                           panel.draw, panel.enabled, panel.qp, panel.void):
                widget.installEventFilter(self._hover_guide)
            for box in panel.digit_boxes:
                box.textChanged.connect(self._refresh_guide)
            panel.play_type.currentIndexChanged.connect(self._refresh_guide)
        self._guide_panel = self.panels[0]
        self.show_guide(self._guide_panel)
        footer = QHBoxLayout()
        hint = QLabel("Unchecked panels are unused. QP asks the retailer for random numbers. VOID cancels a panel.")
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        footer.addWidget(hint, 1)
        clear = QPushButton("Clear all")
        clear.setObjectName("subtleButton")
        clear.clicked.connect(self.clear_all)
        footer.addWidget(clear)
        layout.addLayout(footer)
        self._changed()
        # SPRINT_05D_FULL_SLIP: add a single rules-aware action without changing printing.
        self.full_slip_randomizer = QPushButton("Randomize all panels")
        self.full_slip_randomizer.setObjectName("primaryButton")
        self.full_slip_randomizer.setToolTip(
            "Generate five active Pick 3 panels. QP permitted; no VOID, Fireball, advance DAYS or global QP.")
        self.full_slip_randomizer.clicked.connect(self.randomize_entire_playslip)
        heading.insertWidget(1, self.full_slip_randomizer)
        layout.addStretch(1)

    def randomize_entire_playslip(self):
        """Five active panels; independently generated manual digits or terminal QP."""
        import secrets
        from PySide6.QtWidgets import QMessageBox
        from .full_slip_rules import generate_full_slip

        answer = QMessageBox.question(
            self, "Randomize entire playslip",
            "Replace all five panels and reset global options?\n\n"
            "Five active panels; QP allowed; VOID, Fireball, advance DAYS "
            "and global Quick Picks disabled.\n\n"
            "This does not print or purchase a ticket.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        plans = generate_full_slip(secrets.SystemRandom())
        self.clear_all()
        for panel, plan in zip(self.panels, plans):
            panel.enabled.setChecked(True)
            panel.qp.setChecked(plan["mode"] == "qp")
            panel.manual.setChecked(plan["mode"] == "manual")
            panel.set_digits(plan["digits"] if plan["mode"] == "manual" else "")
            panel.play_type.setCurrentIndex(panel.play_type.findData(plan["play_type"]))
            panel.amount.setCurrentIndex(panel.amount.findData(plan["amount"]))
            panel.draw.setCurrentIndex(panel.draw.findData(plan["draw"]))
            if any(x < 0 for x in (panel.play_type.currentIndex(),
                                   panel.amount.currentIndex(), panel.draw.currentIndex())):
                raise RuntimeError("Generated option not supported by editor")
            panel._panel_toggled(True)
        self.set_global_options({"days": 1, "fireball": False, "quick_picks": "none"})
        self._changed()

    def _toggle_guide(self, expanded):
        self.guide.setVisible(expanded)
        self.guide_toggle.setText("Guide ▾" if expanded else "Guide ▸")

    def show_guide(self, panel):
        self._guide_panel = panel
        kind = panel.play_type.currentData()
        self.guide_title.setText(f"Panel {panel.letter}  ·  {panel.play_type.currentText()}")
        self.guide_example.setText(visual_example(panel.digits_text(), kind))
        self.guide_explanation.setText(PLAY_HELP.get(kind, ""))

    def _refresh_guide(self, *_):
        if hasattr(self, "_guide_panel"):
            self.show_guide(self._guide_panel)

    def _changed(self, *_):
        used = sum(p.enabled.isChecked() for p in self.panels)
        ready = sum(p.enabled.isChecked() and (p.mode() != "manual" or len(p.digits_text()) == 3) for p in self.panels)
        self.summary.setText(f"{ready} ready · {used - ready} incomplete · {5 - used} void")
        if hasattr(self, "progress"):
            self.progress.setValue(ready)
        if self.on_change:
            self.on_change()

    def global_options(self):
        return {'days': self.days.currentData(),
                'fireball': self.global_fireball.isChecked(),
                'quick_picks': self.global_qp.currentData()}

    def set_global_options(self, options):
        options = options or {}
        days = int(options.get('days', 1))
        if days not in range(1, 15):
            raise ValueError('DAYS must be between 1 and 14')
        qp = str(options.get('quick_picks', 'none'))
        if qp not in ('none', '5', '10'):
            raise ValueError('Global QP must be none, 5, or 10')
        self.days.setCurrentIndex(self.days.findData(days))
        self.global_fireball.setChecked(bool(options.get('fireball', False)))
        self.global_qp.setCurrentIndex(self.global_qp.findData(qp))

    def clear_all(self):
        for panel in self.panels:
            panel.reset()
        self.set_global_options({})

    def set_plays(self, plays):
        if len(plays) > 5:
            raise ValueError("Maximum five panels")
        self.clear_all()
        for panel, play in zip(self.panels, plays):
            panel.load_play(play)
        self._changed()

    def collect_plays(self):
        plays = []
        gap = False
        for panel in self.panels:
            if not panel.enabled.isChecked():
                gap = True
                continue
            if gap:
                raise ValueError(
                    "Panels must be filled consecutively from A to E.")
            try:
                play = panel.get_play()
            except ValueError as exc:
                raise ValueError(f"Panel {panel.letter}: {exc}") from exc
            if play is not None:
                plays.append(play)
        return plays
