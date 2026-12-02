"""Transactional PostgreSQL schema migrations."""

import hashlib
import re
import time

from dataclasses import dataclass
from pathlib import Path

from .connection import Database
from .exceptions import PersistenceError


MIGRATION_DIRECTORY = Path(__file__).parent / "sql"

MIGRATION_PATTERN = re.compile(
    r"^(\d{3,})_([a-z0-9_]+)\.sql$"
)

ADVISORY_LOCK_ID = 763428119


class MigrationError(PersistenceError):
    """Migration validation or execution failure."""


@dataclass(frozen=True)
class Migration:
    version: int
    filename: str
    checksum: str
    sql: str


def discover_migrations(directory=None):
    directory = Path(
        directory or MIGRATION_DIRECTORY
    )

    if not directory.is_dir():
        raise MigrationError(
            "Migration directory not found."
        )

    migrations = []
    versions = set()

    for path in sorted(directory.glob("*.sql")):
        match = MIGRATION_PATTERN.fullmatch(
            path.name
        )

        if not match:
            raise MigrationError(
                f"Invalid migration filename: {path.name}"
            )

        version = int(match.group(1))

        if version < 1:
            raise MigrationError(
                "Migration versions must be positive."
            )

        if version in versions:
            raise MigrationError(
                f"Duplicate migration version: {version}"
            )

        content = path.read_bytes()

        migrations.append(
            Migration(
                version=version,
                filename=path.name,
                checksum=hashlib.sha256(
                    content
                ).hexdigest(),
                sql=content.decode("utf-8"),
            )
        )

        versions.add(version)

    if not migrations:
        raise MigrationError(
            "No SQL migrations found."
        )

    return sorted(
        migrations,
        key=lambda migration: migration.version,
    )


class MigrationRunner:
    def __init__(self, database=None, directory=None):
        self.database = database or Database()
        self.directory = directory

    @staticmethod
    def verify_database(connection):
        identity = connection.execute("""
            SELECT
                current_database() AS database,
                current_user AS username
        """).fetchone()

        if (
            identity["database"] != "lotterydash"
            or identity["username"] != "lotterydash"
        ):
            raise MigrationError(
                "Unexpected database identity."
            )

    @staticmethod
    def initialize_history(connection):
        connection.execute("""
            CREATE SCHEMA IF NOT EXISTS system
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS
                system.schema_migrations (
                    version INTEGER PRIMARY KEY
                        CHECK (version > 0),

                    filename TEXT NOT NULL UNIQUE,

                    checksum CHAR(64) NOT NULL
                        CHECK (
                            checksum ~ '^[0-9a-f]{64}$'
                        ),

                    applied_at TIMESTAMPTZ NOT NULL
                        DEFAULT CURRENT_TIMESTAMP,

                    execution_ms BIGINT NOT NULL
                        CHECK (execution_ms >= 0),

                    applied_by TEXT NOT NULL
                        DEFAULT CURRENT_USER
                )
        """)

    @staticmethod
    def applied_migrations(connection):
        rows = connection.execute("""
            SELECT version, filename, checksum
            FROM system.schema_migrations
            ORDER BY version
        """).fetchall()

        return {
            row["version"]: row
            for row in rows
        }

    @staticmethod
    def validate_history(migrations, applied):
        available = {
            migration.version: migration
            for migration in migrations
        }

        for version, record in applied.items():
            migration = available.get(version)

            if migration is None:
                raise MigrationError(
                    f"Applied migration missing: {version}"
                )

            if record["filename"] != migration.filename:
                raise MigrationError(
                    f"Migration filename changed: {version}"
                )

            if record["checksum"] != migration.checksum:
                raise MigrationError(
                    f"Migration checksum mismatch: {version}"
                )

        highest = max(applied, default=0)

        for migration in migrations:
            if (
                migration.version < highest
                and migration.version not in applied
            ):
                raise MigrationError(
                    "Out-of-order migration detected: "
                    f"{migration.filename}"
                )

    def apply(self):
        migrations = discover_migrations(
            self.directory
        )

        executed = []
        skipped = []

        with self.database.transaction() as connection:

            self.verify_database(connection)

            connection.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (ADVISORY_LOCK_ID,),
            )

            self.initialize_history(connection)

            applied = self.applied_migrations(
                connection
            )

            self.validate_history(
                migrations,
                applied,
            )

            for migration in migrations:

                if migration.version in applied:
                    skipped.append(
                        migration.filename
                    )
                    continue

                started = time.monotonic_ns()

                connection.execute(migration.sql)

                elapsed = (
                    time.monotonic_ns() - started
                ) // 1_000_000

                connection.execute("""
                    INSERT INTO system.schema_migrations (
                        version,
                        filename,
                        checksum,
                        execution_ms
                    )
                    VALUES (%s, %s, %s, %s)
                """, (
                    migration.version,
                    migration.filename,
                    migration.checksum,
                    elapsed,
                ))

                executed.append(
                    migration.filename
                )

        return {
            "applied": executed,
            "skipped": skipped,
        }
