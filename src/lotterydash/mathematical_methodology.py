"""Mathematical methodology for the historical ranking engine."""
from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser, QDialogButtonBox

HTML = """<h1>Mathematical Methodology</h1>
<p><b>Purpose.</b> LotteryDash summarizes recorded Pick 3 drawings and ranks candidate numbers using explicitly selected statistical rules. These are descriptive statistics, not forecasts. All numerical examples below are illustrative, not live database results.</p>
<h2>1. Define the historical sample before calculating</h2>
<p>Let N be the number of qualifying drawings, indexed by i = 1, …, N. Each drawing has a calendar date t<sub>i</sub>, a midday or evening session, and an ordered three-digit outcome x<sub>i</sub> = (x<sub>i1</sub>, x<sub>i2</sub>, x<sub>i3</sub>). Each digit belongs to {0, …, 9}; leading zeros are meaningful. The same date and session must not occur twice in the input.</p>
<p>Magic Ticket restricts the sample to the inclusive historical start and end dates, selected sessions, and the main-window target month and day across historical years, not the future target year. No independent calendar override is used. The historical cutoff cannot exceed today's date. A February 29 filter only matches recorded leap-day drawings. Missing drawings are not counted as zero-valued outcomes.</p>
<h2>2. Ordinary frequency consolidation (equal weighting)</h2>
<p style="font-size:18pt">C(c) = ∑<sub>i=1</sub><sup>N</sup> 𝟙(x<sub>i</sub> = c)</p>
<p style="font-size:18pt">F(c) = C(c) / N</p>
<p><b>Definitions:</b> c is the candidate ordered combination, C(c) is its integer occurrence count, F(c) is its dimensionless relative frequency, and 𝟙 is the indicator function: 1 when its condition is true, otherwise 0. The summation symbol ∑ means add the indicated quantity over every qualifying drawing.</p>
<p><b>Procedure:</b> Compare each historical outcome with c, add one for each exact match, then divide by the total number of qualifying drawings. Every observation has identical influence regardless of age. For an empty sample the engine reports zero shares, not an estimated probability.</p>
<p><b>Example:</b> Suppose four drawings contain 007, 123, 123, 007. Both combinations have C = 2 and F = 2/4 = 0.5 (50%). This means each appeared in half of this tiny illustrative sample; it does not mean either has a 50% chance in the next draw.</p>
<h2>3. Age and exponential recency weighting</h2>
<p style="font-size:18pt">a<sub>i</sub> = (t<sub>ref</sub> − t<sub>i</sub>) / 365.2425</p>
<p style="font-size:18pt">w<sub>i</sub> = 2<sup>−aᵢ/H</sup></p>
<p><b>Definitions:</b> t<sub>ref</sub> is the historical cutoff date, not the future drawing target. Date subtraction yields elapsed days; 365.2425 is the average Gregorian year length in days. a<sub>i</sub> is the age in years, H is the user-selected half-life in years (0.1–100), and w<sub>i</sub> is a dimensionless contribution weight.</p>
<p><b>Procedure:</b> Calculate the elapsed days, convert to years, divide by the half-life, negate the result and raise 2 to that power. The negative exponent causes older observations to contribute less. At age zero the weight is 1. At each additional half-life the weight halves. Equal weighting bypasses this calculation and assigns 1 to every observation.</p>
<p><b>Example:</b> With H = 10 years, ages 0, 10, 20 and 30 years produce weights 1, 0.5, 0.25 and 0.125 respectively. A 20-year-old drawing contributes one quarter as much as a drawing at the reference date. Smaller H emphasizes recent observations more strongly; larger H makes weights more nearly equal. This is a chosen analytical preference, not evidence that older outcomes are less predictive.</p>
<h2>4. Weighted count and normalized historical share</h2>
<p style="font-size:18pt">W = ∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub></p>
<p style="font-size:18pt">C<sub>w</sub>(c) = ∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub> 𝟙(x<sub>i</sub> = c)</p>
<p style="font-size:18pt">F<sub>w</sub>(c) = C<sub>w</sub>(c) / W</p>
<p><b>Definitions:</b> W is total drawing weight, C<sub>w</sub> is the sum of weights of matching drawings (not an integer count), and F<sub>w</sub> is the fraction of all historical weight assigned to c. For W = 0 the engine returns zero shares.</p>
<p><b>Worked comparison:</b> Assign the four outcomes from section 2 weights 1, 0.5, 0.25, 0.125 in that order. W = 1.875. For 007, C<sub>w</sub> = 1 + 0.125 = 1.125, so F<sub>w</sub> = 60%. For 123, C<sub>w</sub> = 0.5 + 0.25 = 0.75, so F<sub>w</sub> = 40%. Both had identical raw counts, but recency weighting ranks 007 higher. These percentages describe the weighted sample only.</p>
<p><b>Ranking:</b> Magic Ticket exact mode sorts observed combinations by descending weighted count, then descending raw count, then ascending three-character combination for ties. Normalizing by a common positive W does not change this ordering.</p>
<h2>5. Any-order (Box grouping) analysis</h2>
<p style="font-size:18pt">g(c) = sort(c)</p>
<p style="font-size:18pt">B(g) = ∑<sub>c: g(c)=g</sub> C<sub>w</sub>(c)</p>
<p><b>Definitions:</b> g is the canonical sorted digit string, sort preserves repeated digits, and B(g) is the combined weighted count of every observed ordering belonging to that group. The subscript under ∑ restricts the sum to combinations with the same sorted digits.</p>
<p><b>Example:</b> If 123 has weighted count 0.8, 321 has 0.6 and 213 has 0.4, their common group 123 has B = 1.8. A group with three distinct digits has six possible orderings, a double has three, and a triple has one. Group totals are not adjusted for this difference in group size.</p>
<p><b>Magic Ticket:</b> Rank groups by descending B, then choose an observed ordering with the greatest individual weighted count; ties use ascending combination text. The example selects 123 as the representative ordering. The generated ticket remains a Straight play, not a Box wager.</p>
<h2>6. Individual digit consolidation</h2>
<p style="font-size:18pt">D<sub>w</sub>(d) = ∑<sub>i=1</sub><sup>N</sup> ∑<sub>j∈J</sub> w<sub>i</sub> 𝟙(x<sub>ij</sub> = d)</p>
<p style="font-size:18pt">F<sub>D</sub>(d) = D<sub>w</sub>(d) / (|J| W)</p>
<p><b>Definitions:</b> d is a digit from 0 through 9, J is the selected set of digit positions, j is a position index, |J| is the number of selected positions, and x<sub>ij</sub> is the digit in position j of drawing i. Each occurrence counts separately, including repeated digits.</p>
<p><b>Example:</b> With equal weights and all positions selected, drawings 007 and 123 provide six digit occurrences. Zero occurs twice, so its share is 2/6 = 33.33%. The historical digit tool ranks by weighted count, then raw count, then digit label. Its top-three distinct digits are not the same as the top-ranked ordered combination. This pooled calculation is not the positional Magic Ticket strategy.</p>
<h2>7. Position-specific frequencies and combination score</h2>
<p style="font-size:18pt">p<sub>j</sub>(d) = [∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub> 𝟙(x<sub>ij</sub> = d)] / W</p>
<p style="font-size:18pt">S(c) = ∏<sub>j=1</sub><sup>3</sup> p<sub>j</sub>(c<sub>j</sub>)</p>
<p><b>Definitions:</b> p<sub>j</sub>(d) is the weighted relative frequency of digit d at exactly position j. c<sub>j</sub> is the candidate's digit at that position. The product symbol ∏ means multiply the three position-specific shares. S(c) is a dimensionless independence-model ranking score.</p>
<p><b>Procedure:</b> Build three separate frequency distributions, one for each position. Evaluate all 1,000 ordered combinations, excluding those with any zero positional share. Multiply the three shares and rank descending by the product, breaking ties by ascending combination text.</p>
<p><b>Example:</b> If p<sub>1</sub>(0) = 0.20, p<sub>2</sub>(0) = 0.15 and p<sub>3</sub>(7) = 0.10, then S(007) = 0.20 × 0.15 × 0.10 = 0.003. This score combines marginal frequencies, not the actual observed joint frequency of 007. A combination may receive a positive score even if it never appeared in the sample. The multiplication assumes positional independence for modeling purposes; it is not a calibrated winning probability.</p>
<h2>8. Effective sample size</h2>
<p style="font-size:18pt">N<sub>eff</sub> = (∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub>)² / ∑<sub>i=1</sub><sup>N</sup> w<sub>i</sub>²</p>
<p><b>Definitions:</b> N<sub>eff</sub> measures the concentration of drawing weights in equivalent equally weighted observations. Square the total weight and divide by the sum of individual squared weights. The implementation scales weights by their maximum before squaring for numerical stability; this leaves the ratio unchanged.</p>
<p><b>Example:</b> For weights 1, 0.5, 0.25 and 0.125, the numerator is 3.515625 and denominator is 1.328125, giving N<sub>eff</sub> ≈ 2.65 rather than N = 4. Equal positive weights yield N<sub>eff</sub> = N; empty or zero-weight samples yield zero. This diagnostic does not measure predictive accuracy and is not used directly to rank Magic Ticket candidates.</p>
<h2>9. Ticket construction and fair-draw baseline</h2>
<p>Magic Ticket processes panels A–E in order, using each panel's selected historical session filter or the configured session override. It selects the highest remaining ranked candidate; when uniqueness is enabled, previously selected exact numbers are excluded, and Box ranking additionally excludes previously selected groups. This is sequential greedy selection, not global optimization. The generated plays are Straight with the configured wager and existing draw selections. If insufficient eligible candidates exist, generation reports an error before replacing the ticket.</p>
<p style="font-size:18pt">P(c) = 1 / 10³ = 0.001 = 0.1%</p>
<p>Under the fair independent uniform Pick 3 model, each of the 1,000 ordered combinations has the same probability per drawing. Historical frequency, recency weights, grouping and positional scores do not change this baseline. A high historical rank is not evidence of improved future odds. No significance test, confidence interval, or out-of-sample predictive validation is performed by these ranking methods.</p>
<p><b>Implementation reference:</b> historical_intelligence.py (filtering, weights, frequency aggregation, effective sample size); magic_ticket.py (candidate ranking and panel selection).</p>"""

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
        control = getattr(window.panel_editor, 'magic_ticket_target_date', None)
        target = control.date().toString('yyyy-MM-dd') if control is not None else 'Unavailable'
        key = (index, bool(project), target, tuple(sorted(options.items())))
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
                            f"target drawing date: {escape(target)} (month/day matching); "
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
