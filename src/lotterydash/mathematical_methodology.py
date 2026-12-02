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
