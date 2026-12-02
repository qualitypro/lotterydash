"""Legacy JSON workspace adapter for Linux desktop use."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import fcntl
import os
import stat

from ..projects import (
    load_project,
    save_project,
    project_filename,
)

from .workspace_models import (
    WorkspaceBackend,
    WorkspaceProjectRef,
    WorkspaceProjectInfo,
    WorkspaceVersion,
    WorkspaceSnapshot,
    WorkspaceBackendMismatchError,
    freeze_document,
)

from .repository_errors import (
    BackendUnavailableError,
    ConcurrentUpdateError,
    DuplicateRecordError,
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)


class JSONWorkspaceStore:

    backend = WorkspaceBackend.JSON

    def __init__(self, directory):
        self.directory = Path(directory).expanduser().resolve()

    @contextmanager
    def _lock(self, *, exclusive):
        try:
            self.directory.mkdir(
                parents=True,
                exist_ok=True,
            )

            lock_path = self.directory / ".workspace.lock"

            fd = os.open(
                lock_path,
                os.O_CREAT
                | os.O_RDWR
                | os.O_NOFOLLOW
                | os.O_NONBLOCK,
                0o600,
            )

            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise RepositoryIntegrityError(
                        "Workspace lock is not a regular file."
                    )

                fcntl.flock(
                    fd,
                    fcntl.LOCK_EX
                    if exclusive
                    else fcntl.LOCK_SH,
                )

                yield

            finally:
                os.close(fd)

        except OSError as exc:
            raise BackendUnavailableError(
                "JSON workspace storage unavailable."
            ) from exc

    def _path(self, reference):
        if not isinstance(reference, WorkspaceProjectRef):
            raise RepositoryValidationError(
                "Invalid project reference."
            )

        if reference.backend != self.backend:
            raise WorkspaceBackendMismatchError(
                "Project does not belong to JSON storage."
            )

        name = reference.project_id

        if (
            Path(name).name != name
            or not name.endswith(".lottery.json")
            or name.startswith(".")
        ):
            raise RepositoryValidationError(
                "Invalid JSON project filename."
            )

        path = self.directory / name

        if path.is_symlink():
            raise RepositoryIntegrityError(
                "Symbolic project links are not supported."
            )

        return path

    def _reference(self, path):
        return WorkspaceProjectRef(
            self.backend,
            path.name,
        )

    def _snapshot(self, path):
        if path.is_symlink():
            raise RepositoryIntegrityError(
                "Symbolic project links are not supported."
            )

        if not path.exists():
            raise RecordNotFoundError(
                f"Project not found: {path.name}"
            )

        if not path.is_file():
            raise RepositoryIntegrityError(
                "Project is not a regular file."
            )

        if path.stat().st_size > 32 * 1024 * 1024:
            raise RepositoryIntegrityError(
                "Project file exceeds 32 MiB."
            )

        before = path.read_bytes()

        try:
            document = load_project(path)

        except (ValueError, TypeError, KeyError) as exc:
            raise RepositoryIntegrityError(
                f"Invalid project: {path.name}"
            ) from exc

        after = path.read_bytes()

        if before != after:
            raise RepositoryIntegrityError(
                "Project changed while being read."
            )

        digest = sha256(after).hexdigest()

        reference = self._reference(path)

        info = WorkspaceProjectInfo(
            reference,
            document["name"],
            document["game"],
        )

        version = WorkspaceVersion(
            reference,
            digest,
            digest,
        )

        return WorkspaceSnapshot.from_document(
            info,
            version,
            document,
        )

    def list_projects(self):
        with self._lock(exclusive=False):
            return tuple(
                self._snapshot(path).info
                for path in sorted(
                    self.directory.glob("*.lottery.json")
                )
            )

    def open_project(self, reference):
        with self._lock(exclusive=False):
            return self._snapshot(
                self._path(reference)
            )

    def _prepare(self, document):
        import json

        prepared = json.loads(
            freeze_document(document)
        )

        for key in ("name", "game"):
            value = prepared.get(key)

            if (
                not isinstance(value, str)
                or not value.strip()
                or value != value.strip()
                or "\x00" in value
            ):
                raise RepositoryValidationError(
                    f"Invalid project {key}."
                )

        return prepared

    def create_project(self, document):
        prepared = self._prepare(document)

        filename = project_filename(prepared["name"])

        reference = WorkspaceProjectRef(
            self.backend,
            filename,
        )

        with self._lock(exclusive=True):
            path = self._path(reference)

            if path.exists():
                raise DuplicateRecordError(
                    f"Project already exists: {filename}"
                )

            try:
                save_project(
                    path,
                    prepared,
                    overwrite=False,
                )

            except FileExistsError as exc:
                raise DuplicateRecordError(
                    f"Project already exists: {filename}"
                ) from exc

            except (ValueError, TypeError, KeyError) as exc:
                raise RepositoryValidationError(
                    "Invalid project document."
                ) from exc

            return self._snapshot(path)

    def save_project(self, version, document):
        if not isinstance(version, WorkspaceVersion):
            raise RepositoryValidationError(
                "Invalid workspace version."
            )

        prepared = self._prepare(document)

        with self._lock(exclusive=True):
            path = self._path(version.project)

            current = self._snapshot(path)

            if current.version != version:
                raise ConcurrentUpdateError(
                    version,
                    current.version,
                )

            if prepared["game"] != current.info.game:
                raise RepositoryValidationError(
                    "Changing the project game is unsupported."
                )

            if (
                freeze_document(prepared)
                == current.document_bytes
            ):
                return current

            try:
                save_project(
                    path,
                    prepared,
                    overwrite=True,
                )

            except (ValueError, TypeError, KeyError) as exc:
                raise RepositoryValidationError(
                    "Invalid project document."
                ) from exc

            return self._snapshot(path)
