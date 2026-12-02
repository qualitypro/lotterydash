"""Transactional persistence for historical drawing results."""

from __future__ import annotations

import json

from collections import defaultdict
from datetime import datetime

from ..connection import Database

from ..historical_models import (
    BonusStatus,
    HistoricalDraw,
    HistoricalDrawKey,
    HistoricalNumberPool,
    HistoricalResult,
    HistoricalRevision,
    NumberRole,
    PublicationStatus,
    VerificationStatus,
)


class HistoricalIdentityConflict(ValueError):
    """An existing drawing has incompatible identity metadata."""


class HistoricalResultNotFound(LookupError):
    """A required drawing or revision does not exist."""


class PostgresHistoricalResultsRepository:

    def __init__(self, database=None):
        self.database = (
            database if database is not None else Database()
        )

    @staticmethod
    def _lock(connection):
        connection.execute(
            "SELECT lottery.lock_historical_write()"
        )

    @staticmethod
    def _draw_from_row(row):
        if row is None:
            return None

        return HistoricalDraw(
            draw_id=row["id"],
            game_id=row["game_id"],
            key=HistoricalDrawKey(
                jurisdiction=row["jurisdiction_code"],
                game=row["game_code"],
                draw_date=row["draw_date"],
                draw_period=row["draw_period"],
            ),
            period_order=row["period_order"],
            timezone=row["timezone"],
            drawn_at=row["drawn_at"],
        )

    @staticmethod
    def _draw_sql():
        return """
            SELECT
                d.*,
                g.code AS game_code,
                j.code AS jurisdiction_code
            FROM lottery.draws d
            JOIN lottery.games g
                ON g.id = d.game_id
            JOIN lottery.jurisdictions j
                ON j.id = g.jurisdiction_id
        """

    def _get_draw(self, connection, draw_id):
        row = connection.execute(
            self._draw_sql() + " WHERE d.id = %s",
            (draw_id,),
        ).fetchone()

        return self._draw_from_row(row)

    def get_draw(self, draw_id):
        with self.database.transaction() as connection:
            return self._get_draw(connection, draw_id)

    def _find_draw(self, connection, key):
        row = connection.execute(
            self._draw_sql() + """
                WHERE j.code = %s
                  AND g.code = %s
                  AND d.draw_date = %s
                  AND d.draw_period = %s
            """,
            (
                key.jurisdiction,
                key.game,
                key.draw_date,
                key.draw_period,
            ),
        ).fetchone()

        return self._draw_from_row(row)

    def find_draw(self, key):
        if not isinstance(key, HistoricalDrawKey):
            raise ValueError("Invalid drawing key")

        with self.database.transaction() as connection:
            return self._find_draw(connection, key)

    def ensure_draw(
        self,
        *,
        game_id,
        key,
        period_order,
        timezone,
        drawn_at=None,
    ):
        # Validate input before opening a transaction.
        HistoricalDraw(
            draw_id=1,
            game_id=game_id,
            key=key,
            period_order=period_order,
            timezone=timezone,
            drawn_at=drawn_at,
        )

        with self.database.transaction() as connection:

            self._lock(connection)

            catalog = connection.execute("""
                SELECT
                    g.code AS game_code,
                    j.code AS jurisdiction_code
                FROM lottery.games g
                JOIN lottery.jurisdictions j
                    ON j.id = g.jurisdiction_id
                WHERE g.id = %s
            """, (game_id,)).fetchone()

            if catalog is None:
                raise HistoricalResultNotFound(
                    "Game does not exist"
                )

            if (
                catalog["game_code"] != key.game
                or catalog["jurisdiction_code"] != key.jurisdiction
            ):
                raise HistoricalIdentityConflict(
                    "Game identity does not match drawing key"
                )

            existing = self._find_draw(connection, key)

            if existing is not None:
                if (
                    existing.game_id != game_id
                    or existing.period_order != period_order
                    or existing.timezone != timezone
                    or (
                        drawn_at is not None
                        and existing.drawn_at != drawn_at
                    )
                ):
                    raise HistoricalIdentityConflict(
                        "Existing drawing metadata differs"
                    )

                return existing

            row = connection.execute("""
                INSERT INTO lottery.draws (
                    game_id,
                    draw_date,
                    draw_period,
                    period_order,
                    timezone,
                    drawn_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                game_id,
                key.draw_date,
                key.draw_period,
                period_order,
                timezone,
                drawn_at,
            )).fetchone()

            return self._get_draw(connection, row["id"])

    def _get_revision(self, connection, revision_id):

        row = connection.execute("""
            SELECT *
            FROM lottery.draw_revisions
            WHERE id = %s
        """, (revision_id,)).fetchone()

        if row is None:
            return None

        draw = self._get_draw(connection, row["draw_id"])

        if draw is None:
            raise HistoricalResultNotFound(
                "Revision drawing does not exist"
            )

        numbers = connection.execute("""
            SELECT
                pool_code,
                number_role,
                position,
                number_value
            FROM lottery.draw_numbers
            WHERE revision_id = %s
            ORDER BY pool_code COLLATE "C", position
        """, (revision_id,)).fetchall()

        grouped = defaultdict(list)
        roles = {}

        for number in numbers:

            code = number["pool_code"]
            role = NumberRole(number["number_role"])

            if code in roles and roles[code] is not role:
                raise ValueError("Mixed number roles")

            roles[code] = role

            if number["position"] != len(grouped[code]) + 1:
                raise ValueError("Nonconsecutive number positions")

            grouped[code].append(number["number_value"])

        pools = tuple(
            HistoricalNumberPool(
                code=code,
                role=roles[code],
                values=tuple(values),
            )
            for code, values in grouped.items()
        )

        bonus_status = BonusStatus(row["bonus_status"])

        result = HistoricalResult(
            key=draw.key,
            pools=pools,
            bonus_state=bonus_status.canonical_state,
        )

        return HistoricalRevision(
            revision_id=row["id"],
            draw_id=row["draw_id"],
            game_id=row["game_id"],
            revision_number=row["revision_number"],
            result=result,
            result_checksum=row["result_checksum"].strip(),
            verification_status=VerificationStatus(
                row["verification_status"]
            ),
            bonus_status=bonus_status,
            publication_status=PublicationStatus(
                row["publication_status"]
            ),
            created_at=row["created_at"],
            rule_version_id=row["rule_version_id"],
            draw_session_id=row["draw_session_id"],
            historical_profile_id=row["historical_profile_id"],
            published_at=row["published_at"],
            revision_reason=row["revision_reason"],
        )

    def get_revision(self, revision_id):
        with self.database.transaction() as connection:
            # Keep multi-statement reconstruction consistent.
            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            return self._get_revision(connection, revision_id)

    def list_revisions(self, draw_id):
        with self.database.transaction() as connection:

            connection.execute(
                "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            )

            rows = connection.execute("""
                SELECT id
                FROM lottery.draw_revisions
                WHERE draw_id = %s
                ORDER BY revision_number
            """, (draw_id,)).fetchall()

            return tuple(
                self._get_revision(connection, row["id"])
                for row in rows
            )

    def create_draft_revision(
        self,
        *,
        draw_id,
        result,
        verification_status,
        bonus_status,
        revision_reason=None,
    ):
        if type(draw_id) is not int or draw_id <= 0:
            raise ValueError("Invalid drawing ID")

        if not isinstance(result, HistoricalResult):
            raise ValueError("Invalid historical result")

        if not isinstance(verification_status, VerificationStatus):
            raise ValueError("Invalid verification status")

        if not isinstance(bonus_status, BonusStatus):
            raise ValueError("Invalid bonus status")

        if bonus_status.canonical_state is not result.bonus_state:
            raise ValueError("Bonus status does not match result")

        if revision_reason is not None and (
            not isinstance(revision_reason, str)
            or "\x00" in revision_reason
        ):
            raise ValueError("Invalid revision reason")

        with self.database.transaction() as connection:

            # Acquire the accepted global write lock before row locks.
            self._lock(connection)

            draw = self._get_draw(connection, draw_id)

            if draw is None:
                raise HistoricalResultNotFound(
                    "Drawing does not exist"
                )

            if draw.key != result.key:
                raise HistoricalIdentityConflict(
                    "Result identity does not match drawing"
                )

            connection.execute("""
                SELECT id
                FROM lottery.draws
                WHERE id = %s
                FOR UPDATE
            """, (draw_id,))

            next_revision = connection.execute("""
                SELECT
                    COALESCE(MAX(revision_number), 0) + 1
                    AS next_revision
                FROM lottery.draw_revisions
                WHERE draw_id = %s
            """, (draw_id,)).fetchone()["next_revision"]

            checksum = connection.execute("""
                SELECT lottery.result_checksum_v1(
                    %s::jsonb
                ) AS checksum
            """, (
                json.dumps(result.canonical_document()),
            )).fetchone()["checksum"]

            row = connection.execute("""
                INSERT INTO lottery.draw_revisions (
                    draw_id,
                    game_id,
                    revision_number,
                    verification_status,
                    bonus_status,
                    result_checksum,
                    revision_reason
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                draw_id,
                draw.game_id,
                next_revision,
                verification_status.value,
                bonus_status.value,
                checksum,
                revision_reason,
            )).fetchone()

            revision_id = row["id"]

            values = [
                (
                    revision_id,
                    pool.code,
                    pool.role.value,
                    position,
                    value,
                )
                for pool in result.pools
                for position, value in enumerate(
                    pool.values, start=1
                )
            ]

            with connection.cursor() as cursor:
                cursor.executemany("""
                    INSERT INTO lottery.draw_numbers (
                        revision_id,
                        pool_code,
                        number_role,
                        position,
                        number_value
                    )
                    VALUES (%s, %s, %s, %s, %s)
                """, values)

            revision = self._get_revision(
                connection, revision_id
            )

            if revision.publication_status is not PublicationStatus.DRAFT:
                raise RuntimeError("Unexpected publication status")

            if (
                revision.result.canonical_document()
                != result.canonical_document()
            ):
                raise RuntimeError("Result round-trip mismatch")

            derived = connection.execute("""
                SELECT lottery.derived_result_checksum_v1(
                    %s
                ) AS checksum
            """, (revision_id,)).fetchone()["checksum"]

            if derived.strip() != revision.result_checksum:
                raise RuntimeError("Persisted checksum mismatch")

            return revision
