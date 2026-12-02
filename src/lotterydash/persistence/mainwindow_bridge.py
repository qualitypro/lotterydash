"""Backend-neutral document bridge for the existing Qt MainWindow.

This module does not install legacy selector wrappers, write files,
change settings, publish mappings, or submit physical print jobs.
"""

from copy import deepcopy
from decimal import Decimal

from PySide6.QtCore import QSignalBlocker

from ..models import Pick3Play
from .repository_errors import RepositoryValidationError
from .workspace_models import freeze_document


class MainWindowWorkspaceBridge:
    def __init__(self, window):
        self.window = window
        self._restoring = False

    @property
    def is_restoring(self):
        return self._restoring

    def validate_document(self, document):
        freeze_document(document)

        name = document.get("name")
        game = document.get("game")
        plays = document.get("plays", [])
        options = document.get("global_options", {})

        if not isinstance(name, str) or not name.strip():
            raise RepositoryValidationError(
                "Project name is required."
            )

        if not isinstance(game, str):
            raise RepositoryValidationError(
                "Project game is required."
            )

        index = self.window.game_selector.findData(game)

        if index < 0:
            raise RepositoryValidationError(
                f"Unsupported game: {game}"
            )

        if not isinstance(plays, list):
            raise RepositoryValidationError(
                "Project plays must be a list."
            )

        if not isinstance(options, dict):
            raise RepositoryValidationError(
                "Global options must be an object."
            )

        if game != "pick3" and plays:
            raise RepositoryValidationError(
                "Play restoration is unavailable for this game."
            )

        if len(plays) > 5:
            raise RepositoryValidationError(
                "Maximum five panels per playslip."
            )

        try:
            for play in plays:
                Pick3Play(
                    digits=play["digits"],
                    play_type=play["play_type"],
                    amount=Decimal(play["amount"]),
                    draw=play["draw"],
                    fireball=play.get("fireball", False),
                    mode=play.get("mode", "manual"),
                )
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            raise RepositoryValidationError(
                f"Invalid project play: {exc}"
            ) from exc

        return index

    def capture_document(self):
        """Capture the current editor without performing a save."""
        window = self.window

        if window.project is None:
            raise RepositoryValidationError(
                "No active project."
            )

        document = deepcopy(window.project)
        game = document["game"]

        if window.game_selector.currentData() != game:
            raise RepositoryValidationError(
                "Selected game does not match the active project."
            )

        if game == "pick3":
            # Do not mutate window.plays during document capture.
            plays = window.panel_editor.collect_plays()

            document["plays"] = [
                {
                    "digits": play.digits,
                    "play_type": play.play_type.value,
                    "amount": str(play.amount),
                    "draw": play.draw.value,
                    "fireball": play.fireball,
                    "mode": play.mode,
                }
                for play in plays
            ]

            document["global_options"] = deepcopy(
                window.panel_editor.global_options()
            )

        self.validate_document(document)
        return document

    def restore_document(self, document):
        """Restore a detached document into the existing editor.

        Validation occurs before changing the window. The bridge
        deliberately never assigns a filesystem path to a database
        project.
        """
        if self._restoring:
            raise RuntimeError("Recursive project restoration.")

        index = self.validate_document(document)
        payload = deepcopy(document)
        window = self.window

        old_project = window.project
        old_path = window.project_path
        old_index = window.game_selector.currentIndex()
        old_plays = list(window.plays)
        old_loading = getattr(window, "_loading_project", False)

        # Capture the actual editor state, not merely the saved project.
        old_editor_plays = window.panel_editor.collect_plays()
        old_options = deepcopy(
            window.panel_editor.global_options()
        )

        self._restoring = True
        window._loading_project = True

        try:
            with QSignalBlocker(window.game_selector):
                window.project = payload
                window.project_path = None
                window.game_selector.setCurrentIndex(index)

                window._restore_plays(
                    payload.get("plays", [])
                    if payload["game"] == "pick3"
                    else []
                )

            window._game_changed()
            window._refresh_project_status()

        except Exception:
            window.project = old_project
            window.project_path = old_path

            with QSignalBlocker(window.game_selector):
                window.game_selector.setCurrentIndex(old_index)
                window.panel_editor.set_plays(old_editor_plays)
                window.panel_editor.set_global_options(old_options)

            window.plays = old_plays
            window._game_changed()
            window._refresh_project_status()
            raise

        finally:
            window._loading_project = old_loading
            self._restoring = False

    def restore_session(self, session):
        self.restore_document(session.document)

    def capture_into_workspace(self, workspace):
        document = self.capture_document()
        workspace.replace_document(document)
        return workspace.session
