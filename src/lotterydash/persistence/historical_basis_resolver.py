"""Transactional historical validation basis resolution.

Rule eligibility is separate from winning-result
compatibility. Ticket-selection definitions are never
implicitly interpreted as winning-result definitions.

The resolver binds a draft but does not publish it.
"""

from dataclasses import dataclass

from .connection import Database

from .historical_rule_policy import (
    HistoricalRuleEvidence,
    ResolutionKind,
    positive_id,
    select_historical_rule,
)


class HistoricalBasisError(ValueError):
    """Invalid historical validation basis."""


class HistoricalBasisNotFound(HistoricalBasisError):
    """Historical revision does not exist."""


def require(condition, message):
    if not condition:
        raise HistoricalBasisError(message)


def identifier(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and "\x00" not in value
    )


def smallint(value):
    return type(value) is int and 0 <= value <= 32767


@dataclass(frozen=True, slots=True)
class HistoricalBasisReceipt:

    revision_id: int
    kind: ResolutionKind

    rule_version_id: int | None
    draw_session_id: int | None
    historical_profile_id: int | None

    result_checksum: str
    publication_status: str

    already_published: bool


def validate_result_definition(definition, document):
    """Validate a canonical result against explicit rules.

    Definition format version 1:

    {
        "version": 1,
        "bonus_states": ["present"],
        "pools": [
            {
                "code": "main",
                "role": "main",
                "minimum": 0,
                "maximum": 9,
                "count": 3,
                "allow_duplicates": true,
                "order_matters": true,
                "required": true
            }
        ]
    }

    Pool ordering is preserved. Unordered pools are
    not silently sorted or otherwise rewritten.
    """

    require(
        isinstance(definition, dict),
        "Explicit historical result definition required",
    )

    require(
        type(definition.get("version")) is int
        and definition["version"] == 1,
        "Unsupported result definition version",
    )

    require(
        isinstance(document, dict),
        "Invalid canonical result document",
    )

    bonus_states = definition.get("bonus_states")

    require(
        isinstance(bonus_states, list)
        and bool(bonus_states)
        and all(
            isinstance(state, str)
            and state in {
                "unknown",
                "not_applicable",
                "present",
            }
            for state in bonus_states
        )
        and len(set(bonus_states)) == len(bonus_states),
        "Invalid bonus-state policy",
    )

    pools = definition.get("pools")

    require(
        isinstance(pools, list) and bool(pools),
        "Result definition requires number pools",
    )

    definitions = {}

    for pool in pools:

        require(
            isinstance(pool, dict),
            "Invalid result pool definition",
        )

        code = pool.get("code")

        require(
            identifier(code),
            "Invalid result pool code",
        )

        require(
            code not in definitions,
            "Duplicate result pool definition",
        )

        require(
            pool.get("role") in ("main", "bonus"),
            "Invalid result pool role",
        )

        minimum = pool.get("minimum")
        maximum = pool.get("maximum")
        count = pool.get("count")

        require(
            smallint(minimum)
            and smallint(maximum)
            and minimum <= maximum,
            "Invalid result pool range",
        )

        require(
            smallint(count) and count > 0,
            "Invalid result pool count",
        )

        for field in (
            "allow_duplicates",
            "order_matters",
            "required",
        ):

            require(
                type(pool.get(field)) is bool,
                f"Invalid result pool flag: {field}",
            )

        require(
            pool["allow_duplicates"]
            or count <= maximum - minimum + 1,
            "Impossible distinct number selection",
        )

        definitions[code] = pool

    require(
        any(
            pool["role"] == "main" and pool["required"]
            for pool in definitions.values()
        ),
        "Required main result pool missing",
    )

    bonus_definitions = [
        pool
        for pool in definitions.values()
        if pool["role"] == "bonus"
    ]

    require(
        "present" not in bonus_states
        or bool(bonus_definitions),
        "Present bonus requires a bonus pool",
    )

    require(
        not any(
            pool["required"]
            for pool in bonus_definitions
        )
        or set(bonus_states) == {"present"},
        "Required bonus conflicts with bonus policy",
    )

    state = document.get("bonus_state")

    require(
        state in bonus_states,
        "Unsupported result bonus state",
    )

    result_pools = document.get("pools")

    require(
        isinstance(result_pools, list)
        and bool(result_pools),
        "Result requires number pools",
    )

    seen = set()
    has_bonus = False

    for actual in result_pools:

        require(
            isinstance(actual, dict),
            "Invalid result pool",
        )

        code = actual.get("code")

        require(
            identifier(code),
            "Invalid result pool code",
        )

        require(
            code in definitions,
            "Unknown result pool",
        )

        require(
            code not in seen,
            "Duplicate result pool",
        )

        seen.add(code)

        expected = definitions[code]

        require(
            actual.get("role") == expected["role"],
            "Result pool role mismatch",
        )

        values = actual.get("values")

        require(
            isinstance(values, list)
            and len(values) == expected["count"],
            "Result pool count mismatch",
        )

        require(
            all(
                smallint(value)
                and expected["minimum"]
                    <= value
                    <= expected["maximum"]
                for value in values
            ),
            "Result number outside allowed range",
        )

        require(
            expected["allow_duplicates"]
            or len(set(values)) == len(values),
            "Duplicate result number prohibited",
        )

        if expected["role"] == "bonus":
            has_bonus = True

    require(
        all(
            not pool["required"] or code in seen
            for code, pool in definitions.items()
        ),
        "Required result pool missing",
    )

    require(
        has_bonus == (state == "present"),
        "Result bonus presence mismatch",
    )


class PostgresHistoricalBasisResolver:

    def __init__(self, database=None):
        self.database = database or Database()

    @staticmethod
    def _read_revision(connection, revision_id):

        row = connection.execute(
            """
            SELECT
                r.*,
                d.draw_date,
                d.draw_period
            FROM lottery.draw_revisions r
            JOIN lottery.draws d
              ON d.id = r.draw_id
             AND d.game_id = r.game_id
            WHERE r.id = %s
            """,
            (revision_id,),
        ).fetchone()

        if row is None:
            raise HistoricalBasisNotFound(
                f"Historical revision {revision_id} not found"
            )

        return row

    @staticmethod
    def _receipt(row, already_published):

        profile_id = row["historical_profile_id"]
        rule_id = row["rule_version_id"]
        session_id = row["draw_session_id"]

        if profile_id is not None:

            require(
                rule_id is None and session_id is None,
                "Conflicting validation bases",
            )

            kind = ResolutionKind.HISTORICAL_PROFILE

        else:

            require(
                rule_id is not None
                and session_id is not None,
                "Incomplete rule validation basis",
            )

            kind = ResolutionKind.VERIFIED_RULE

        return HistoricalBasisReceipt(
            revision_id=row["id"],
            kind=kind,
            rule_version_id=rule_id,
            draw_session_id=session_id,
            historical_profile_id=profile_id,
            result_checksum=row["result_checksum"],
            publication_status=row["publication_status"],
            already_published=already_published,
        )

    def resolve(self, revision_id):

        positive_id(revision_id, "revision_id")

        with self.database.transaction() as connection:

            receipt = self.resolve_in_transaction(
                connection,
                revision_id,
            )

        return receipt

    def resolve_in_transaction(
        self,
        connection,
        revision_id,
    ):
        """Resolve using the caller's existing transaction.

        The caller must roll back the transaction if
        resolution fails. No commit occurs here.
        """

        positive_id(revision_id, "revision_id")

        require(
            not connection.autocommit,
            "Historical resolution requires a transaction",
        )

        connection.execute(
            "SELECT lottery.lock_historical_write()"
        )

        before = self._read_revision(
            connection,
            revision_id,
        )

        if before["publication_status"] == "published":

            return self._receipt(
                before,
                already_published=True,
            )

        require(
            before["publication_status"] == "draft",
            "Expected a draft historical revision",
        )

        # Maintain the same lock order as publication.
        connection.execute(
            """
            SELECT id
            FROM lottery.draws
            WHERE id = %s
            FOR UPDATE
            """,
            (before["draw_id"],),
        ).fetchone()

        connection.execute(
            """
            SELECT id
            FROM lottery.draw_revisions
            WHERE id = %s
            FOR UPDATE
            """,
            (revision_id,),
        ).fetchone()

        rules = connection.execute(
            """
            SELECT
                r.*,
                g.metadata AS game_metadata
            FROM lottery.game_rule_versions r
            JOIN lottery.games g
              ON g.id = r.game_id
            WHERE r.game_id = %s
              AND r.effective_period @> %s::date
            ORDER BY r.id
            """,
            (
                before["game_id"],
                before["draw_date"],
            ),
        ).fetchall()

        evidence = tuple(
            HistoricalRuleEvidence(
                rule_version_id=row["id"],
                game_id=row["game_id"],
                effective_from=row["effective_from"],
                effective_until=row["effective_until"],
                verified_timestamp_present=(
                    row["verified_at"] is not None
                ),
                core_rules_verified=(
                    row["game_metadata"].get(
                        "core_rules_verified"
                    ) is True
                ),
                official_rules_verified=(
                    row["game_metadata"].get(
                        "official_rules_verified"
                    ) is True
                ),
                validation_complete=(
                    row["metadata"].get(
                        "validation_complete"
                    ) is True
                ),
                historical_effective_date_verified=(
                    row["metadata"].get(
                        "historical_effective_date_verified"
                    ) is True
                ),
                source_url=row["source_url"],
            )
            for row in rules
        )

        selection = select_historical_rule(
            game_id=before["game_id"],
            drawing_date=before["draw_date"],
            candidates=evidence,
        )

        checksum = connection.execute(
            """
            SELECT lottery.derived_result_checksum_v1(
                %s
            ) AS checksum
            """,
            (revision_id,),
        ).fetchone()["checksum"]

        require(
            checksum == before["result_checksum"],
            "Historical result checksum mismatch",
        )

        if selection.kind is ResolutionKind.VERIFIED_RULE:

            rule = next(
                row for row in rules
                if row["id"] == selection.rule_version_id
            )

            session = connection.execute(
                """
                SELECT id
                FROM lottery.draw_sessions
                WHERE rule_version_id = %s
                  AND code = %s
                """,
                (
                    rule["id"],
                    before["draw_period"],
                ),
            ).fetchone()

            require(
                session is not None,
                "Verified rule drawing session mismatch",
            )

            document = connection.execute(
                """
                SELECT lottery.result_document_v1(
                    %s
                ) AS document
                """,
                (revision_id,),
            ).fetchone()["document"]

            validate_result_definition(
                rule["metadata"].get(
                    "historical_result_definition"
                ),
                document,
            )

            # Never replace an explicit, conflicting basis
            # silently. Require deliberate reconciliation.
            require(
                before["historical_profile_id"] is None,
                "Existing profile conflicts with verified rule",
            )

            require(
                before["rule_version_id"]
                in (None, rule["id"]),
                "Existing rule binding conflicts",
            )

            require(
                before["draw_session_id"]
                in (None, session["id"]),
                "Existing session binding conflicts",
            )

            connection.execute(
                """
                UPDATE lottery.draw_revisions
                SET rule_version_id = %s,
                    draw_session_id = %s
                WHERE id = %s
                """,
                (
                    rule["id"],
                    session["id"],
                    revision_id,
                ),
            )

        else:

            require(
                before["rule_version_id"] is None
                and before["draw_session_id"] is None,
                "Existing rule lacks verified historical evidence",
            )

            profile_id = connection.execute(
                """
                SELECT lottery.resolve_historical_profile(
                    %s
                ) AS profile_id
                """,
                (revision_id,),
            ).fetchone()["profile_id"]

            require(
                before["historical_profile_id"]
                in (None, profile_id),
                "Existing historical profile conflicts",
            )

            bound_id = connection.execute(
                """
                SELECT lottery.bind_historical_profile(
                    %s
                ) AS profile_id
                """,
                (revision_id,),
            ).fetchone()["profile_id"]

            require(
                bound_id == profile_id,
                "Historical profile resolution changed",
            )

        after = self._read_revision(
            connection,
            revision_id,
        )

        # Resolution may change only validation basis IDs.
        mutable = {
            "rule_version_id",
            "draw_session_id",
            "historical_profile_id",
        }

        require(
            {
                key: value
                for key, value in before.items()
                if key not in mutable
            }
            ==
            {
                key: value
                for key, value in after.items()
                if key not in mutable
            },
            "Validation binding altered revision content",
        )

        receipt = self._receipt(
            after,
            already_published=False,
        )

        require(
            receipt.kind is selection.kind,
            "Unexpected validation basis",
        )

        return receipt
