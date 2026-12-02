"""Read-only PostgreSQL game catalog repository."""

from contextlib import contextmanager
from datetime import date

import psycopg

from ..connection import Database
from ..exceptions import DatabaseConnectionError
from ..repository_errors import (
    BackendUnavailableError,
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)
from ..repository_models import (
    GameSummary,
    RuleSummary,
)


GAME_SELECT = """
    SELECT
        g.id AS game_id,
        j.code AS jurisdiction_code,
        g.code,
        g.name,
        g.is_active
    FROM lottery.games g
    JOIN lottery.jurisdictions j
      ON j.id = g.jurisdiction_id
"""


def nonblank(value, label):
    if not isinstance(value, str) or not value.strip():
        raise RepositoryValidationError(
            f"{label} must be nonblank text"
        )

    return value.strip()


def positive_id(value, label):
    if type(value) is not int or value < 1:
        raise RepositoryValidationError(
            f"{label} must be a positive integer"
        )

    return value


def game_summary(row):
    return GameSummary(
        game_id=row["game_id"],
        jurisdiction_code=row["jurisdiction_code"],
        code=row["code"],
        name=row["name"],
        is_active=row["is_active"],
    )


def rule_summary(row):
    return RuleSummary(
        rule_version_id=row["id"],
        game_id=row["game_id"],
        version_number=row["version_number"],
        effective_from=row["effective_from"].isoformat(),
        effective_until=(
            row["effective_until"].isoformat()
            if row["effective_until"] is not None
            else None
        ),
        verified_at=row["verified_at"],
    )


class PostgresGameRepository:
    """Read-only access to the versioned lottery catalog."""

    def __init__(self, database=None):
        self.database = (
            database if database is not None
            else Database()
        )

    @contextmanager
    def _read(self):
        try:
            with self.database.transaction() as conn:
                conn.execute(
                    "SET TRANSACTION ISOLATION LEVEL "
                    "REPEATABLE READ"
                )
                conn.execute(
                    "SET TRANSACTION READ ONLY"
                )

                identity = conn.execute("""
                    SELECT
                        current_database() AS database,
                        current_user AS username
                """).fetchone()

                if (
                    identity["database"] != "lotterydash"
                    or identity["username"] != "lotterydash"
                ):
                    raise RepositoryIntegrityError(
                        "Unexpected database identity"
                    )

                yield conn

        except (
            DatabaseConnectionError,
            psycopg.OperationalError,
        ) as exc:
            raise BackendUnavailableError(
                "PostgreSQL game catalog unavailable"
            ) from exc

    def list_games(
        self,
        *,
        include_inactive=False,
    ):
        if type(include_inactive) is not bool:
            raise RepositoryValidationError(
                "include_inactive must be boolean"
            )

        with self._read() as conn:
            rows = conn.execute(
                GAME_SELECT + """
                    WHERE (%s OR g.is_active)
                    ORDER BY j.code, g.code
                """,
                (include_inactive,),
            ).fetchall()

            return tuple(
                game_summary(row) for row in rows
            )

    def get_game(
        self,
        jurisdiction_code,
        game_code,
    ):
        jurisdiction_code = nonblank(
            jurisdiction_code,
            "Jurisdiction code",
        ).upper()

        game_code = nonblank(
            game_code,
            "Game code",
        ).lower()

        with self._read() as conn:
            row = conn.execute(
                GAME_SELECT + """
                    WHERE j.code = %s
                      AND g.code = %s
                """,
                (jurisdiction_code, game_code),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Game not found"
                )

            return game_summary(row)

    def resolve_game(
        self,
        jurisdiction_code,
        name,
    ):
        """Resolve an exact code or registered alias."""

        jurisdiction_code = nonblank(
            jurisdiction_code,
            "Jurisdiction code",
        ).upper()

        name = nonblank(name, "Game name")

        with self._read() as conn:
            rows = conn.execute(
                GAME_SELECT + """
                    WHERE j.code = %s
                      AND (
                          lower(g.code) = lower(%s)
                          OR EXISTS (
                              SELECT 1
                              FROM lottery.game_aliases a
                              WHERE a.game_id = g.id
                                AND a.jurisdiction_id = j.id
                                AND lower(btrim(a.alias))
                                    = lower(%s)
                          )
                      )
                    ORDER BY g.id
                """,
                (jurisdiction_code, name, name),
            ).fetchall()

            if not rows:
                raise RecordNotFoundError(
                    "Game code or alias not found"
                )

            if len(rows) != 1:
                raise RepositoryIntegrityError(
                    "Ambiguous game alias"
                )

            return game_summary(rows[0])

    def list_aliases(self, game_id):
        positive_id(game_id, "Game ID")

        with self._read() as conn:
            self._require_game(conn, game_id)

            rows = conn.execute("""
                SELECT alias
                FROM lottery.game_aliases
                WHERE game_id = %s
                ORDER BY lower(alias), id
            """, (game_id,)).fetchall()

            return tuple(
                row["alias"] for row in rows
            )

    @staticmethod
    def _require_game(conn, game_id):
        row = conn.execute("""
            SELECT id
            FROM lottery.games
            WHERE id = %s
        """, (game_id,)).fetchone()

        if row is None:
            raise RecordNotFoundError(
                "Game ID not found"
            )

    def list_rules(self, game_id):
        positive_id(game_id, "Game ID")

        with self._read() as conn:
            self._require_game(conn, game_id)

            rows = conn.execute("""
                SELECT *
                FROM lottery.game_rule_versions
                WHERE game_id = %s
                ORDER BY version_number
            """, (game_id,)).fetchall()

            return tuple(
                rule_summary(row) for row in rows
            )

    def get_rule(self, rule_version_id):
        positive_id(
            rule_version_id,
            "Rule version ID",
        )

        with self._read() as conn:
            row = conn.execute("""
                SELECT *
                FROM lottery.game_rule_versions
                WHERE id = %s
            """, (rule_version_id,)).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Rule version not found"
                )

            return rule_summary(row)

    def find_effective_rule(self, game_id, on_date):
        """Find a dated rule without certifying it."""

        positive_id(game_id, "Game ID")

        if type(on_date) is not date:
            raise RepositoryValidationError(
                "Effective date must be a date"
            )

        with self._read() as conn:
            self._require_game(conn, game_id)

            rows = conn.execute("""
                SELECT *
                FROM lottery.game_rule_versions
                WHERE game_id = %s
                  AND effective_period @> %s::date
            """, (game_id, on_date)).fetchall()

            if len(rows) > 1:
                raise RepositoryIntegrityError(
                    "Overlapping effective rules"
                )

            return (
                rule_summary(rows[0])
                if rows else None
            )
