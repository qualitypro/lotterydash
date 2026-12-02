"""Consumer overview and contextual navigation."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QLabel, QPushButton, QProgressBar, QFrame, QDockWidget)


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
    layout.setContentsMargins(32, 28, 32, 24)
    layout.setSpacing(16)
    heading = QLabel("Your workspace")
    heading.setObjectName("overviewHeading")
    layout.addWidget(heading)
    status = QLabel()
    status.setWordWrap(True)
    status.setObjectName("mutedLabel")
    layout.addWidget(status)

    def button(label, callback, parent_layout, primary=False):
        item = QPushButton(label)
        item.setMinimumHeight(34)
        if primary:
            item.setObjectName("primaryButton")
        item.clicked.connect(lambda checked=False: callback())
        parent_layout.addWidget(item)
        return item

    actions = QHBoxLayout()
    button("New project", lambda: window.new_project_dialog(), actions, True)
    button("Open project", lambda: window.open_project_dialog(), actions)
    actions.addStretch()
    layout.addLayout(actions)
    card = QFrame()
    card.setObjectName("overviewCard")
    setup = QVBoxLayout(card)
    setup.setContentsMargins(20, 16, 20, 16)
    setup.setSpacing(10)
    title = QLabel("Project setup")
    title.setObjectName("sectionTitle")
    setup.addWidget(title)
    progress = QProgressBar()
    progress.setRange(0, 4)
    progress.setFormat("%v of %m steps")
    setup.addWidget(progress)
    steps = (
        ("Configure project", lambda: window.edit_game_setup()),
        ("Import playslip scan", lambda: window.choose_scan()),
        ("Select mapping", lambda: window.choose_mapping()),
        ("Review mapping", lambda: window.tabs.setCurrentIndex(2)),
    )
    controls = []
    for label, callback in steps:
        row = QHBoxLayout()
        marker = QLabel()
        marker.setMinimumWidth(24)
        row.addWidget(marker)
        row.addWidget(QLabel(label), 1)
        control = button("Open", callback, row)
        controls.append((marker, control))
        setup.addLayout(row)
    shortcuts = QHBoxLayout()
    play = button("Prepare numbers", lambda: window.tabs.setCurrentIndex(0), shortcuts, True)
    preview = button("Preview playslip", lambda: window.tabs.setCurrentIndex(1), shortcuts)
    proof = button("Review & print", lambda: window.tabs.setCurrentIndex(3), shortcuts)
    shortcuts.addStretch()
    layout.addLayout(shortcuts)
    next_action = QLabel()
    next_action.setWordWrap(True)
    layout.addWidget(next_action)
    details = QPushButton("Show setup details")
    details.setCheckable(True)
    details.toggled.connect(card.setVisible)
    details.toggled.connect(lambda checked: details.setText(
        "Hide setup details" if checked else "Show setup details"))
    layout.addWidget(details, alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(card)
    card.hide()
    layout.addStretch()
    index = window.tabs.addTab(page, "Overview")
    readiness = QPushButton()
    readiness.setObjectName("setupShortcut")
    readiness.setToolTip("Setup metadata only; printer alignment is not certified.")
    window.centralWidget().layout().insertWidget(1, readiness)
    def review_setup():
        window.tabs.setCurrentWidget(page)
        details.setChecked(True)

    readiness.clicked.connect(review_setup)

    def refresh():
        project = window.project
        values = setup_steps(project)
        progress.setValue(sum(values))
        readiness.setText(f"Project setup  ·  {sum(values)}/4  ·  Review")
        status.setText("Current project: " + str(project.get("name", "Unnamed"))
                       if project else "Create or open a project to begin.")
        for (marker, control), done in zip(controls, values):
            marker.setText("✓" if done else "○")
            control.setText("Review" if done else "Set up")
            control.setEnabled(bool(project))
        active = bool(project)
        supported = active and project.get("game") == "pick3"
        # Project-dependent pages retain their original indices.
        if not active and window.tabs.currentIndex() in (0, 1, 2, 3, 4):
            window.tabs.setCurrentWidget(page)
        for tab_index, enabled in ((0, supported), (1, active),
                                   (2, active), (3, active), (4, active)):
            if window.tabs.isTabEnabled(tab_index) != enabled:
                window.tabs.setTabEnabled(tab_index, enabled)
        play.setEnabled(supported)
        preview.setEnabled(active)
        proof.setEnabled(active)
        readiness.setVisible(active)
        if not active:
            details.setChecked(False)
        if not project:
            next_action.setText("Start by creating a project or opening one you already have.")
        elif not values[1]:
            next_action.setText("You can prepare numbers now. To print on a real playslip, import its scan in setup.")
        elif not all(values):
            next_action.setText("Prepare your numbers while you finish setting up your playslip.")
        else:
            next_action.setText("Your playslip setup is recorded. Prepare numbers and review a proof before printing.")

    timer = QTimer(page)
    timer.setInterval(250)
    timer.timeout.connect(refresh)
    timer.start()
    refresh()

    preview_docks = [dock for dock in window.findChildren(QDockWidget)
                     if "playslip" in dock.windowTitle().lower()]

    def update_preview(index):
        # Only show the live ticket beside ticket-related workspaces.
        for dock in preview_docks:
            dock.setVisible(bool(window.project) and index in (0, 1, 3))

    window.tabs.currentChanged.connect(update_preview)
    window.tabs.setCurrentWidget(page)
    update_preview(window.tabs.currentIndex())
