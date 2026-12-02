"""Read-only PostgreSQL adapter for historical intelligence.

Only current official/reconciled Pick 3 results are analyzed.
No database writes, migrations or ticket operations.
"""

from __future__ import annotations

from lotterydash.historical_intelligence import (
    HistoricalObservation,
    IntelligenceFilter,
    IntelligenceResult,
    analyze,
)

from lotterydash.persistence.connection import Database


class HistoricalIntelligenceRepository:

    def __init__(self, database=None):

        self.database = (
            database if database is not None
            else Database()
        )

    @staticmethod
    def _query(filters):

        if not isinstance(filters, IntelligenceFilter):
            raise TypeError("Expected IntelligenceFilter")

        clauses = [
            "c.game_id = %s",
            "c.draw_date <= %s",
            "c.verification_status IN "
            "('official', 'reconciled')",
            "c.draw_period = ANY(%s::text[])",
        ]

        values = [
            4,
            filters.as_of,
            list(filters.sessions),
        ]

        if filters.month is not None:

            clauses.append(
                "EXTRACT(MONTH FROM c.draw_date) = %s"
            )

            values.append(filters.month)

        if filters.day is not None:

            clauses.append(
                "EXTRACT(DAY FROM c.draw_date) = %s"
            )

            values.append(filters.day)

        if filters.year_from is not None:

            clauses.append(
                "EXTRACT(YEAR FROM c.draw_date) >= %s"
            )

            values.append(filters.year_from)

        if filters.year_until is not None:

            clauses.append(
                "EXTRACT(YEAR FROM c.draw_date) <= %s"
            )

            values.append(filters.year_until)

        statement = """
            SELECT
                c.draw_date,
                c.draw_period,
                c.bonus_status,
                array_agg(
                    n.number_value ORDER BY n.position
                ) FILTER (
                    WHERE n.pool_code = 'main'
                ) AS digits,
                array_agg(
                    n.position ORDER BY n.position
                ) FILTER (
                    WHERE n.pool_code = 'main'
                ) AS positions,
                array_agg(
                    n.number_value ORDER BY n.position
                ) FILTER (
                    WHERE n.pool_code = 'fireball'
                ) AS fireballs,
                array_agg(
                    n.position ORDER BY n.position
                ) FILTER (
                    WHERE n.pool_code = 'fireball'
                ) AS fireball_positions,
                count(n.revision_id) AS number_count,
                count(*) FILTER (
                    WHERE
                        (n.pool_code = 'main'
                         AND n.number_role = 'main')
                        OR
                        (n.pool_code = 'fireball'
                         AND n.number_role = 'bonus')
                ) AS valid_role_count
            FROM lottery.current_draw_results c
            LEFT JOIN lottery.draw_numbers n
              ON n.revision_id = c.revision_id
            WHERE
        """ + " AND ".join(clauses) + """
            GROUP BY
                c.draw_id,
                c.draw_date,
                c.draw_period,
                c.period_order,
                c.bonus_status
            ORDER BY
                c.draw_date DESC,
                c.period_order DESC,
                c.draw_id DESC
        """

        return statement, tuple(values)

    @staticmethod
    def _decode(row):

        if isinstance(row, dict):

            values = (
                row["draw_date"],
                row["draw_period"],
                row["bonus_status"],
                row["digits"],
                row["positions"],
                row["fireballs"],
                row["fireball_positions"],
                row["number_count"],
                row["valid_role_count"],
            )

        else:

            values = tuple(row)

        (
            draw_date,
            session,
            bonus_status,
            digits,
            positions,
            fireballs,
            fireball_positions,
            number_count,
            valid_role_count,
        ) = values

        if tuple(positions or ()) != (1, 2, 3):

            raise ValueError(
                "Invalid historical main digit positions"
            )

        if number_count != valid_role_count:

            raise ValueError(
                "Unexpected historical number pool or role"
            )

        fireballs = tuple(fireballs or ())

        if len(fireballs) > 1:

            raise ValueError(
                "Multiple historical Fireball values"
            )

        if bonus_status in ("official", "reconciled"):

            if (
                len(fireballs) != 1
                or tuple(fireball_positions or ()) != (1,)
            ):

                raise ValueError(
                    "Published Fireball value missing or invalid"
                )

        elif bonus_status in ("unknown", "not_applicable"):

            if fireballs:

                raise ValueError(
                    "Unexpected historical Fireball value"
                )

        else:

            raise ValueError(
                "Unknown historical bonus status"
            )

        if number_count != 3 + len(fireballs):

            raise ValueError(
                "Invalid historical number count"
            )

        return HistoricalObservation(
            draw_date=draw_date,
            session=session,
            digits=tuple(digits or ()),
            fireball=(
                fireballs[0] if fireballs else None
            ),
        )

    def load_observations(self, filters):

        statement, values = self._query(filters)

        with self.database.transaction() as conn:

            conn.execute(
                "SET TRANSACTION ISOLATION LEVEL "
                "REPEATABLE READ READ ONLY"
            )

            read_only = conn.execute("""
                SELECT current_setting(
                    'transaction_read_only'
                ) AS read_only
            """).fetchone()

            value = (
                read_only["read_only"]
                if isinstance(read_only, dict)
                else read_only[0]
            )

            if value != "on":

                raise RuntimeError(
                    "Historical intelligence requires "
                    "a read-only transaction"
                )

            row = conn.execute("""
                SELECT
                    g.id,
                    g.code,
                    j.code AS jurisdiction_code
                FROM lottery.games g
                JOIN lottery.jurisdictions j
                  ON j.id = g.jurisdiction_id
                WHERE g.id = 4
            """).fetchone()

            if row is None:

                raise RuntimeError(
                    "Florida Pick 3 catalog entry missing"
                )

            identity = (
                (
                    row["id"],
                    row["code"],
                    row["jurisdiction_code"],
                )
                if isinstance(row, dict)
                else tuple(row)
            )

            if identity != (4, "pick3", "US-FL"):

                raise RuntimeError(
                    "Historical game identity mismatch"
                )

            rows = conn.execute(
                statement, values
            ).fetchall()

            observations = tuple(
                self._decode(row)
                for row in rows
            )

            if len({
                observation.key
                for observation in observations
            }) != len(observations):

                raise ValueError(
                    "Duplicate historical drawing identities"
                )

            if not all(
                filters.includes(observation)
                for observation in observations
            ):

                raise ValueError(
                    "Historical query returned "
                    "an out-of-scope observation"
                )

            return observations

    def analyze(
        self,
        filters: IntelligenceFilter
    ) -> IntelligenceResult:

        observations = self.load_observations(
            filters
        )

        return analyze(
            observations, filters
        )
