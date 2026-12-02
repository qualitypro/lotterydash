"""Read-only device discovery and operating-system setup entry points."""
import shutil
import subprocess
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot, QUrl, QSettings
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QGroupBox, QComboBox, QFormLayout


class DiscoverySignals(QObject):
    finished = Signal(str, str)


class DiscoveryJob(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = DiscoverySignals()

    @staticmethod
    def run_command(command):
        if not shutil.which(command[0]):
            return f"{command[0]} is not installed. Install the corresponding system device tools."
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=15)
            return (result.stdout + "\n" + result.stderr).strip() or "No devices reported."
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"Discovery unavailable: {error}"

    def run(self):
        self.signals.finished.emit(
            self.run_command(["lpstat", "-p", "-d"]),
            self.run_command(["scanimage", "-L"]),
        )


class DeviceWorkspace(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        heading = QLabel("Printers & scanners")
        heading.setObjectName("overviewHeading")
        layout.addWidget(heading)
        description = QLabel("Connect your devices, discover available hardware and configure your operating system before calibrating a playslip.")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.refresh = QPushButton("Find devices")
        self.refresh.setObjectName("primaryButton")
        self.refresh.clicked.connect(self.discover)
        layout.addWidget(self.refresh)
        self.printers = self.add_group(layout, "Printers", "Add or configure printers using the local CUPS administration page.", "Printer setup", self.open_printer_setup)
        self.scanners = self.add_group(layout, "Scanners", "Connect a USB or network scanner and install its system driver if needed.", "Open scanning application", self.open_scanner)
        preferences = QGroupBox("Preferred devices")
        form = QFormLayout(preferences)
        self.settings = QSettings("LotteryDash", "DevicePreferences")
        self.printer_choice = QComboBox()
        self.scanner_choice = QComboBox()
        for key, control in (("printer", self.printer_choice), ("scanner", self.scanner_choice)):
            control.setEditable(True)
            control.addItem(str(self.settings.value(key, "")))
            form.addRow(key.capitalize(), control)
        save = QPushButton("Save device preferences")
        save.clicked.connect(self.save_preferences)
        form.addRow(save)
        note = QLabel("Saved preferences are not yet applied to existing print actions.")
        note.setWordWrap(True)
        form.addRow(note)
        layout.addWidget(preferences)
        self.status = QLabel("Select Find devices to begin.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def save_preferences(self):
        self.settings.setValue("printer", self.printer_choice.currentText().strip())
        self.settings.setValue("scanner", self.scanner_choice.currentText().strip())
        self.settings.sync()
        self.status.setText("Device preferences saved." if self.settings.status() == QSettings.Status.NoError else "Unable to save preferences.")

    def add_group(self, layout, title, description, action, callback):
        group = QGroupBox(title)
        column = QVBoxLayout(group)
        hint = QLabel(description)
        hint.setWordWrap(True)
        column.addWidget(hint)
        output = QPlainTextEdit()
        output.setReadOnly(True)
        output.setPlaceholderText("Device discovery results will appear here.")
        column.addWidget(output)
        button = QPushButton(action)
        button.clicked.connect(callback)
        column.addWidget(button)
        layout.addWidget(group, 1)
        return output

    def discover(self):
        self.refresh.setEnabled(False)
        self.status.setText("Searching for printers and scanners…")
        job = DiscoveryJob()
        job.signals.finished.connect(self.discovery_finished)
        QThreadPool.globalInstance().start(job)

    @Slot(str, str)
    def discovery_finished(self, printers, scanners):
        import re
        for control, names in (
            (self.printer_choice, re.findall(r"^printer (\S+)", printers, re.MULTILINE)),
            (self.scanner_choice, re.findall(r"device [`']([^']+)'", scanners)),
        ):
            previous = control.currentText()
            control.clear()
            control.addItems(list(dict.fromkeys([previous] + names)))
            control.setCurrentText(previous)
        self.printers.setPlainText(printers)
        self.scanners.setPlainText(scanners)
        self.status.setText("Discovery finished. Review the results above.")
        self.refresh.setEnabled(True)

    def open_printer_setup(self):
        if not QDesktopServices.openUrl(QUrl("http://localhost:631/admin")):
            self.status.setText("Unable to open CUPS. Check that the local printing service is running.")

    def open_scanner(self):
        for name in ("simple-scan", "skanpage", "xsane"):
            executable = shutil.which(name)
            if executable:
                try:
                    subprocess.Popen([executable], start_new_session=True)
                    return
                except OSError:
                    continue
        self.status.setText("No supported scanning application found. Install Document Scanner, Skanpage or XSane.")
