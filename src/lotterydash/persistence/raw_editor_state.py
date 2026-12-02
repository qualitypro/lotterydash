"""Lossless Qt editor state, independent of valid project documents."""

from dataclasses import dataclass
from contextlib import contextmanager

from PySide6.QtCore import QSignalBlocker


class RawEditorStateError(RuntimeError):
    """Raw editor state could not be captured or restored."""


class IncompleteEditorError(RawEditorStateError):
    """The current editor cannot produce a valid project document."""


class RawEditorRecoveryError(RawEditorStateError):
    """Both restoration and rollback failed."""

    def __init__(self, recovery_state):
        super().__init__(
            "Editor restoration and rollback failed. "
            "Manual recovery is required."
        )
        self.recovery_state = recovery_state


def validate_index(value, maximum):
    if type(value) is not int or not -1 <= value < maximum:
        raise RawEditorStateError("Invalid selector index")


@dataclass(frozen=True, slots=True)
class RawPanelState:
    letter: str
    active: bool
    digits: tuple[str, str, str]
    mode: str
    play_type_index: int
    amount_index: int
    draw_index: int
    fireball: bool

    def __post_init__(self):
        if self.letter not in ("A", "B", "C", "D", "E"):
            raise RawEditorStateError("Invalid panel identity")

        if type(self.active) is not bool:
            raise RawEditorStateError("Invalid activation state")

        if type(self.fireball) is not bool:
            raise RawEditorStateError("Invalid Fireball state")

        if type(self.digits) is not tuple or len(self.digits) != 3:
            raise RawEditorStateError("Three digit positions required")

        for digit in self.digits:
            if digit not in (
                "", "0", "1", "2", "3", "4",
                "5", "6", "7", "8", "9",
            ):
                raise RawEditorStateError("Invalid raw digit")

        if self.mode not in ("manual", "qp", "void"):
            raise RawEditorStateError("Invalid panel mode")

        validate_index(self.play_type_index, 6)
        validate_index(self.amount_index, 2)
        validate_index(self.draw_index, 3)

    @property
    def incomplete(self):
        return (
            self.active
            and self.mode == "manual"
            and any(digit == "" for digit in self.digits)
        )


@dataclass(frozen=True, slots=True)
class RawEditorState:
    panels: tuple[RawPanelState, ...]
    days_index: int
    global_fireball: bool
    global_qp_index: int

    def __post_init__(self):
        if type(self.panels) is not tuple:
            raise RawEditorStateError("Panels must be immutable")

        if len(self.panels) != 5:
            raise RawEditorStateError("Exactly five panels required")

        if not all(
            isinstance(panel, RawPanelState)
            for panel in self.panels
        ):
            raise RawEditorStateError("Invalid panel snapshot")

        if tuple(p.letter for p in self.panels) != tuple("ABCDE"):
            raise RawEditorStateError("Invalid panel ordering")

        validate_index(self.days_index, 14)
        validate_index(self.global_qp_index, 3)

        if type(self.global_fireball) is not bool:
            raise RawEditorStateError("Invalid global Fireball state")

    @property
    def incomplete_panels(self):
        return tuple(
            panel.letter
            for panel in self.panels
            if panel.incomplete
        )

    @property
    def nonconsecutive_panels(self):
        gap = False
        result = []

        for panel in self.panels:
            if not panel.active:
                gap = True
            elif gap:
                result.append(panel.letter)

        return tuple(result)

    @property
    def validation_errors(self):
        errors = []

        for letter in self.incomplete_panels:
            errors.append(f"Panel {letter}: incomplete digits")

        for letter in self.nonconsecutive_panels:
            errors.append(f"Panel {letter}: nonconsecutive activation")

        for panel in self.panels:
            if panel.active and -1 in (
                panel.play_type_index,
                panel.amount_index,
                panel.draw_index,
            ):
                errors.append(
                    f"Panel {panel.letter}: missing selection"
                )

        if -1 in (self.days_index, self.global_qp_index):
            errors.append("Missing global option selection")

        return tuple(errors)

    @property
    def is_complete(self):
        return not self.validation_errors

    def require_complete(self):
        if not self.is_complete:
            raise IncompleteEditorError(
                "; ".join(self.validation_errors)
            )


def capture_raw_editor(editor):
    panels = []

    for panel in editor.panels:
        modes = [
            name for name in ("manual", "qp", "void")
            if getattr(panel, name).isChecked()
        ]

        if len(modes) != 1:
            raise RawEditorStateError(
                f"Panel {panel.letter}: invalid mode selection"
            )

        panels.append(
            RawPanelState(
                letter=panel.letter,
                active=panel.enabled.isChecked(),
                digits=tuple(
                    box.text() for box in panel.digit_boxes
                ),
                mode=modes[0],
                play_type_index=panel.play_type.currentIndex(),
                amount_index=panel.amount.currentIndex(),
                draw_index=panel.draw.currentIndex(),
                fireball=panel.fireball.isChecked(),
            )
        )

    return RawEditorState(
        panels=tuple(panels),
        days_index=editor.days.currentIndex(),
        global_fireball=editor.global_fireball.isChecked(),
        global_qp_index=editor.global_qp.currentIndex(),
    )


@contextmanager
def suspend_editor_notifications(editor):
    callback = editor.on_change
    editor.on_change = None

    widgets = [
        editor.days,
        editor.global_fireball,
        editor.global_qp,
    ]

    for panel in editor.panels:
        widgets.extend([
            panel.enabled,
            panel.manual,
            panel.qp,
            panel.void,
            panel.mode_group,
            panel.play_type,
            panel.amount,
            panel.draw,
            panel.fireball,
            *panel.digit_boxes,
        ])

    blockers = []

    try:
        for widget in widgets:
            blockers.append(QSignalBlocker(widget))

        yield

    finally:
        for blocker in reversed(blockers):
            blocker.unblock()

        editor.on_change = callback


def _apply_raw_editor(editor, state):
    if not isinstance(state, RawEditorState):
        raise RawEditorStateError("Invalid editor snapshot")

    if tuple(p.letter for p in editor.panels) != tuple("ABCDE"):
        raise RawEditorStateError("Unexpected editor panel structure")

    with suspend_editor_notifications(editor):
        for panel, raw in zip(editor.panels, state.panels):
            getattr(panel, raw.mode).setChecked(True)

            panel.enabled.setChecked(raw.active)

            for box, digit in zip(panel.digit_boxes, raw.digits):
                box.setText(digit)

            panel.play_type.setCurrentIndex(raw.play_type_index)
            panel.amount.setCurrentIndex(raw.amount_index)
            panel.draw.setCurrentIndex(raw.draw_index)
            panel.fireball.setChecked(raw.fireball)

            panel._panel_toggled(raw.active, notify=False)
            panel._update_play_help()

        editor.days.setCurrentIndex(state.days_index)
        editor.global_fireball.setChecked(state.global_fireball)
        editor.global_qp.setCurrentIndex(state.global_qp_index)

        editor._changed()
        editor._refresh_guide()

        if capture_raw_editor(editor) != state:
            raise RawEditorStateError(
                "Raw editor restoration did not round-trip"
            )


def restore_raw_editor(editor, state):
    """Restore atomically where possible; retain recovery state on failure."""

    previous = capture_raw_editor(editor)

    try:
        _apply_raw_editor(editor, state)

    except Exception as original:
        try:
            _apply_raw_editor(editor, previous)
        except Exception as rollback:
            raise RawEditorRecoveryError(previous) from rollback

        raise RawEditorStateError(
            "Restoration failed; previous editor state recovered"
        ) from original

    return capture_raw_editor(editor)


def collect_complete_plays(editor):
    """Validate raw controls before collecting domain objects."""

    state = capture_raw_editor(editor)
    state.require_complete()

    try:
        return editor.collect_plays()
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise IncompleteEditorError(str(exc)) from exc


class RawEditorTracker:
    """Tracks raw changes even when domain serialization is unchanged."""

    def __init__(self, editor):
        self.editor = editor
        self._baseline = capture_raw_editor(editor)

    @property
    def baseline(self):
        return self._baseline

    @property
    def current(self):
        return capture_raw_editor(self.editor)

    @property
    def is_dirty(self):
        return self.current != self._baseline

    @property
    def is_complete(self):
        return self.current.is_complete

    def mark_clean(self):
        self._baseline = self.current
        return self._baseline

    def discard_changes(self):
        return restore_raw_editor(
            self.editor,
            self._baseline,
        )

    def require_complete(self):
        self.current.require_complete()
