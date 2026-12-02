"""Transactional updates to the active project's game preferences."""

from copy import deepcopy

from ..game_setup_wizard import validate_setup
from ..projects import validate_project
from .repository_errors import RepositoryValidationError
from .workspace_models import freeze_document


def prepare_setup_document(document, details):
    """Return a validated detached document without mutating the source."""

    if not isinstance(document, dict):
        raise RepositoryValidationError("Invalid project document.")

    if not isinstance(details, dict):
        raise RepositoryValidationError("Invalid game setup details.")

    required = {"name", "game", "game_setup", "notes"}

    if not required <= details.keys():
        raise RepositoryValidationError(
            "Incomplete game setup details."
        )

    name = details["name"]
    game = details["game"]
    setup = details["game_setup"]
    notes = details["notes"]

    if not isinstance(name, str):
        raise RepositoryValidationError("Invalid project name.")

    name = name.strip()

    if not name or len(name) > 120:
        raise RepositoryValidationError(
            "Project name must be 1–120 characters."
        )

    if game != document.get("game"):
        raise RepositoryValidationError(
            "The active project's game cannot be changed."
        )

    if not isinstance(setup, dict):
        raise RepositoryValidationError(
            "Game setup must be an object."
        )

    if not isinstance(notes, str):
        raise RepositoryValidationError(
            "Project notes must be text."
        )

    try:
        validated = validate_setup(game, deepcopy(setup))
    except (ValueError, TypeError, KeyError) as exc:
        raise RepositoryValidationError(
            f"Invalid game preferences: {exc}"
        ) from exc

    if not isinstance(validated, dict):
        raise RepositoryValidationError(
            "Invalid validated game preferences."
        )

    updated = deepcopy(document)

    existing = updated.get("game_setup", {})

    if not isinstance(existing, dict):
        raise RepositoryValidationError(
            "Existing game setup is invalid."
        )

    # Retain extension metadata that the wizard does not expose.
    merged = deepcopy(existing)
    merged.update(validated)

    updated["name"] = name

    if merged or "game_setup" in updated:
        updated["game_setup"] = merged

    notes = notes.strip()

    if notes or "notes" in updated:
        updated["notes"] = notes

    validate_project(updated)
    freeze_document(updated)

    return updated


class TransactionalProjectSetup:
    """Save setup changes through the existing guarded revision path."""

    def __init__(self, adapter):
        self.adapter = adapter

    def update(self, details):
        adapter = self.adapter

        if adapter._busy or adapter.recovery_required:
            raise RepositoryValidationError(
                "Editor operation unavailable."
            )

        guard = adapter.guard

        if guard is None or adapter.session is None:
            raise RepositoryValidationError(
                "Open a project before editing its setup."
            )

        adapter._busy = True

        try:
            with guard._operation():
                return self._update(guard, details)
        finally:
            adapter._busy = False

    @staticmethod
    def _update(guard, details):
        # Reject incomplete or nonrepresentable controls before
        # modifying project metadata.
        guard._require_lossless_save()

        previous = guard._snapshot()

        current = guard.router.capture_document()

        updated = prepare_setup_document(current, details)

        # Avoid adding absent empty fields or creating a revision
        # when the complete captured document is unchanged.
        if (
            updated == previous["session"].saved.document
            and not guard.is_dirty
        ):
            return previous["session"]

        # Change only wizard-owned metadata. Leave the raw editor
        # controls untouched and use the accepted guarded Save path.
        staged = deepcopy(guard.window.project)

        for key in ("name", "game_setup", "notes"):
            if key in updated:
                staged[key] = deepcopy(updated[key])
            else:
                staged.pop(key, None)

        guard.window.project = staged

        try:
            # Verify that the staged metadata produces precisely
            # the intended document before committing anything.
            if guard.router.capture_document() != updated:
                raise RepositoryValidationError(
                    "Game setup staging changed unexpected fields."
                )

            result = guard._save()

        except Exception:
            # Never replace an already committed session with an
            # older snapshot if an unexpected postcommit error occurs.
            active = guard.workspace.session
            original = previous["session"]

            if (
                active is not None
                and active.version != original.version
            ):
                raise

            if not guard.recovery_required:
                guard._recover(previous)

            raise

        return result
