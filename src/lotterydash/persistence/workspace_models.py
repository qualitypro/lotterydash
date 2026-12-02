"""Backend-neutral immutable workspace state."""

from dataclasses import dataclass
from hashlib import sha256
from enum import Enum
import json

from .repository_models import encode_document
from .repository_errors import (
    RepositoryError,
    RepositoryValidationError,
    RepositoryIntegrityError,
)


class WorkspaceError(RepositoryError):
    """Base workspace operation error."""


class NoActiveProjectError(WorkspaceError):
    """An operation requires an active project."""


class UnsavedChangesError(WorkspaceError):
    """A project transition would discard unsaved changes."""


class WorkspaceBackendMismatchError(WorkspaceError):
    """A project belongs to another storage backend."""


class WorkspaceBackend(str, Enum):
    JSON = "json"
    POSTGRESQL = "postgresql"


def require_text(value, label):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or "\x00" in value
    ):
        raise RepositoryValidationError(
            f"Invalid {label}."
        )

    return value


def freeze_document(document):
    data = encode_document(document)

    if len(data) > 32 * 1024 * 1024:
        raise RepositoryValidationError(
            "Workspace document exceeds 32 MiB."
        )

    return data


@dataclass(frozen=True, slots=True)
class WorkspaceProjectRef:
    backend: WorkspaceBackend
    project_id: str

    def __post_init__(self):
        if not isinstance(self.backend, WorkspaceBackend):
            raise RepositoryValidationError(
                "Invalid workspace backend."
            )

        require_text(self.project_id, "project identity")


@dataclass(frozen=True, slots=True)
class WorkspaceVersion:
    project: WorkspaceProjectRef
    revision: str
    concurrency_token: str

    def __post_init__(self):
        if not isinstance(
            self.project, WorkspaceProjectRef
        ):
            raise RepositoryValidationError(
                "Invalid project reference."
            )

        require_text(self.revision, "revision")
        require_text(
            self.concurrency_token,
            "concurrency token",
        )


@dataclass(frozen=True, slots=True)
class WorkspaceProjectInfo:
    reference: WorkspaceProjectRef
    name: str
    game: str

    def __post_init__(self):
        if not isinstance(
            self.reference, WorkspaceProjectRef
        ):
            raise RepositoryValidationError(
                "Invalid project reference."
            )

        require_text(self.name, "project name")
        require_text(self.game, "game")


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    info: WorkspaceProjectInfo
    version: WorkspaceVersion
    document_bytes: bytes

    def __post_init__(self):
        if not isinstance(
            self.info, WorkspaceProjectInfo
        ):
            raise RepositoryIntegrityError(
                "Invalid workspace project information."
            )

        if not isinstance(
            self.version, WorkspaceVersion
        ):
            raise RepositoryIntegrityError(
                "Invalid workspace version."
            )

        if self.info.reference != self.version.project:
            raise RepositoryIntegrityError(
                "Snapshot project identity mismatch."
            )

        if not isinstance(self.document_bytes, bytes):
            raise RepositoryIntegrityError(
                "Snapshot document must be immutable bytes."
            )

        try:
            document = json.loads(self.document_bytes)
        except (ValueError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid workspace document."
            ) from exc

        if freeze_document(document) != self.document_bytes:
            raise RepositoryIntegrityError(
                "Workspace document is not canonical."
            )

        if document.get("name") != self.info.name:
            raise RepositoryIntegrityError(
                "Snapshot project name mismatch."
            )

        if document.get("game") != self.info.game:
            raise RepositoryIntegrityError(
                "Snapshot game mismatch."
            )

    @classmethod
    def from_document(cls, info, version, document):
        return cls(
            info=info,
            version=version,
            document_bytes=freeze_document(document),
        )

    @property
    def document(self):
        return json.loads(self.document_bytes)

    @property
    def checksum(self):
        return sha256(self.document_bytes).hexdigest()


@dataclass(frozen=True, slots=True)
class WorkspaceSession:
    saved: WorkspaceSnapshot
    working_bytes: bytes

    def __post_init__(self):
        if not isinstance(self.saved, WorkspaceSnapshot):
            raise RepositoryIntegrityError(
                "Invalid saved workspace snapshot."
            )

        if not isinstance(self.working_bytes, bytes):
            raise RepositoryIntegrityError(
                "Working document must be immutable bytes."
            )

        document = json.loads(self.working_bytes)

        if freeze_document(document) != self.working_bytes:
            raise RepositoryIntegrityError(
                "Working document is not canonical."
            )

    @classmethod
    def from_snapshot(cls, snapshot):
        return cls(snapshot, snapshot.document_bytes)

    @property
    def document(self):
        return json.loads(self.working_bytes)

    @property
    def reference(self):
        return self.saved.info.reference

    @property
    def version(self):
        return self.saved.version

    @property
    def is_dirty(self):
        return self.working_bytes != self.saved.document_bytes

    @property
    def working_checksum(self):
        return sha256(self.working_bytes).hexdigest()

    def with_document(self, document):
        return WorkspaceSession(
            self.saved,
            freeze_document(document),
        )
