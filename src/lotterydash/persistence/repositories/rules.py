"""Complete versioned game configuration and verification policy."""

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from types import MappingProxyType
from typing import Mapping, Protocol, runtime_checkable

from psycopg import sql

from ..repository_errors import (
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)

from .games import (
    PostgresGameRepository,
    positive_id,
)


def freeze(value):
    """Recursively protect configuration snapshots."""

    if isinstance(value, dict):
        return MappingProxyType({
            key: freeze(item)
            for key, item in value.items()
        })

    if isinstance(value, (list, tuple)):
        return tuple(freeze(item) for item in value)

    return value


@dataclass(frozen=True, slots=True)
class RuleVerification:
    game_active: bool
    baseline_timestamp: datetime | None
    core_rules_verified: bool
    official_rules_verified: bool
    validation_complete: bool
    historical_effective_date_verified: bool
    verification_status: str

    @property
    def production_eligible(self):
        """Rule-level eligibility, not permission to print."""

        return (
            self.game_active is True
            and self.baseline_timestamp is not None
            and self.core_rules_verified is True
            and self.official_rules_verified is True
            and self.validation_complete is True
            and self.historical_effective_date_verified is True
        )


@dataclass(frozen=True, slots=True)
class NumberPool:
    pool_id: int
    code: str
    name: str
    minimum_number: int
    maximum_number: int
    selection_count: int
    allow_duplicates: bool
    order_matters: bool
    display_order: int
    metadata: Mapping


@dataclass(frozen=True, slots=True)
class DrawSession:
    session_id: int
    code: str
    name: str
    scheduled_time: time | None
    sales_cutoff_time: time | None
    display_order: int
    metadata: Mapping


@dataclass(frozen=True, slots=True)
class PlayTypeConfiguration:
    play_type_id: int
    code: str
    name: str
    description: str | None
    display_order: int
    configuration: Mapping


@dataclass(frozen=True, slots=True)
class WagerOption:
    wager_id: int
    amount: Decimal
    currency_code: str
    label: str | None
    display_order: int


@dataclass(frozen=True, slots=True)
class GameOption:
    option_id: int
    code: str
    name: str
    value_type: str
    default_value: object
    configuration: Mapping
    is_required: bool
    display_order: int


@dataclass(frozen=True, slots=True)
class RuleConfiguration:
    rule_version_id: int
    game_id: int
    jurisdiction_code: str
    game_code: str
    game_name: str
    timezone: str
    version_number: int
    effective_from: date
    effective_until: date | None
    description: str | None
    source_url: str | None
    verification: RuleVerification
    metadata: Mapping
    game_metadata: Mapping
    number_pools: tuple[NumberPool, ...]
    draw_sessions: tuple[DrawSession, ...]
    play_types: tuple[PlayTypeConfiguration, ...]
    wager_options: tuple[WagerOption, ...]
    game_options: tuple[GameOption, ...]

    def applies_on(self, on_date):
        if type(on_date) is not date:
            raise RepositoryValidationError(
                "Expected an effective date"
            )

        return (
            self.effective_from <= on_date
            and (
                self.effective_until is None
                or on_date < self.effective_until
            )
        )

    def require_production_eligible(self, on_date):
        if not self.applies_on(on_date):
            raise RepositoryValidationError(
                "Rule is not effective on requested date"
            )

        if not self.verification.production_eligible:
            raise RepositoryValidationError(
                "Rule is not eligible for production use"
            )

        return self


@runtime_checkable
class GameRuleRepository(Protocol):

    def get_configuration(
        self,
        rule_version_id: int,
    ) -> RuleConfiguration:
        ...

    def find_configuration(
        self,
        game_id: int,
        on_date: date,
    ) -> RuleConfiguration | None:
        ...


CONFIGURATION_SELECT = """
    SELECT
        r.*,
        g.code AS game_code,
        g.name AS game_name,
        g.timezone,
        g.is_active AS game_active,
        g.metadata AS game_metadata,
        j.code AS jurisdiction_code
    FROM lottery.game_rule_versions r
    JOIN lottery.games g
      ON g.id = r.game_id
    JOIN lottery.jurisdictions j
      ON j.id = g.jurisdiction_id
"""


class PostgresGameRuleRepository(
    PostgresGameRepository
):
    """Read complete rule configuration in one snapshot."""

    @staticmethod
    def _children(conn, table, rule_id):
        allowed = {
            "number_pools",
            "draw_sessions",
            "play_types",
            "wager_options",
            "game_options",
        }

        if table not in allowed:
            raise RepositoryValidationError(
                "Unsupported configuration table"
            )

        query = sql.SQL("""
            SELECT *
            FROM lottery.{}
            WHERE rule_version_id = %s
            ORDER BY display_order, id
        """).format(sql.Identifier(table))

        return conn.execute(
            query,
            (rule_id,),
        ).fetchall()

    def _build_configuration(self, conn, row):
        rule_id = row["id"]
        metadata = row["metadata"]
        game_metadata = row["game_metadata"]

        verification = RuleVerification(
            game_active=row["game_active"] is True,
            baseline_timestamp=row["verified_at"],
            core_rules_verified=(
                game_metadata.get(
                    "core_rules_verified"
                ) is True
            ),
            official_rules_verified=(
                game_metadata.get(
                    "official_rules_verified"
                ) is True
            ),
            validation_complete=(
                metadata.get(
                    "validation_complete"
                ) is True
            ),
            historical_effective_date_verified=(
                metadata.get(
                    "historical_effective_date_verified"
                ) is True
            ),
            verification_status=str(
                game_metadata.get(
                    "verification_status",
                    "unknown",
                )
            ),
        )

        pools = tuple(
            NumberPool(
                pool_id=r["id"],
                code=r["code"],
                name=r["name"],
                minimum_number=r["minimum_number"],
                maximum_number=r["maximum_number"],
                selection_count=r["selection_count"],
                allow_duplicates=r["allow_duplicates"],
                order_matters=r["order_matters"],
                display_order=r["display_order"],
                metadata=freeze(r["metadata"]),
            )
            for r in self._children(
                conn, "number_pools", rule_id
            )
        )

        sessions = tuple(
            DrawSession(
                session_id=r["id"],
                code=r["code"],
                name=r["name"],
                scheduled_time=r["scheduled_time"],
                sales_cutoff_time=r["sales_cutoff_time"],
                display_order=r["display_order"],
                metadata=freeze(r["metadata"]),
            )
            for r in self._children(
                conn, "draw_sessions", rule_id
            )
        )

        play_types = tuple(
            PlayTypeConfiguration(
                play_type_id=r["id"],
                code=r["code"],
                name=r["name"],
                description=r["description"],
                display_order=r["display_order"],
                configuration=freeze(
                    r["configuration"]
                ),
            )
            for r in self._children(
                conn, "play_types", rule_id
            )
        )

        wagers = tuple(
            WagerOption(
                wager_id=r["id"],
                amount=r["amount"],
                currency_code=r["currency_code"],
                label=r["label"],
                display_order=r["display_order"],
            )
            for r in self._children(
                conn, "wager_options", rule_id
            )
        )

        options = tuple(
            GameOption(
                option_id=r["id"],
                code=r["code"],
                name=r["name"],
                value_type=r["value_type"],
                default_value=freeze(
                    r["default_value"]
                ),
                configuration=freeze(
                    r["configuration"]
                ),
                is_required=r["is_required"],
                display_order=r["display_order"],
            )
            for r in self._children(
                conn, "game_options", rule_id
            )
        )

        return RuleConfiguration(
            rule_version_id=rule_id,
            game_id=row["game_id"],
            jurisdiction_code=row["jurisdiction_code"],
            game_code=row["game_code"],
            game_name=row["game_name"],
            timezone=row["timezone"],
            version_number=row["version_number"],
            effective_from=row["effective_from"],
            effective_until=row["effective_until"],
            description=row["description"],
            source_url=row["source_url"],
            verification=verification,
            metadata=freeze(metadata),
            game_metadata=freeze(game_metadata),
            number_pools=pools,
            draw_sessions=sessions,
            play_types=play_types,
            wager_options=wagers,
            game_options=options,
        )

    def get_configuration(self, rule_version_id):
        positive_id(
            rule_version_id,
            "Rule version ID",
        )

        with self._read() as conn:
            row = conn.execute(
                CONFIGURATION_SELECT + """
                    WHERE r.id = %s
                """,
                (rule_version_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Rule configuration not found"
                )

            return self._build_configuration(
                conn, row
            )

    def find_configuration(self, game_id, on_date):
        positive_id(game_id, "Game ID")

        if type(on_date) is not date:
            raise RepositoryValidationError(
                "Effective date must be a date"
            )

        with self._read() as conn:
            self._require_game(conn, game_id)

            rows = conn.execute(
                CONFIGURATION_SELECT + """
                    WHERE r.game_id = %s
                      AND r.effective_period @> %s::date
                """,
                (game_id, on_date),
            ).fetchall()

            if len(rows) > 1:
                raise RepositoryIntegrityError(
                    "Overlapping rule configurations"
                )

            if not rows:
                return None

            return self._build_configuration(
                conn, rows[0]
            )
