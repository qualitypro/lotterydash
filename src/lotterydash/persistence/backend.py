"""Explicit storage backend configuration.

The existing desktop application is not switched by this module.
Backend activation must be performed by the application service layer.
"""

from dataclasses import dataclass
from enum import Enum
import os

from .config import DatabaseConfig
from .connection import Database
from .exceptions import DatabaseConnectionError
from .repository_errors import (
    BackendUnavailableError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)


class StorageBackend(str, Enum):
    JSON = "json"
    POSTGRESQL = "postgresql"


@dataclass(frozen=True, slots=True)
class BackendSettings:
    backend: StorageBackend = StorageBackend.JSON

    @classmethod
    def from_environment(cls):
        value = os.environ.get(
            "LOTTERYDASH_STORAGE_BACKEND",
            "json",
        ).strip().lower()

        try:
            return cls(StorageBackend(value))
        except ValueError as exc:
            raise RepositoryValidationError(
                "Unsupported storage backend; "
                "expected json or postgresql"
            ) from exc


@dataclass(frozen=True, slots=True)
class BackendStatus:
    backend: StorageBackend
    available: bool
    database_name: str | None = None
    username: str | None = None
    migration_version: int | None = None


REQUIRED_MIGRATIONS = (1, 2, 3, 4, 5)

REQUIRED_SCHEMAS = frozenset({
    "system",
    "lottery",
    "workspace",
    "playslip",
    "printing",
    "ingestion",
    "analytics",
    "simulation",
    "account",
})


def check_backend(settings=None, database=None):
    """Validate the selected backend without writing records.

    PostgreSQL failures are raised, never converted into JSON mode.
    JSON mode does not require a database connection.
    """

    settings = settings or BackendSettings.from_environment()

    if settings.backend is StorageBackend.JSON:
        return BackendStatus(
            backend=StorageBackend.JSON,
            available=True,
        )

    if settings.backend is not StorageBackend.POSTGRESQL:
        raise RepositoryValidationError(
            "Invalid storage backend"
        )

    database = database or Database(
        DatabaseConfig.from_environment()
    )

    try:
        with database.transaction() as conn:
            conn.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )
            conn.execute("SET TRANSACTION READ ONLY")

            identity = conn.execute("""
                SELECT current_database() AS database,
                       current_user AS username
            """).fetchone()

            if (
                identity["database"] != "lotterydash"
                or identity["username"] != "lotterydash"
            ):
                raise RepositoryIntegrityError(
                    "Unexpected database identity"
                )

            schemas = {
                row["schema_name"]
                for row in conn.execute("""
                    SELECT schema_name
                    FROM information_schema.schemata
                """).fetchall()
            }

            if not REQUIRED_SCHEMAS.issubset(schemas):
                raise RepositoryIntegrityError(
                    "Required database schemas missing"
                )

            versions = tuple(
                row["version"]
                for row in conn.execute("""
                    SELECT version
                    FROM system.schema_migrations
                    ORDER BY version
                """).fetchall()
            )

            if versions != REQUIRED_MIGRATIONS:
                raise RepositoryIntegrityError(
                    "Unsupported database migration history"
                )

            return BackendStatus(
                backend=StorageBackend.POSTGRESQL,
                available=True,
                database_name=identity["database"],
                username=identity["username"],
                migration_version=versions[-1],
            )

    except DatabaseConnectionError as exc:
        raise BackendUnavailableError(
            "PostgreSQL connection unavailable; "
            "no automatic JSON fallback"
        ) from exc
