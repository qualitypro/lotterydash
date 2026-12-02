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
    from PySide6.QtWidgets import QMenuBar, QWidget, QHBoxLayout, QLabel, QToolButton, QSizePolicy
    from .magic_ticket_settings import load_settings
    from PySide6.QtWidgets import QSplitter, QScrollArea
    from PySide6.QtGui import QAction
    central = window.takeCentralWidget()
    splitter = QSplitter(Qt.Orientation.Vertical, window)
    splitter.setObjectName("methodologySplitter")
    splitter.setChildrenCollapsible(False)
    splitter.setHandleWidth(10)
    splitter.setStyleSheet("QSplitter#methodologySplitter::handle { background: #40516a; } QSplitter#methodologySplitter::handle:hover { background: #80b5ff; }")
    pane = QWidget(splitter)
    pane.setMinimumWidth(240)
    layout = QVBoxLayout(pane)
    layout.setContentsMargins(4, 2, 4, 4)
    title_layout = QHBoxLayout()
    title_layout.addWidget(QLabel("ƒ(x) Mathematical Methodology", pane))
    title_layout.addStretch()
    layout.addLayout(title_layout)
    browser = QTextBrowser(pane)
    browser.setMinimumHeight(0)
    browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
    layout.addWidget(browser, 1)
    layout.setSpacing(0)
    # The central layout's minimum size must not consume the splitter range.
    workspace = QScrollArea(splitter)
    workspace.setObjectName('methodologyWorkspaceViewport')
    workspace.setWidgetResizable(True)
    workspace.setFrameShape(QScrollArea.Shape.NoFrame)
    workspace.setMinimumSize(160, 180)
    workspace.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    workspace.setWidget(central)
    splitter.insertWidget(0, workspace)
    splitter.addWidget(pane)
    splitter.setOpaqueResize(True)
    splitter.handle(1).setToolTip('Drag to resize the mathematical methodology pane')
    splitter.setCollapsible(0, False)
    splitter.setCollapsible(1, False)
    splitter.setStretchFactor(0, 1)
    splitter.setStretchFactor(1, 0)
    window.setCentralWidget(splitter)
    def orient(orientation):
        splitter.setOrientation(orientation)
        extent = splitter.height() if orientation == Qt.Orientation.Vertical else splitter.width()
        size = 240 if orientation == Qt.Orientation.Vertical else 340
        splitter.setSizes([max(1, extent - size), size])
    action = QAction("Mathematical Methodology", window)
    action.setCheckable(True)
    action.setChecked(True)
    action.toggled.connect(pane.setVisible)
    for label, tip, callback in (
        ('↕', 'Place below workspace', lambda: orient(Qt.Orientation.Vertical)),
        ('↔', 'Place beside workspace', lambda: orient(Qt.Orientation.Horizontal)),
        ('×', 'Hide methodology', lambda: action.setChecked(False)),
    ):
        button = QToolButton(pane)
        button.setText(label)
        button.setToolTip(tip)
        button.clicked.connect(callback)
        title_layout.addWidget(button)
    # Keep the title bar visible at the smallest splitter position.
    def update_minimum():
        pane.setMinimumHeight(title_layout.minimumSize().height() + 6)
    update_minimum()
    def toggle_compact():
        if splitter.orientation() != Qt.Orientation.Vertical:
            orient(Qt.Orientation.Vertical)
        sizes = splitter.sizes()
        total = sum(sizes)
        minimum = pane.minimumHeight()
        if sizes[1] <= minimum + 4:
            desired = getattr(pane, '_expanded_height', 240)
        else:
            pane._expanded_height = sizes[1]
            desired = minimum
        splitter.setSizes([max(0, total - desired), desired])
    compact = QToolButton(pane)
    compact.setText('▁')
    compact.setToolTip('Minimize or restore methodology pane')
    compact.clicked.connect(toggle_compact)
    title_layout.insertWidget(title_layout.count() - 1, compact)
    update_minimum()
    splitter.handle(1).setToolTip('Drag down to minimize to the title bar; drag up to expand')
    window.methodology_dock = pane
    window.methodology_splitter = splitter
    QTimer.singleShot(0, lambda: orient(Qt.Orientation.Vertical))
    bars = window.findChildren(QMenuBar)
    menu = next((a.menu() for bar in bars for a in bar.actions()
                 if a.menu() and a.text().replace("&", "") == "View"), None)
    if menu is None:
        menu = (bars[0] if bars else window.menuBar()).addMenu("View")
    menu.addAction(action)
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
    timer = QTimer(pane)
    timer.setInterval(500)
    timer.timeout.connect(refresh)
    timer.start()
    refresh()
    return pane
