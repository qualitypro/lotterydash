"""Live visual proof against original scan; never sends printer jobs."""
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QBrush
from PySide6.QtWidgets import (QDockWidget, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QGraphicsView, QGraphicsScene, QDialog, QMessageBox)

from .calibrated_print import calibrated_positions, WIDTH, HEIGHT
from .calibrated_print import calibration_paths
from .slip_geometry import load_corners, _solve


class FitView(QGraphicsView):
    """Interactive ticket viewport: wheel zoom, hand pan, explicit Fit."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._fit = True
        self._ticket_rect = None
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def set_ticket_rect(self, rect):
        self._ticket_rect = rect
        if self._fit:
            self.fit_all()

    def showEvent(self, event):
        super().showEvent(event)
        if self._fit:
            QTimer.singleShot(0, self.fit_all)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit:
            self.fit_all()

    def fit_all(self):
        rect = self._ticket_rect
        if rect is None or rect.isEmpty() or self.viewport().width() < 2 or self.viewport().height() < 2:
            return
        self._fit = True
        self.resetTransform()
        self.fitInView(rect.adjusted(-rect.width()*.03, -rect.height()*.03,
                                     rect.width()*.03, rect.height()*.03),
                       Qt.AspectRatioMode.KeepAspectRatio)
        self.centerOn(rect.center())

    def zoom(self, factor):
        if factor <= 0:
            return
        self._fit = False
        self.scale(factor, factor)

    def actual_size(self):
        self._fit = False
        center = self.mapToScene(self.viewport().rect().center())
        self.resetTransform()
        self.centerOn(center)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta:
            self.zoom(1.15 ** (delta / 120.0))
            event.accept()
        else:
            super().wheelEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._fit = False
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self._ticket_rect is not None:
            self._fit = False
            self.centerOn(self._ticket_rect.center())
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


def slip_to_scan(u, v, corners):
    """Invert the scan-to-slip homography, including skew/perspective."""
    src = ((0., 0.), (1., 0.), (1., 1.), (0., 1.))
    dst = (corners.tl, corners.tr, corners.br, corners.bl)
    rows, rhs = [], []
    for (x, y), (a, b) in zip(src, dst):
        rows.append([x, y, 1, 0, 0, 0, -a*x, -a*y]); rhs.append(a)
        rows.append([0, 0, 0, x, y, 1, -b*x, -b*y]); rhs.append(b)
    h = _solve(rows, rhs)
    d = h[6]*u + h[7]*v + 1
    if abs(d) < 1e-12:
        raise ValueError('Invalid inverse scan transform')
    return (h[0]*u+h[1]*v+h[2])/d, (h[3]*u+h[4]*v+h[5])/d


def live_fields(editor):
    """Include completed digits even when other rows are incomplete."""
    fields = set()
    type_map = {'straight':'str', 'box':'box', 'straight_box':'str-box',
                'combo':'combo', 'front_pair':'front-pair', 'back_pair':'back-pair'}
    draw_map = {'midday':'mid', 'evening':'eve', 'both':'both'}
    for letter, panel in zip('abcde', editor.panels):
        if not panel.enabled.isChecked():
            continue
        mode = panel.mode()
        if mode == 'void':
            fields.add(f'{letter}.num.VOID')
            continue
        if mode == 'qp':
            fields.add(f'{letter}.num.QP')
        else:
            digits = panel.digits_text()
            for index, digit in enumerate(digits[:3], 1):
                if digit in '0123456789':
                    fields.add(f'{letter}.num.col{index}.{digit}')
        typ = type_map.get(panel.play_type.currentData())
        draw = draw_map.get(panel.draw.currentData())
        amount = panel.amount.currentData()
        if typ: fields.add(f'{letter}.type.{typ}')
        if draw: fields.add(f'{letter}.draw-time.{draw}')
        if amount in ('1.00','0.50'):
            fields.add(f'{letter}.amount.{"1-dollar" if amount == "1.00" else "half-dollar"}')
    options = editor.global_options()
    days = int(options.get('days') or 1)
    if 2 <= days <= 14: fields.add(f'global.days.{days}')
    if options.get('fireball'): fields.add('global.fireball')
    qp = str(options.get('quick_picks', 'none'))
    if qp in ('5','10'): fields.add(f'global.quick-picks.{qp}-dollar')
    return fields


# LOTTERYDASH_05F_ALIGNMENT
# Preview-only offsets; printing calibration is unchanged.
def _alignment_file():
    return Path.home() / ".config" / "lotterydash" / "live-preview-alignment.json"


def _load_alignment():
    import json
    try:
        raw = json.loads(_alignment_file().read_text())
        if not isinstance(raw, dict):
            return {}
        return {
            str(k): [float(v[0]), float(v[1])]
            for k, v in raw.items()
            if k in ("all", "a", "b", "c", "d", "e", "global")
            and isinstance(v, list) and len(v) == 2
        }
    except (OSError, ValueError, TypeError, IndexError):
        return {}


def _save_alignment(data):
    import json
    path = _alignment_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


class PreviewPanel(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.host_window = window
        self.scene = QGraphicsScene(self)
        self.view = FitView(self)
        self.view.setScene(self.scene)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(3,3,3,3)
        layout.setSpacing(3)
        header = QHBoxLayout()
        title = QLabel('Live playslip · Pass 7')
        title.setStyleSheet('font-weight: 700;')
        header.addWidget(title)
        header.addStretch()
        enlarge = QPushButton('Expand')
        enlarge.clicked.connect(self.open_large)
        header.addWidget(enlarge)
        layout.addLayout(header)
        layout.addWidget(self.view, 1)
        buttons = QHBoxLayout()
        for label, callback in (('−', lambda: self.view.zoom(0.8)),
                                ('Fit', self.view.fit_all),
                                ('100%', self.view.actual_size),
                                ('+', lambda: self.view.zoom(1.25))):
            b = QPushButton(label)
            b.setMaximumWidth(46)
            b.clicked.connect(callback)
            buttons.addWidget(b)
        buttons.addStretch()
        layout.addLayout(buttons)
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

        self._alignment = _load_alignment()

        adjust = QHBoxLayout()
        self.alignment_group = QComboBox(self)

        for key, name in [
            ("all", "All marks"),
            ("a", "Panel A"),
            ("b", "Panel B"),
            ("c", "Panel C"),
            ("d", "Panel D"),
            ("e", "Panel E"),
            ("global", "Global"),
        ]:
            self.alignment_group.addItem(name, key)

        adjust.addWidget(self.alignment_group, 2)

        self.align_x = QDoubleSpinBox(self)
        self.align_y = QDoubleSpinBox(self)

        for spin in (self.align_x, self.align_y):
            spin.setRange(-150, 150)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            adjust.addWidget(spin, 1)

        self.alignment_group.currentIndexChanged.connect(
            self._load_alignment_controls
        )
        self.align_x.valueChanged.connect(self._save_alignment_controls)
        self.align_y.valueChanged.connect(self._save_alignment_controls)

        layout.addLayout(adjust)
        self._load_alignment_controls()

        self.note = QLabel('Visual proof only · no printing')
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self._pending = False
        self._image = None
        self._points = None
        self._scan_path = None
        self._project_key = None
        self.refresh()

    def schedule(self, *_):
        if not self._pending:
            self._pending = True
            QTimer.singleShot(0, self._scheduled_refresh)

    def _scheduled_refresh(self):
        self._pending = False
        self.refresh()

    def _source(self):
        root = Path(__file__).resolve().parents[2]
        project = getattr(self.host_window, 'project', None) or {}
        specified = project.get('scan')
        if specified:
            return Path(specified)
        return root / 'images' / 'pick3-playslip.png'

    def _load_alignment_controls(self, *_):
        key = self.alignment_group.currentData()
        x, y = self._alignment.get(key, [0.0, 0.0])

        self.align_x.blockSignals(True)
        self.align_y.blockSignals(True)

        self.align_x.setValue(x)
        self.align_y.setValue(y)

        self.align_x.blockSignals(False)
        self.align_y.blockSignals(False)

    def _save_alignment_controls(self, *_):
        key = self.alignment_group.currentData()
        self._alignment[key] = [
            self.align_x.value(),
            self.align_y.value(),
        ]
        _save_alignment(self._alignment)
        self.refresh()

    def _field_offset(self, field):
        group = str(field).split(".", 1)[0].lower()
        if group not in ("a", "b", "c", "d", "e"):
            group = "global"

        ax, ay = self._alignment.get("all", [0.0, 0.0])
        gx, gy = self._alignment.get(group, [0.0, 0.0])

        return ax + gx, ay + gy

    def refresh(self):
        try:
            project = getattr(self.host_window, 'project', None)
            key = (id(project), str((project or {}).get('scan')), str((project or {}).get('mapping')))
            if key != self._project_key:
                self._project_key = key
                self._scan_path = None
                self._points = None
                self._image = None
                self.scene.clear()
                self.view._ticket_rect = None
                self.view._fit = True
            if not project:
                self.scene.clear()
                self.note.setText('Select a project to preview its playslip.')
                return
            path = self._source()
            if not path.is_file():
                raise FileNotFoundError(f'Playslip scan missing: {path}')
            if path != self._scan_path:
                pix = QPixmap(str(path))
                if pix.isNull():
                    raise ValueError(f'Cannot load scan image: {path}')
                self._image = pix
                self._scan_path = path
            if self._points is None:
                positions = calibrated_positions()  # validates Pass 7 profile and hash
                _, corners_path, _ = calibration_paths()
                corners = load_corners(corners_path)
                self._points = {}
                for field, (x, y) in positions.items():
                    u, v = x / WIDTH, 1 - y / HEIGHT
                    sx, sy = slip_to_scan(u, v, corners)
                    self._points[field] = (sx, sy)
            self.scene.clear()
            self.scene.addPixmap(self._image)
            width, height = self._image.width(), self._image.height()
            # Physical square side 1.7mm; approximate screen footprint based on
            # scanned slip extent rather than incorrectly treating pixels as mm.
            corners = load_corners(calibration_paths()[1])
            px_per_mm_x = abs(corners.tr[0]-corners.tl[0]) * width / 82.55
            px_per_mm_y = abs(corners.bl[1]-corners.tl[1]) * height / 215.9
            side = max(2., 1.7 * min(px_per_mm_x, px_per_mm_y))
            fields = live_fields(self.host_window.panel_editor)
            painter_pen = QPen(Qt.PenStyle.NoPen)
            for field in sorted(fields):
                if field not in self._points:
                    raise ValueError(f'Unmapped selected field: {field}')
                x, y = self._points[field]
                offset_x, offset_y = self._field_offset(field)
                item = self.scene.addRect(x*width+offset_x-side/2, y*height+offset_y-side/2,
                                          side, side, painter_pen, QBrush(QColor('#101820')))
                item.setToolTip(field)
            # Oversized scene bounds permit hand-panning even when fitted.
            # Actual ticket remains the fit target, not the oversized scene.
            from PySide6.QtCore import QRectF
            self.scene.setSceneRect(-2*width, -2*height, 5*width, 5*height)
            self.view.set_ticket_rect(QRectF(0, 0, width, height))
            self.note.setText(f'{len(fields)} selected marks · Live · Double-click to enlarge')
        except Exception as exc:
            self.scene.clear()
            self.view._ticket_rect = None
            self.note.setText('Preview unavailable: ' + str(exc))

    def open_large(self):
        dialog = QDialog(self.host_window)
        dialog.setWindowTitle('LotteryDash — Full Playslip Preview')
        dialog.resize(640, 850)
        layout = QVBoxLayout(dialog)
        view = FitView(dialog)
        view.setScene(self.scene)
        if self._image is not None:
            from PySide6.QtCore import QRectF
            view.set_ticket_rect(QRectF(0, 0, self._image.width(), self._image.height()))
        layout.addWidget(view)
        # LOTTERYDASH_05F_EXPANDED_R3
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

        alignment_bar = QHBoxLayout()
        alignment_bar.addWidget(QLabel("Align:", dialog))

        expanded_group = QComboBox(dialog)
        for key, name in [
            ("all", "All marks"),
            ("a", "Panel A"),
            ("b", "Panel B"),
            ("c", "Panel C"),
            ("d", "Panel D"),
            ("e", "Panel E"),
            ("global", "Global"),
        ]:
            expanded_group.addItem(name, key)

        alignment_bar.addWidget(expanded_group, 2)

        alignment_bar.addWidget(QLabel("X:", dialog))
        expanded_x = QDoubleSpinBox(dialog)
        alignment_bar.addWidget(expanded_x, 1)

        alignment_bar.addWidget(QLabel("Y:", dialog))
        expanded_y = QDoubleSpinBox(dialog)
        alignment_bar.addWidget(expanded_y, 1)

        for spin in (expanded_x, expanded_y):
            spin.setRange(-150, 150)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            spin.setSuffix(" px")

        def load_expanded(*_):
            key = expanded_group.currentData()
            x, y = self._alignment.get(key, [0.0, 0.0])

            expanded_x.blockSignals(True)
            expanded_y.blockSignals(True)

            expanded_x.setValue(x)
            expanded_y.setValue(y)

            expanded_x.blockSignals(False)
            expanded_y.blockSignals(False)

        def save_expanded(*_):
            key = expanded_group.currentData()

            self._alignment[key] = [
                expanded_x.value(),
                expanded_y.value(),
            ]

            _save_alignment(self._alignment)
            self._load_alignment_controls()
            self.refresh()

        expanded_group.currentIndexChanged.connect(load_expanded)
        expanded_x.valueChanged.connect(save_expanded)
        expanded_y.valueChanged.connect(save_expanded)

        load_expanded()
        layout.addLayout(alignment_bar)

        controls = QHBoxLayout()
        for label, fn in (('−', lambda: view.zoom(0.8)), ('Fit', view.fit_all),
                          ('100%', view.actual_size),
                          ('+', lambda: view.zoom(1.25))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            controls.addWidget(b)
        layout.addLayout(controls)
        QTimer.singleShot(0, view.fit_all)
        dialog.exec()


def install(window):
    if hasattr(window, 'live_playslip_preview'):
        return
    dock = QDockWidget('Live Playslip', window)
    dock.setObjectName('livePlayslipDock')
    dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable |
                     QDockWidget.DockWidgetFeature.DockWidgetFloatable)
    panel = PreviewPanel(window)
    dock.setWidget(panel)
    window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    dock.setMinimumWidth(220)
    dock.resize(320, 620)
    def fit_visible(visible):
        if visible:
            panel.schedule()
            QTimer.singleShot(0, panel.view.fit_all)
    dock.visibilityChanged.connect(fit_visible)
    QTimer.singleShot(0, lambda: window.resizeDocks([dock], [320], Qt.Orientation.Horizontal))
    window.live_playslip_preview = panel
    window.live_playslip_dock = dock
    editor = window.panel_editor
    previous = editor.on_change
    def notify():
        if previous: previous()
        panel.schedule()
    editor.on_change = notify
    window.game_selector.currentIndexChanged.connect(panel.schedule)
    # Scan/project changes go through this existing method.
    old_refresh = window._refresh_project_status
    def refresh_status(*args, **kwargs):
        result = old_refresh(*args, **kwargs)
        panel.schedule()
        return result
    window._refresh_project_status = refresh_status
    panel.schedule()
