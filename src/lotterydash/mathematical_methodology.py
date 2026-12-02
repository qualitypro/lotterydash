"""Mathematical methodology for the historical ranking engine."""
from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser, QDialogButtonBox

HTML = """<h1>Mathematical Methodology</h1>
<p>Historical statistics describe past drawings; they do not predict independent future drawings.</p>
<h2>1. Normal frequency</h2>
<p>C(c) = ∑<sub>i=1</sub><sup>N</sup> 𝟙(x<sub>i</sub> = c)</p>
<p>F(c) = C(c) / N</p>
<p>N is the number of qualifying drawings, x<sub>i</sub> is the observed combination, and the indicator is one for a match, zero otherwise. Each drawing contributes equally.</p>
<h2>2. Exponential recency weighting</h2>
<p>a<sub>i</sub> = (t<sub>ref</sub> − t<sub>i</sub>) / 365.2425</p>
<p>w<sub>i</sub> = 2<sup>−aᵢ/H</sup></p>
<p>C<sub>w</sub>(c) = ∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub> 𝟙(x<sub>i</sub> = c)</p>
<p>F<sub>w</sub>(c) = C<sub>w</sub>(c) / ∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub></p>
<p>H is the half-life in years; t is a date measured in days. The reference date is the selected end date for Magic Ticket. At ages 0, H, 2H and 3H the weights are 1, 0.5, 0.25 and 0.125. Equal weighting uses w = 1.</p>
<h2>3. Any-order grouping</h2>
<p>g(c) = sort(c)</p>
<p>B(g) = ∑<sub>c: g(c)=g</sub> C<sub>w</sub>(c)</p>
<p>Rank groups by total weighted count, then choose an observed ordering with the highest weighted count within each group. This does not change the generated Straight play into a Box play.</p>
<h2>4. Positional ranking</h2>
<p>p<sub>j</sub>(d) = [∑<sub>i</sub> w<sub>i</sub> 𝟙(x<sub>ij</sub> = d)] / ∑<sub>i</sub> w<sub>i</sub></p>
<p>S(c) = ∏<sub>j=1</sub><sup>3</sup> p<sub>j</sub>(c<sub>j</sub>)</p>
<p>Rank by the product of historical positional shares. This is an independence-model score, not a calibrated winning probability. It can generate combinations never observed in the sample.</p>
<h2>5. Effective sample size</h2>
<p>N<sub>eff</sub> = (∑<sub>i</sub> w<sub>i</sub>)² / ∑<sub>i</sub> w<sub>i</sub>²</p>
<p>Measures concentration of weights; zero for an empty or zero-weight sample. Equal weighting gives N.</p>
<h2>6. Fair-draw baseline</h2>
<p>P(c) = 1 / 10³ = 0.001 = 0.1%</p>
<p>All exact combinations have equal probability in a fair independent Pick 3 draw. Historical ranking does not establish an advantage.</p>"""

def show_methodology(parent):
    dialog = QDialog(parent)
    dialog.setWindowTitle("Mathematical Methodology")
    dialog.resize(760, 720)
    layout = QVBoxLayout(dialog)
    browser = QTextBrowser(dialog)
    browser.setHtml(HTML)
    layout.addWidget(browser)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()


def install_methodology_dock(window):
    """Keep a separate, context-sensitive mathematical reference visible."""
    from html import escape
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QDockWidget, QMenuBar, QWidget, QHBoxLayout, QLabel, QToolButton, QSizePolicy
    from .magic_ticket_settings import load_settings
    dock = QDockWidget("ƒ(x) Mathematical Methodology", window)
    dock.setObjectName("mathematicalMethodologyDock")
    dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea |
                         Qt.DockWidgetArea.BottomDockWidgetArea)
    browser = QTextBrowser(dock)
    browser.setMinimumWidth(240)
    browser.setMinimumHeight(120)
    browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    window.setStyleSheet(window.styleSheet() + '''
        QMainWindow::separator { background: #40516a; width: 9px; height: 9px; }
        QMainWindow::separator:hover { background: #80b5ff; }
    ''')
    dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
    # Explicit docking controls avoid accidental floating during vertical resizing.
    titlebar = QWidget(dock)
    title_layout = QHBoxLayout(titlebar)
    title_layout.setContentsMargins(8, 2, 4, 2)
    title_layout.addWidget(QLabel('ƒ(x) Mathematical Methodology', titlebar))
    title_layout.addStretch()
    class ResizeGrip(QLabel):
        def __init__(self, parent):
            super().__init__('⠿ Resize', parent)
            self.setMinimumWidth(76)
            self.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.setStyleSheet('background: #344155; padding: 4px; border-radius: 4px;')
            self.setToolTip('Drag to resize the methodology pane')
            self.origin = None
            self.update_cursor()
        def update_cursor(self, *_):
            self.setCursor(Qt.CursorShape.SizeHorCursor if window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea else Qt.CursorShape.SizeVerCursor)
        def mousePressEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                self.origin = event.globalPosition()
                self.horizontal = window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
                self.initial = dock.width() if self.horizontal else dock.height()
                event.accept()
            else:
                super().mousePressEvent(event)
        def mouseMoveEvent(self, event):
            if self.origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
                delta = self.origin - event.globalPosition()
                extent = window.width() if self.horizontal else window.height()
                size = max(240 if self.horizontal else 150, min(int(extent * .8), self.initial + int(delta.x() if self.horizontal else delta.y())))
                window.resizeDocks([dock], [size], Qt.Orientation.Horizontal if self.horizontal else Qt.Orientation.Vertical)
                event.accept()
            else:
                super().mouseMoveEvent(event)
        def mouseReleaseEvent(self, event):
            self.origin = None
            event.accept()
    grip = ResizeGrip(titlebar)
    title_layout.addWidget(grip)
    dock.dockLocationChanged.connect(grip.update_cursor)
    def move_to(area):
        window.addDockWidget(area, dock)
        dock.show()
        orientation = Qt.Orientation.Vertical if area == Qt.DockWidgetArea.BottomDockWidgetArea else Qt.Orientation.Horizontal
        window.resizeDocks([dock], [240 if orientation == Qt.Orientation.Vertical else 340], orientation)
    def adjust_size(delta):
        horizontal = window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
        extent = window.width() if horizontal else window.height()
        current = dock.width() if horizontal else dock.height()
        size = max(240 if horizontal else 150, min(int(extent * .8), current + delta))
        window.resizeDocks([dock], [size], Qt.Orientation.Horizontal if horizontal else Qt.Orientation.Vertical)
    for label, tip, callback in (
        ('↕', 'Dock at bottom', lambda: move_to(Qt.DockWidgetArea.BottomDockWidgetArea)),
        ('↔', 'Dock at right', lambda: move_to(Qt.DockWidgetArea.RightDockWidgetArea)),
        ('+', 'Increase pane size', lambda: adjust_size(80)),
        ('−', 'Decrease pane size', lambda: adjust_size(-80)),
        ('×', 'Hide methodology', dock.hide),
    ):
        button = QToolButton(titlebar)
        button.setText(label)
        button.setToolTip(tip)
        button.clicked.connect(callback)
        title_layout.addWidget(button)
    dock.setTitleBarWidget(titlebar)
    dock.setWidget(browser)
    window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
    QTimer.singleShot(0, lambda: window.resizeDocks([dock], [240], Qt.Orientation.Vertical))
    window.methodology_dock = dock
    bars = window.findChildren(QMenuBar)
    menu = next((a.menu() for bar in bars for a in bar.actions()
                 if a.menu() and a.text().replace("&", "") == "View"), None)
    if menu is None:
        menu = (bars[0] if bars else window.menuBar()).addMenu("View")
    menu.addAction(dock.toggleViewAction())
    last = None
    def refresh(*_):
        nonlocal last
        index = window.tabs.currentIndex()
        project = getattr(window, "project", None)
        options = load_settings() if index == 0 and project else {}
        key = (index, bool(project), tuple(sorted(options.items())))
        if key == last:
            return
        last = key
        title = escape(window.tabs.tabText(index))
        if index == 0 and project and project.get("game") == "pick3":
            strategy = options["ranking"]
            weighting = options["weighting"]
            equation = {
                "exact": "C<sub>w</sub>(c) = ∑ w<sub>i</sub> 𝟙(x<sub>i</sub> = c)",
                "box": "B(g) = ∑<sub>c: sort(c)=g</sub> C<sub>w</sub>(c)",
                "position": "S(c) = ∏<sub>j=1</sub><sup>3</sup> p<sub>j</sub>(c<sub>j</sub>)",
            }[strategy]
            weight = ("w<sub>i</sub> = 1" if weighting == "unweighted" else
                      f"w<sub>i</sub> = 2<sup>−aᵢ/{options['half_life']:g}</sup>")
            browser.setHtml(f"<h2>{title} — Magic Ticket</h2>"
                            f"<p><b>Configured ranking:</b> {escape(strategy)}</p>"
                            f"<p style='font-size:18pt'>{equation}</p>"
                            f"<p style='font-size:18pt'>{weight}</p>"
                            f"<p>Historical range: {escape(options['start'])} to "
                            f"{escape(options['end'] or 'today')}; "
                            f"calendar: {escape(options['calendar'])}; "
                            f"session: {escape(options['session'])}.</p>"
                            "<p>Configured equations, not a report of a completed calculation.</p>" + HTML)
        else:
            browser.setHtml(f"<h2>{title}</h2><p>No verified mathematical methodology "
                            "is registered for this workspace yet.</p>")
    window.tabs.currentChanged.connect(refresh)
    timer = QTimer(dock)
    timer.setInterval(500)
    timer.timeout.connect(refresh)
    timer.start()
    refresh()
    return dock
