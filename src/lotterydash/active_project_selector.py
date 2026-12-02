"""Active-project header selector; does not alter calibrated printing."""
from pathlib import Path
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QComboBox, QMessageBox

FOLDER = Path.home() / 'lotterydash-projects'
SETTINGS = QSettings('LotteryDash', 'LotteryDash')

def _snapshot(window):
    """Capture editable state without requiring valid/complete plays."""
    project = window.project
    if project is None:
        return None
    editor = getattr(window, 'panel_editor', None)
    rows = []
    if editor is not None:
        for panel in editor.panels:
            digits = getattr(panel, 'digits', None)
            if isinstance(digits, (list, tuple)):
                digits = ''.join(x.text() for x in digits)
            elif hasattr(digits, 'text'):
                digits = digits.text()
            else:
                digits = tuple(x.text() for x in getattr(panel, 'digit_boxes', []))
            mode = getattr(panel, 'mode', None)
            if hasattr(mode, 'currentData'):
                mode = mode.currentData()
            elif hasattr(mode, 'checkedButton'):
                button = mode.checkedButton()
                mode = button.text() if button else None
            rows.append((panel.enabled.isChecked() if hasattr(panel, 'enabled') else None,
                         digits, panel.play_type.currentData(), panel.amount.currentData(),
                         panel.draw.currentData(), panel.fireball.isChecked(), mode))
    try:
        globals_value = editor.global_options() if editor else None
    except (ValueError, AttributeError):
        globals_value = None
    return (repr(project), repr(rows), repr(globals_value))

def _paths():
    return sorted(FOLDER.glob('*.lottery.json'), key=lambda p: p.name.casefold()) if FOLDER.is_dir() else []

def refresh(window, *, baseline=False):
    combo = getattr(window, 'active_project_combo', None)
    if combo is None:
        return
    active = Path(window.project_path).resolve() if window.project_path else None
    combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItem('Select a project…', None)
        index = 0
        for path in _paths():
            combo.addItem(path.stem.replace('.lottery', ''), str(path.resolve()))
            combo.setItemData(combo.count()-1, str(path), 3)  # tooltip
            if active is not None and path.resolve() == active:
                index = combo.count()-1
        combo.setCurrentIndex(index)
        combo.setToolTip(str(active) if active else 'Choose a saved LotteryDash project')
    finally:
        combo.blockSignals(False)
    if baseline:
        window._active_project_baseline = _snapshot(window)
    if active is not None:
        SETTINGS.setValue('last_active_project', str(active))

def _save_or_discard(window):
    if window.project is None or _snapshot(window) == getattr(window, '_active_project_baseline', None):
        return True
    answer = QMessageBox.question(
        window, 'Unsaved project changes',
        'The active project has unsaved changes. Save before switching projects?',
        QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Save)
    if answer == QMessageBox.StandardButton.Cancel:
        return False
    if answer == QMessageBox.StandardButton.Discard:
        return True
    if answer != QMessageBox.StandardButton.Save:
        return False
    window.save_project_dialog()
    # A failed/cancelled save must not allow the switch.
    return _snapshot(window) == getattr(window, '_active_project_baseline', None)

def activate(window, filename, *, prompt=True):
    from decimal import Decimal
    from .models import Pick3Play
    from .projects import load_project
    target = Path(filename).expanduser().resolve()
    if window.project_path and target == Path(window.project_path).resolve():
        refresh(window)
        return True
    try:
        project = load_project(target)
        if project['game'] != 'pick3' and project['plays']:
            raise ValueError('Play restoration is not available for this game')
        if project['game'] == 'pick3':
            for p in project['plays']:
                Pick3Play(digits=p['digits'], play_type=p['play_type'],
                          amount=Decimal(p['amount']), draw=p['draw'],
                          fireball=p.get('fireball', False), mode=p.get('mode', 'manual'))
        game_index = window.game_selector.findData(project['game'])
        if game_index < 0:
            raise ValueError('Unsupported game: ' + str(project['game']))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        QMessageBox.warning(window, 'Open project failed', str(exc))
        refresh(window)
        return False
    if prompt and not _save_or_discard(window):
        refresh(window)
        return False
    old_project, old_path = window.project, window.project_path
    try:
        window.project = project
        window.project_path = target
        window.game_selector.setCurrentIndex(game_index)
        window._restore_plays(project['plays'] if project['game'] == 'pick3' else [])
        window._game_changed()
        window._refresh_project_status()
        if hasattr(window, 'tabs'):
            window.tabs.setCurrentIndex(0 if project['game'] == 'pick3' else 1)
    except Exception as exc:
        window.project, window.project_path = old_project, old_path
        try:
            window.game_selector.setCurrentIndex(window.game_selector.findData(old_project['game']) if old_project else 0)
            window._restore_plays(old_project.get('plays', []) if old_project else [])
            window._game_changed()
        except Exception:
            pass
        QMessageBox.warning(window, 'Project activation failed', str(exc))
        refresh(window)
        return False
    refresh(window, baseline=True)
    window.statusBar().showMessage('Active project: ' + project['name'])
    return True

def _selection_changed(window, index):
    path = window.active_project_combo.itemData(index)
    if path:
        activate(window, path)
    else:
        refresh(window)

def install(window):
    if hasattr(window, 'active_project_combo'):
        return
    combo = QComboBox(window)
    combo.setObjectName('activeProjectSelector')
    combo.setMinimumWidth(170)
    combo.setMaximumWidth(275)
    combo.setAccessibleName('Active project')
    window.active_project_combo = combo
    # Insert beside the existing project title, preserving all other header widgets.
    title = window.project_title
    # Layouts can be owned by an ancestor rather than title.parentWidget().
    from PySide6.QtWidgets import QLayout
    layout = next((candidate for candidate in window.findChildren(QLayout)
                   if candidate.indexOf(title) >= 0), None)
    if layout is None:
        raise RuntimeError('Cannot locate the layout containing project_title')
    layout.insertWidget(layout.indexOf(title) + 1, combo)
    combo.currentIndexChanged.connect(lambda index: _selection_changed(window, index))
    refresh(window, baseline=True)
    saved = SETTINGS.value('last_active_project', '', type=str)
    if saved and Path(saved).is_file() and window.project is None:
        QTimer.singleShot(0, lambda: activate(window, saved, prompt=False))

def wire(MainWindow):
    """Wrap existing methods, retaining their original behavior."""
    original_init = MainWindow.__init__
    def init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        install(self)
    MainWindow.__init__ = init
    for method_name in ('new_project_dialog', 'open_project_dialog', 'save_project_dialog'):
        original = getattr(MainWindow, method_name)
        def wrapper(self, *args, _original=original, _method=method_name, **kwargs):
            before_path = self.project_path
            before_stat = None
            if before_path is not None and Path(before_path).is_file():
                before_stat = Path(before_path).stat().st_mtime_ns
            result = _original(self, *args, **kwargs)
            after_path = self.project_path
            after_stat = None
            if after_path is not None and Path(after_path).is_file():
                after_stat = Path(after_path).stat().st_mtime_ns
            succeeded = (after_path != before_path or after_stat != before_stat)
            refresh(self, baseline=succeeded)
            return result
        setattr(MainWindow, method_name, wrapper)
