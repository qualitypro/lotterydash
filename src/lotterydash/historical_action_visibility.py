"""Keep historical transfer actions visible at desktop resolutions."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


def remove_widget(layout, widget, visited=None):
    """Locate widgets through ordinary layouts and scroll content."""

    if layout is None:
        return False

    if visited is None:
        visited = set()

    identity = id(layout)

    if identity in visited:
        return False

    visited.add(identity)

    for index in range(layout.count()):
        item = layout.itemAt(index)

        if item.widget() is widget:
            layout.takeAt(index)
            return True

        nested = item.layout()

        if nested is not None:
            if remove_widget(nested, widget, visited):
                return True

        child = item.widget()

        if child is None:
            continue

        if isinstance(child, QScrollArea):
            content = child.widget()

            if content is not None:
                if remove_widget(
                    content.layout(),
                    widget,
                    visited,
                ):
                    return True

        if remove_widget(child.layout(), widget, visited):
            return True

    return False


def detach_action(root, action):
    """Prefer the action's actual owning layout."""

    parent = action.parentWidget()

    print(
        "ACTION OWNERSHIP:",
        type(action).__name__,
        "parent=",
        type(parent).__name__ if parent else None,
        flush=True,
    )

    if parent is not None:
        layout = parent.layout()

        if layout is not None:
            index = layout.indexOf(action)

            if index >= 0:
                layout.takeAt(index)
                print(
                    "PASS: Detached through direct parent layout",
                    flush=True,
                )
                return True

            if remove_widget(layout, action):
                print(
                    "PASS: Detached through parent layout traversal",
                    flush=True,
                )
                return True

    if remove_widget(root, action):
        print(
            "PASS: Detached through dialog layout traversal",
            flush=True,
        )
        return True

    return False


def install_visible_actions(dialog):
    """Move accepted action widgets outside the scrollable chart area."""

    existing = getattr(dialog, "_historical_action_footer", None)

    if existing is not None:
        return existing

    root = dialog.layout()

    if not isinstance(root, QVBoxLayout):
        raise RuntimeError("Unexpected historical dialog layout")

    actions = (
        dialog.combination_action,
        dialog.digit_action,
    )

    for action in actions:
        if not isinstance(action.play_button, QPushButton):
            raise RuntimeError("Historical action button unavailable")

        if not detach_action(root, action):
            raise RuntimeError(
                "Historical action widget not attached to dialog"
            )

    # Reuse the original chart scroll area.
    scroll = None

    for index in range(root.count()):
        widget = root.itemAt(index).widget()

        if isinstance(widget, QScrollArea):
            scroll = widget
            break

    if scroll is None:
        raise RuntimeError(
            "Original historical chart scroll area not found"
        )

    scroll.setWidgetResizable(True)

    scroll.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Expanding,
    )

    scroll.setMinimumHeight(80)

    root.setStretch(root.indexOf(scroll), 1)

    # Move the original close control into the fixed footer
    # later, rather than creating a duplicate close button.
    original_close = dialog.close_button

    if not detach_action(root, original_close):
        raise RuntimeError(
            "Original close button layout not found"
        )

    print("PASS: Original chart scroll area retained", flush=True)

    # Both accepted action widgets remain outside the scroll area.
    footer = QFrame(dialog)
    footer.setObjectName("historicalActionFooter")
    footer.setFrameShape(QFrame.Shape.StyledPanel)

    footer_layout = QVBoxLayout(footer)
    footer_layout.setContentsMargins(8, 6, 8, 6)
    footer_layout.setSpacing(4)

    heading = QLabel("Transfer historical numbers to playslip")
    heading.setStyleSheet("font-weight: 600;")

    footer_layout.addWidget(heading)

    columns = QHBoxLayout()
    columns.setSpacing(12)

    for title, action in zip(
        ("Selected combination", "Ranked individual digits"),
        actions,
    ):
        column = QWidget(footer)
        column_layout = QVBoxLayout(column)

        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(3)

        label = QLabel(title)
        label.setStyleSheet("font-weight: 600;")

        column_layout.addWidget(label)

        action.setParent(column)

        action.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )

        button = action.play_button

        button.setText("Play these numbers")
        button.setMinimumHeight(34)

        button.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )

        column_layout.addWidget(action)

        action.show()
        button.show()

        columns.addWidget(column, 1)

    footer_layout.addLayout(columns)

    close_button = original_close
    close_button.setParent(footer)
    close_button.setAutoDefault(False)
    close_button.show()

    footer_layout.addWidget(
        close_button,
        alignment=Qt.AlignmentFlag.AlignRight,
    )

    root.addWidget(footer, 0)

    dialog._historical_action_footer = footer
    dialog._historical_content_scroll = scroll

    # Fit the available desktop rather than requiring a 900px
    # dialog on a potentially smaller display.
    screen = dialog.screen()

    if screen is not None:
        available = screen.availableGeometry()

        width = max(320, available.width() - 48)
        height = max(300, available.height() - 80)

        dialog.setMinimumSize(
            min(640, width),
            min(420, height),
        )

        dialog.setMaximumSize(width, height)

        dialog.resize(
            min(1100, width),
            min(820, height),
        )

    return footer
