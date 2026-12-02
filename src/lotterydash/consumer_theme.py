"""Shared dark desktop design system."""
STYLESHEET = """
QMainWindow, QWidget { background: #151b25; color: #e5eaf2; font-family: "Noto Sans", sans-serif; font-size: 13px; }
QLabel { background: transparent; }
QFrame#applicationChrome, QFrame#workspaceHeader, QFrame#applicationWorkspacePanel { background: #202938; border: none; }
QWidget#appTitleBar { background: #202938; }
QLabel#appWindowTitle { font-weight: 700; font-size: 14px; }
QLabel#windowDragHint, QLabel#mutedLabel, QLabel#toolbarContext { color: #a8b5c8; }
QLabel#overviewHeading { font-size: 27px; font-weight: 700; }
QLabel#sectionTitle { font-size: 15px; font-weight: 650; }
QLabel#columnHeader { color: #a8b5c8; font-weight: 600; }
QFrame#overviewCard, QFrame#panelSheet { background: #202938; border: 1px solid #344155; border-radius: 10px; }
QFrame#overviewCard QWidget { background: transparent; }
QMenuBar, QMenu { background: #202938; color: #dce5f2; }
QMenuBar::item { padding: 5px 12px; }
QMenuBar::item:selected, QMenu::item:selected { background: #344155; }
QTabWidget::pane { border: 0; background: #151b25; }
QTabBar::tab { background: transparent; color: #a8b5c8; padding: 9px 14px; border: none; }
QTabBar::tab:selected { color: #3779df; border-bottom: 2px solid #3779df; font-weight: 600; }
QTabBar::tab:hover { background: #303d50; }
QPushButton, QToolButton { background: #202938; color: #dce5f2; border: 1px solid #40516a; border-radius: 6px; padding: 5px 12px; }
QPushButton:hover, QToolButton:hover { background: #303d50; }
QPushButton#primaryButton { background: #3779df; color: white; border-color: #3779df; font-weight: 600; }
QPushButton#primaryButton:hover { background: #80b5ff; }
QPushButton#setupShortcut { background: #253a55; color: #80b5ff; border: none; padding: 6px; }
QPushButton:disabled, QToolButton:disabled { color: #8290a5; background: #263244; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #202938; border: 1px solid #40516a; border-radius: 5px; padding: 4px 6px; selection-background-color: #3779df; }
QLineEdit:focus, QComboBox:focus, QPushButton:focus { border: 1px solid #3779df; }
QProgressBar { background: #344155; border: none; border-radius: 5px; text-align: center; color: #e5eaf2; min-height: 18px; }
QProgressBar::chunk { background: #39669b; border-radius: 5px; }
QWidget#panelRowEven { background: #263244; }
QWidget#panelRowOdd { background: #202938; }
QDockWidget { font-weight: 600; }
QToolTip { background: #303d50; color: white; border: none; padding: 6px; }
QFrame#consumerSidebar { background: #202938; border-right: 1px solid #344155; }
QLabel#sidebarBrand { font-size: 20px; font-weight: 700; padding: 8px; color: #e5eaf2; }
QLabel#navigationHeading { color: #a8b5c8; font-size: 10px; font-weight: 700; padding: 8px; }
QPushButton#navigationItem { text-align: left; border: none; background: transparent; padding: 8px; }
QPushButton#navigationItem:hover { background: #263244; }
QPushButton#navigationItem:disabled { color: #8290a5; }
QPushButton#navigationItem:checked { background: #29466c; color: #80b5ff; font-weight: 600; }
QToolButton#windowCloseButton:hover { background: #dc2626; color: white; }
"""
