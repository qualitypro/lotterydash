"""Additive consumer navigation; preserve existing workspace indices."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QProgressBar


def setup_steps(project):
    project = project or {}
    return (
        bool(project.get("name")),
        bool(project.get("scan")),
        bool(project.get("mapping")),
        bool(project.get("mapping") and project.get("mapping_approved")),
    )


def install_consumer_workspace(window):
    if hasattr(window, "_consumer_workspace"):
        return
    page = QWidget(window.tabs)
    window._consumer_workspace = page
    layout = QVBoxLayout(page)
    heading = QLabel("LotteryDash")
    heading.setObjectName("sectionTitle")
    layout.addWidget(heading)
    layout.addWidget(QLabel("Research. Prepare. Preview. Print."))
    status = QLabel()
    status.setWordWrap(True)
    layout.addWidget(status)
    progress = QProgressBar()
    progress.setRange(0, 4)
    progress.setFormat("Project setup: %v of %m steps")
    layout.addWidget(progress)
    readiness = QPushButton()
    readiness.setToolTip("Review project setup; this does not certify printer alignment.")
    window.centralWidget().layout().insertWidget(1, readiness)
    readiness.clicked.connect(lambda: window.tabs.setCurrentWidget(page))

    def button(label, callback):
        item = QPushButton(label)
        item.clicked.connect(lambda checked=False: callback())
        layout.addWidget(item)
        return item

    primary = button("Set up a new game", lambda: window.new_project_dialog())
    primary.setObjectName("primaryButton")
    button("Open existing project", lambda: window.open_project_dialog())
    steps = (
        ("Configure project", lambda: window.edit_game_setup()),
        ("Choose playslip scan", lambda: window.choose_scan()),
        ("Choose mapping draft", lambda: window.choose_mapping()),
        ("Review mapping", lambda: window.tabs.setCurrentIndex(2)),
    )
    controls = [(label, button(label, callback)) for label, callback in steps]
    play = button("Prepare numbers", lambda: window.tabs.setCurrentIndex(0))
    button("Preview and print proofs", lambda: window.tabs.setCurrentIndex(3))
    layout.addStretch()
    index = window.tabs.addTab(page, "Start")
    window.tabs.setTabToolTip(index, "Start or resume a project and review setup progress.")

    def refresh():
        project = window.project
        values = setup_steps(project)
        progress.setValue(sum(values))
        readiness.setText(f"Setup: {sum(values)}/4 · Review steps")
        status.setText(
            "Current project: " + str(project.get("name", "Unnamed"))
            if project else "Create or open a project to begin."
        )
        for (label, control), done in zip(controls, values):
            control.setText(("✓ " if done else "○ ") + label)
            control.setEnabled(bool(project))
        play.setEnabled(window.tabs.isTabEnabled(0))

    # Existing lifecycle implementations do not share a change signal yet.
    # Poll only this lightweight presentation until that contract is unified.
    timer = QTimer(page)
    timer.setInterval(250)
    timer.timeout.connect(refresh)
    timer.start()
    refresh()
    if window.project is None:
        window.tabs.setCurrentWidget(page)
