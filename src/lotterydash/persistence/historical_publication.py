"""Transactional publication of historical lottery results.

Publication validates an explicitly selected validation
basis. It does not independently authenticate winning
numbers or infer historical game-rule effective dates.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from .connection import Database
from .historical_basis_resolver import (
    PostgresHistoricalBasisResolver,
)
from .historical_rule_policy import ResolutionKind


class HistoricalPublicationError(RuntimeError):
    """Publication service contract violation."""


class HistoricalRevisionNotFound(HistoricalPublicationError):
    """Requested historical revision does not exist."""


class PublicationBasis(str, Enum):
    EXISTING = "existing"
    HISTORICAL_PROFILE = "historical_profile"
    AUTO = "auto"


@dataclass(frozen=True, slots=True)
class HistoricalPublicationReceipt:
    revision_id: int
    draw_id: int
    revision_number: int
    result_checksum: str
    verification_status: str
    historical_profile_id: int | None
    rule_version_id: int | None
    draw_session_id: int | None
    published_at: datetime
    already_published: bool


class PostgresHistoricalPublicationService:
    """Publish existing historical revisions atomically.

    PostgreSQL remains the authority for structural
    validation, publication ordering and immutability.
    """

    def __init__(self, database=None):
        self._database = (
            database if database is not None else Database()
        )

    @staticmethod
    def _validate_revision_id(revision_id):
        if (
            type(revision_id) is not int
            or revision_id <= 0
            or revision_id > 9223372036854775807
        ):
            raise ValueError(
                "revision_id must be a positive bigint"
            )

    @staticmethod
    def _read_revision(connection, revision_id):
        return connection.execute(
            """
            SELECT
                id,
                draw_id,
                revision_number,
                result_checksum,
                verification_status,
                historical_profile_id,
                rule_version_id,
                draw_session_id,
                publication_status,
                published_at
            FROM lottery.draw_revisions
            WHERE id = %s
            """,
            (revision_id,),
        ).fetchone()

    @staticmethod
    def _make_receipt(row, already_published):
        if (
            row["publication_status"] != "published"
            or row["published_at"] is None
        ):
            raise HistoricalPublicationError(
                "Database did not return a published revision"
            )

        return HistoricalPublicationReceipt(
            revision_id=row["id"],
            draw_id=row["draw_id"],
            revision_number=row["revision_number"],
            result_checksum=row["result_checksum"].strip(),
            verification_status=row["verification_status"],
            historical_profile_id=row["historical_profile_id"],
            rule_version_id=row["rule_version_id"],
            draw_session_id=row["draw_session_id"],
            published_at=row["published_at"],
            already_published=already_published,
        )

    def publish(
        self,
        revision_id,
        *,
        basis=PublicationBasis.EXISTING,
    ):
        """Publish a revision and return a committed receipt.

        EXISTING requires an assigned validation basis.

        HISTORICAL_PROFILE explicitly requests resolution
        and binding of a compatible historical profile.

        AUTO resolves a verified historical rule or a unique
        compatible historical profile inside this transaction.

        PostgreSQL validation errors propagate unchanged.
        Any failure rolls back the entire transaction.
        """

        self._validate_revision_id(revision_id)

        if not isinstance(basis, PublicationBasis):
            raise ValueError("Invalid publication basis")

        with self._database.transaction() as connection:

            # Acquire the database's established historical
            # write lock before reading or modifying state.
            connection.execute(
                "SELECT lottery.lock_historical_write()"
            )

            before = self._read_revision(
                connection,
                revision_id,
            )

            if before is None:
                raise HistoricalRevisionNotFound(
                    f"Historical revision {revision_id} not found"
                )

            already_published = (
                before["publication_status"] == "published"
            )

            resolved_basis = None

            if basis is PublicationBasis.AUTO:

                resolved_basis = (
                    PostgresHistoricalBasisResolver(
                        database=self._database,
                    ).resolve_in_transaction(
                        connection,
                        revision_id,
                    )
                )

                if (
                    resolved_basis.revision_id != revision_id
                    or resolved_basis.result_checksum
                    != before["result_checksum"]
                    or resolved_basis.publication_status
                    != before["publication_status"]
                    or resolved_basis.already_published
                    is not already_published
                ):
                    raise HistoricalPublicationError(
                        "Automatic basis resolution changed "
                        "revision identity or state"
                    )

                if resolved_basis.kind is ResolutionKind.VERIFIED_RULE:

                    if (
                        resolved_basis.rule_version_id is None
                        or resolved_basis.draw_session_id is None
                        or resolved_basis.historical_profile_id
                        is not None
                    ):
                        raise HistoricalPublicationError(
                            "Invalid resolved historical rule basis"
                        )

                elif (
                    resolved_basis.kind
                    is ResolutionKind.HISTORICAL_PROFILE
                ):

                    if (
                        resolved_basis.historical_profile_id is None
                        or resolved_basis.rule_version_id is not None
                        or resolved_basis.draw_session_id is not None
                    ):
                        raise HistoricalPublicationError(
                            "Invalid resolved historical profile basis"
                        )

                else:
                    raise HistoricalPublicationError(
                        "Unknown automatic validation basis"
                    )

            elif basis is PublicationBasis.HISTORICAL_PROFILE:

                if before["rule_version_id"] is not None:
                    raise HistoricalPublicationError(
                        "Rule-based revisions cannot be rebound "
                        "to historical profiles"
                    )

                if (
                    not already_published
                    and before["historical_profile_id"] is None
                ):
                    connection.execute(
                        """
                        SELECT lottery.bind_historical_profile(%s)
                        """,
                        (revision_id,),
                    )

                elif (
                    already_published
                    and before["historical_profile_id"] is None
                ):
                    raise HistoricalPublicationError(
                        "Published revision has no historical profile"
                    )

            returned = connection.execute(
                """
                SELECT lottery.publish_draw_revision(%s)
                    AS revision_id
                """,
                (revision_id,),
            ).fetchone()

            if returned["revision_id"] != revision_id:
                raise HistoricalPublicationError(
                    "Publication returned an unexpected identity"
                )

            after = self._read_revision(
                connection,
                revision_id,
            )

            if after is None:
                raise HistoricalPublicationError(
                    "Published revision disappeared"
                )

            if (
                after["result_checksum"]
                != before["result_checksum"]
            ):
                raise HistoricalPublicationError(
                    "Publication changed the result checksum"
                )

            if (
                after["verification_status"]
                != before["verification_status"]
            ):
                raise HistoricalPublicationError(
                    "Publication changed verification status"
                )

            receipt = self._make_receipt(
                after,
                already_published,
            )

            if (
                basis is PublicationBasis.HISTORICAL_PROFILE
                and receipt.historical_profile_id is None
            ):
                raise HistoricalPublicationError(
                    "Historical profile binding was not persisted"
                )

            if resolved_basis is not None:

                if (
                    receipt.revision_id
                    != resolved_basis.revision_id
                    or receipt.rule_version_id
                    != resolved_basis.rule_version_id
                    or receipt.draw_session_id
                    != resolved_basis.draw_session_id
                    or receipt.historical_profile_id
                    != resolved_basis.historical_profile_id
                    or receipt.result_checksum
                    != resolved_basis.result_checksum
                ):
                    raise HistoricalPublicationError(
                        "Automatic validation basis was not preserved"
                    )

            if already_published:

                if (
                    receipt.published_at
                    != before["published_at"]
                    or receipt.rule_version_id
                    != before["rule_version_id"]
                    or receipt.draw_session_id
                    != before["draw_session_id"]
                    or receipt.historical_profile_id
                    != before["historical_profile_id"]
                ):
                    raise HistoricalPublicationError(
                        "Repeated publication changed existing state"
                    )

            derived = connection.execute(
                """
                SELECT lottery.derived_result_checksum_v1(%s)
                    AS checksum
                """,
                (revision_id,),
            ).fetchone()["checksum"]

            if derived != receipt.result_checksum:
                raise HistoricalPublicationError(
                    "Published canonical checksum mismatch"
                )

        # The transaction has committed before returning.
        return receipt
