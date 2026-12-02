"""Storage-independent repository error contracts."""

from .exceptions import PersistenceError


class RepositoryError(PersistenceError):
    """Base repository operation failure."""


class RecordNotFoundError(RepositoryError):
    """Requested record does not exist."""


class RepositoryValidationError(RepositoryError):
    """Input violates a repository contract."""


class ConcurrentUpdateError(RepositoryError):
    """Optimistic concurrency token is stale."""

    def __init__(self, expected, actual):
        self.expected = expected
        self.actual = actual
        super().__init__(
            f"Concurrent update: expected version "
            f"{expected}, actual version {actual}"
        )


class RepositoryIntegrityError(RepositoryError):
    """Stored data failed integrity verification."""


class BackendUnavailableError(RepositoryError):
    """Configured storage backend is unavailable."""


class ProductionGateError(RepositoryError):
    """Operation requires explicit production approval."""


class DuplicateRecordError(RepositoryError):
    """A conflicting record already exists."""
