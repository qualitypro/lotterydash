"""Shared light desktop design system."""
STYLESHEET = """
QMainWindow, QWidget { background: #f8fafc; color: #172033; font-family: "Noto Sans", sans-serif; font-size: 13px; }
QLabel { background: transparent; }
QFrame#applicationChrome, QFrame#workspaceHeader, QFrame#applicationWorkspacePanel { background: #ffffff; border: none; }
QWidget#appTitleBar { background: #ffffff; }
QLabel#appWindowTitle { font-weight: 700; font-size: 14px; }
QLabel#windowDragHint, QLabel#mutedLabel, QLabel#toolbarContext { color: #64748b; }
QLabel#overviewHeading { font-size: 27px; font-weight: 700; }
QLabel#sectionTitle { font-size: 15px; font-weight: 650; }
QLabel#columnHeader { color: #64748b; font-weight: 600; }
QFrame#overviewCard, QFrame#panelSheet { background: white; border: 1px solid #e2e8f0; border-radius: 10px; }
QFrame#overviewCard QWidget { background: transparent; }
QMenuBar, QMenu { background: white; color: #334155; }
QMenuBar::item { padding: 5px 12px; }
QMenuBar::item:selected, QMenu::item:selected { background: #e2e8f0; }
QTabWidget::pane { border: 0; background: #f8fafc; }
QTabBar::tab { background: transparent; color: #64748b; padding: 9px 14px; border: none; }
QTabBar::tab:selected { color: #2563eb; border-bottom: 2px solid #2563eb; font-weight: 600; }
QTabBar::tab:hover { background: #edf2f7; }
QPushButton, QToolButton { background: white; color: #334155; border: 1px solid #dbe3ed; border-radius: 6px; padding: 5px 12px; }
QPushButton:hover, QToolButton:hover { background: #edf2f7; }
QPushButton#primaryButton { background: #2563eb; color: white; border-color: #2563eb; font-weight: 600; }
QPushButton#primaryButton:hover { background: #1d4ed8; }
QPushButton#setupShortcut { background: #eff6ff; color: #1d4ed8; border: none; padding: 6px; }
QPushButton:disabled, QToolButton:disabled { color: #94a3b8; background: #f1f5f9; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: white; border: 1px solid #cbd5e1; border-radius: 5px; padding: 4px 6px; selection-background-color: #2563eb; }
QLineEdit:focus, QComboBox:focus, QPushButton:focus { border: 1px solid #2563eb; }
QProgressBar { background: #e2e8f0; border: none; border-radius: 5px; text-align: center; color: #172033; min-height: 18px; }
QProgressBar::chunk { background: #93c5fd; border-radius: 5px; }
QWidget#panelRowEven { background: #f1f5f9; }
QWidget#panelRowOdd { background: white; }
QDockWidget { font-weight: 600; }
QToolTip { background: #172033; color: white; border: none; padding: 6px; }
QFrame#consumerSidebar { background: #ffffff; border-right: 1px solid #e2e8f0; }
QLabel#sidebarBrand { font-size: 20px; font-weight: 700; padding: 8px; color: #172033; }
QLabel#navigationHeading { color: #64748b; font-size: 10px; font-weight: 700; padding: 8px; }
QPushButton#navigationItem { text-align: left; border: none; background: transparent; padding: 8px; }
QPushButton#navigationItem:hover { background: #f1f5f9; }
QPushButton#navigationItem:disabled { color: #94a3b8; }
QPushButton#navigationItem:checked { background: #e8efff; color: #1d4ed8; font-weight: 600; }
QToolButton#windowCloseButton:hover { background: #dc2626; color: white; }
"""
