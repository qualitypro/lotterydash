"""Sidebar presentation over the existing workspace stack.

Keep tab indices and lifecycle callbacks intact.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QButtonGroup,
    QStyle, QFrame, QScrollArea, QSizePolicy,
)


def install_navigation(window):
    tabs = window.tabs
    if hasattr(window, "_consumer_navigation"):
        return
    # Preserve the editor object and all existing lifecycle connections.
    # A scroll container prevents its wide panel rows from setting the
    # minimum width of the entire desktop window.
    editor = tabs.widget(0)
    if editor is window.panel_editor:
        label = tabs.tabText(0)
        enabled = tabs.isTabEnabled(0)
        current = tabs.currentIndex()
        tabs.blockSignals(True)
        try:
            tabs.removeTab(0)
            viewport = QScrollArea(tabs)
            viewport.setWidgetResizable(True)
            viewport.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            viewport.setFrameShape(QFrame.Shape.NoFrame)
            viewport.setMinimumSize(0, 0)
            viewport.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            viewport.setWidget(editor)
            # QTabWidget disables its page when the tab is unavailable.
            # Reparenting that page must not retain explicit disabled state.
            editor.setEnabled(True)
            tabs.insertTab(0, viewport, label)
            tabs.currentChanged.connect(lambda index: viewport.verticalScrollBar().setValue(0) if index == 0 else None)
            tabs.setTabEnabled(0, enabled)
            editor.setEnabled(True)
            tabs.setCurrentIndex(current)
        finally:
            tabs.blockSignals(False)
    parent = tabs.parentWidget()
    layout = parent.layout()
    layout.removeWidget(tabs)
    shell = QWidget(parent)
    window._consumer_navigation = shell
    row = QHBoxLayout(shell)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    sidebar = QFrame(shell)
    sidebar.setObjectName("consumerSidebar")
    sidebar.setFixedWidth(190)
    column = QVBoxLayout(sidebar)
    column.setContentsMargins(8, 8, 8, 8)
    column.setSpacing(2)
    heading = QLabel("WORKSPACE")
    heading.setObjectName("navigationHeading")
    brand = QLabel("LotteryDash")
    brand.setObjectName("sidebarBrand")
    column.addWidget(brand)
    column.addSpacing(4)
    column.addWidget(heading)
    group = QButtonGroup(sidebar)
    group.setExclusive(True)
    buttons = {}
    entries = (
        ("Overview", "Overview", QStyle.StandardPixmap.SP_DirHomeIcon),
        ("Play", "Prepare ticket", QStyle.StandardPixmap.SP_FileDialogDetailedView),
        ("Fireball", "Fireball intelligence", QStyle.StandardPixmap.SP_DialogApplyButton),
        ("Playslip", "Playslip preview", QStyle.StandardPixmap.SP_FileIcon),
        ("Mapping Studio", "Mapping studio", QStyle.StandardPixmap.SP_FileDialogContentsView),
        ("Print / Proof", "Print & proof", QStyle.StandardPixmap.SP_DialogSaveButton),
        ("Printers & scanners", "Printers & scanners", QStyle.StandardPixmap.SP_ComputerIcon),
        ("Settings", "Project settings", QStyle.StandardPixmap.SP_FileDialogInfoView),
        ("Element Guide", "Help & guide", QStyle.StandardPixmap.SP_DialogHelpButton),
    )
    for source, label, icon in entries:
        index = next((i for i in range(tabs.count()) if tabs.tabText(i) == source), -1)
        if index < 0:
            continue
        if source == "Printers & scanners":
            column.addSpacing(6)
            section = QLabel("CONFIGURATION")
            section.setObjectName("navigationHeading")
            column.addWidget(section)
        button = QPushButton(label, sidebar)
        button.setObjectName("navigationItem")
        button.setCheckable(True)
        button.setIcon(window.style().standardIcon(icon))
        button.setMinimumHeight(30)
        group.addButton(button, index)
        buttons[index] = button
        column.addWidget(button)
        button.clicked.connect(lambda checked=False, i=index: tabs.setCurrentIndex(i))
    column.addStretch()
    collapse = QPushButton("Collapse navigation", sidebar)
    collapse.setObjectName("navigationItem")
    column.addWidget(collapse)
    labels = {i: b.text() for i, b in buttons.items()}

    def toggle():
        compact = sidebar.width() > 70
        sidebar.setFixedWidth(56 if compact else 190)
        heading.setVisible(not compact)
        for label in sidebar.findChildren(QLabel, "navigationHeading"):
            label.setVisible(not compact)
        brand.setText("LD" if compact else "LotteryDash")
        for i, button in buttons.items():
            button.setToolTip(labels[i])
            button.setText("" if compact else labels[i])
        collapse.setText("»" if compact else "Collapse navigation")

    collapse.clicked.connect(toggle)
    row.addWidget(sidebar)
    tabs.setParent(shell)
    tabs.tabBar().hide()
    row.addWidget(tabs, 1)
    layout.addWidget(shell, 1)

    def sync(index):
        for i, button in buttons.items():
            button.setEnabled(tabs.isTabEnabled(i))
            button.setChecked(i == index)

    tabs.currentChanged.connect(sync)
    window.game_selector.currentIndexChanged.connect(lambda *_: sync(tabs.currentIndex()))
    sync(tabs.currentIndex())
    timer = QTimer(shell)
    timer.setInterval(150)
    timer.timeout.connect(lambda: sync(tabs.currentIndex()))
    timer.start()
    if window.screen() and window.screen().availableGeometry().width() < 1500:
        toggle()
