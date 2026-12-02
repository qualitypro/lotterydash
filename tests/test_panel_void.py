"""Regression tests for current five-panel Cash 3 editor."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from lotterydash.five_panel_editor import FivePanelEditor


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_unchecked_panel_is_void(app):
    """Unused panels are excluded without printing VOID."""
    editor = FivePanelEditor()
    panel = editor.panels[0]

    assert not panel.enabled.isChecked()
    assert panel.status.text() == "UNUSED"
    assert not panel.digit_boxes[0].isEnabled()
    assert panel.get_play() is None

    panel.enabled.setChecked(True)
    panel.set_digits("007")

    assert panel.digits_text() == "007"

    panel.enabled.setChecked(False)

    assert panel.status.text() == "UNUSED"
    assert not panel.play_type.isEnabled()
    assert panel.get_play() is None
    assert editor.collect_plays() == []


def test_typing_does_not_activate_void_panel(app):
    """Programmatic digit changes do not activate a panel."""
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.set_digits("123")

    assert not panel.enabled.isChecked()
    assert panel.get_play() is None


def test_active_panel_roundtrip(app):
    """Three individual digit boxes form one Pick 3 number."""
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.enabled.setChecked(True)
    panel.set_digits("123")

    assert [box.text() for box in panel.digit_boxes] == [
        "1", "2", "3"
    ]
    assert panel.digits_text() == "123"
    assert editor.collect_plays()[0].digits == "123"


def test_leading_zero_roundtrip(app):
    """Leading zeros must survive input and model conversion."""
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.enabled.setChecked(True)
    panel.set_digits("007")

    assert editor.collect_plays()[0].digits == "007"


def test_panel_readiness_states(app):
    editor = FivePanelEditor()
    panel = editor.panels[0]

    assert panel.status.text() == "UNUSED"
    assert editor.progress.value() == 0

    panel.enabled.setChecked(True)

    assert panel.status.text() == "INCOMPLETE"
    assert editor.progress.value() == 0

    panel.set_digits("007")

    assert panel.status.text() == "READY"
    assert editor.progress.value() == 1

    panel.enabled.setChecked(False)

    assert panel.status.text() == "UNUSED"
    assert editor.progress.value() == 0


def test_explicit_void_is_distinct_from_unused(app):
    """Explicit VOID is a selected, printable panel mode."""
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.void.setChecked(True)

    assert panel.enabled.isChecked()
    assert panel.mode() == "void"
    assert panel.status.text() == "VOID"
    assert panel.get_play().mode == "void"


def test_quick_pick_mode(app):
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.qp.setChecked(True)

    assert panel.enabled.isChecked()
    assert panel.mode() == "qp"
    assert panel.status.text() == "QP READY"
    assert panel.get_play().mode == "qp"


def test_reset_clears_all_digit_boxes(app):
    editor = FivePanelEditor()
    panel = editor.panels[0]

    panel.enabled.setChecked(True)
    panel.set_digits("789")

    panel.reset()

    assert panel.digits_text() == ""
    assert all(not box.text() for box in panel.digit_boxes)
    assert not panel.enabled.isChecked()
    assert panel.status.text() == "UNUSED"


def test_compact_guide_can_expand_and_collapse(app):
    editor = FivePanelEditor()

    assert not editor.guide.isVisible()
    assert not editor.guide_toggle.isChecked()

    editor.guide_toggle.setChecked(True)

    assert editor.guide_toggle.isChecked()
    assert not editor.guide.isHidden()

    editor.guide_toggle.setChecked(False)

    assert editor.guide.isHidden()
    assert len(editor.panels) == 5
