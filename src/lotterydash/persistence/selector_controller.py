"""Backend-neutral active project selector coordination.

This module deliberately has no Qt, QSettings, filesystem,
printer, or database dependencies. The desktop adapter owns
widget rendering and captures editable panel state.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Callable

from .repository_errors import (
    RecordNotFoundError,
    RepositoryValidationError,
    RepositoryIntegrityError,
)

from .workspace_models import (
    WorkspaceBackend,
    WorkspaceProjectRef,
    WorkspaceProjectInfo,
    WorkspaceSession,
    WorkspaceBackendMismatchError,
)

from .workspace_service import WorkspaceService


class SelectionDecision(str, Enum):
    SAVE = "save"
    DISCARD = "discard"
    CANCEL = "cancel"


class SelectionOutcome(str, Enum):
    ACTIVATED = "activated"
    UNCHANGED = "unchanged"
    CANCELLED = "cancelled"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class SelectorEntry:
    reference: WorkspaceProjectRef
    label: str
    tooltip: str
    game: str


@dataclass(frozen=True, slots=True)
class SelectorState:
    backend: WorkspaceBackend
    entries: tuple[SelectorEntry, ...]
    active_reference: WorkspaceProjectRef | None
    is_dirty: bool

    @property
    def selected_index(self):
        # Index zero is reserved for the placeholder.
        for index, entry in enumerate(self.entries, 1):
            if entry.reference == self.active_reference:
                return index

        return 0

    @property
    def active_missing_from_inventory(self):
        return (
            self.active_reference is not None
            and self.selected_index == 0
        )

    def reference_at(self, index):
        if type(index) is not int:
            raise RepositoryValidationError(
                "Invalid selector index."
            )

        if index == 0:
            return None

        if index < 0 or index > len(self.entries):
            raise RepositoryValidationError(
                "Selector index is outside the inventory."
            )

        return self.entries[index - 1].reference


@dataclass(frozen=True, slots=True)
class SelectionResult:
    outcome: SelectionOutcome
    session: WorkspaceSession | None

    @property
    def changed(self):
        return self.outcome in (
            SelectionOutcome.ACTIVATED,
            SelectionOutcome.CLOSED,
        )


class ProjectSelectorController:

    def __init__(self, workspace: WorkspaceService):
        if not isinstance(workspace, WorkspaceService):
            raise RepositoryValidationError(
                "Invalid workspace service."
            )

        self._workspace = workspace
        self._entries = ()
        self._busy = False

    @property
    def backend(self):
        return self._workspace.backend

    @property
    def session(self):
        return self._workspace.session

    @property
    def busy(self):
        return self._busy

    @property
    def state(self):
        session = self.session

        return SelectorState(
            backend=self.backend,
            entries=self._entries,
            active_reference=(
                session.reference if session else None
            ),
            is_dirty=self._workspace.is_dirty,
        )

    def _require_idle(self):
        if self._busy:
            raise RepositoryValidationError(
                "A selector operation is already in progress."
            )

    def _validate_reference(self, reference):
        if not isinstance(reference, WorkspaceProjectRef):
            raise RepositoryValidationError(
                "Invalid selector project reference."
            )

        if reference.backend != self.backend:
            raise WorkspaceBackendMismatchError(
                "Project belongs to another backend."
            )

    def refresh(self):
        self._require_idle()
        self._busy = True

        try:
            projects = self._workspace.list_projects()

            ordered = sorted(
                projects,
                key=lambda item: (
                    item.name.casefold(),
                    item.game.casefold(),
                    item.reference.project_id,
                ),
            )

            counts = {}

            for project in ordered:
                key = project.name.casefold()
                counts[key] = counts.get(key, 0) + 1

            entries = []

            for project in ordered:
                reference = project.reference
                label = project.name

                if counts[project.name.casefold()] > 1:
                    label = (
                        f"{project.name} — {project.game} "
                        f"[{reference.project_id}]"
                    )

                entries.append(
                    SelectorEntry(
                        reference=reference,
                        label=label,
                        tooltip=(
                            f"{project.name}\n"
                            f"Game: {project.game}\n"
                            f"Storage: {self.backend.value}\n"
                            f"Identity: {reference.project_id}"
                        ),
                        game=project.game,
                    )
                )

            # Inventory is replaced only after successful loading.
            self._entries = tuple(entries)
            return self.state

        finally:
            self._busy = False

    def replace_document(self, document):
        self._require_idle()
        return self._workspace.replace_document(document)

    def _decision(self, decide):
        if not self._workspace.is_dirty:
            return SelectionDecision.DISCARD

        if decide is None:
            return SelectionDecision.CANCEL

        if not callable(decide):
            raise RepositoryValidationError(
                "Invalid unsaved-change decision callback."
            )

        decision = decide(self.session)

        if not isinstance(decision, SelectionDecision):
            raise RepositoryValidationError(
                "Invalid unsaved-change decision."
            )

        return decision

    def _save_if_requested(self, decision):
        if decision == SelectionDecision.SAVE:
            self._workspace.save_project()

            if self._workspace.is_dirty:
                raise RepositoryIntegrityError(
                    "Workspace remains dirty after saving."
                )

    def select(self, reference, *, decide=None):
        self._require_idle()

        # Selecting the placeholder never closes a project.
        if reference is None:
            return SelectionResult(
                SelectionOutcome.UNCHANGED,
                self.session,
            )

        self._validate_reference(reference)

        if (
            self.session is not None
            and reference == self.session.reference
        ):
            return SelectionResult(
                SelectionOutcome.UNCHANGED,
                self.session,
            )

        if reference not in {
            entry.reference for entry in self._entries
        }:
            raise RecordNotFoundError(
                "Project is not in the selector inventory."
            )

        self._busy = True

        try:
            decision = self._decision(decide)

            if decision == SelectionDecision.CANCEL:
                return SelectionResult(
                    SelectionOutcome.CANCELLED,
                    self.session,
                )

            self._save_if_requested(decision)

            # Do not discard first: if opening fails, the
            # previous working document must remain available.
            session = self._workspace.open_project(
                reference,
                discard_changes=(
                    decision == SelectionDecision.DISCARD
                ),
            )

            return SelectionResult(
                SelectionOutcome.ACTIVATED,
                session,
            )

        finally:
            self._busy = False

    def select_index(self, index, *, decide=None):
        reference = self.state.reference_at(index)

        return self.select(reference, decide=decide)

    def close(self, *, decide=None):
        self._require_idle()

        if self.session is None:
            return SelectionResult(
                SelectionOutcome.UNCHANGED,
                None,
            )

        self._busy = True

        try:
            decision = self._decision(decide)

            if decision == SelectionDecision.CANCEL:
                return SelectionResult(
                    SelectionOutcome.CANCELLED,
                    self.session,
                )

            self._save_if_requested(decision)

            self._workspace.close_project(
                discard_changes=(
                    decision == SelectionDecision.DISCARD
                ),
            )

            return SelectionResult(
                SelectionOutcome.CLOSED,
                None,
            )

        finally:
            self._busy = False

    def remembered_identity(self):
        reference = self.state.active_reference

        if reference is None:
            return None

        return {
            "backend": reference.backend.value,
            "project_id": reference.project_id,
        }

    def restore_remembered(self, identity, *, decide=None):
        self._require_idle()

        if identity is None:
            return SelectionResult(
                SelectionOutcome.UNCHANGED,
                self.session,
            )

        if (
            not isinstance(identity, dict)
            or set(identity) != {"backend", "project_id"}
        ):
            raise RepositoryValidationError(
                "Invalid remembered project identity."
            )

        try:
            backend = WorkspaceBackend(identity["backend"])

        except (TypeError, ValueError) as exc:
            raise RepositoryValidationError(
                "Invalid remembered backend."
            ) from exc

        reference = WorkspaceProjectRef(
            backend,
            identity["project_id"],
        )

        return self.select(reference, decide=decide)
