"""Game-independent historical lottery result models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo
import re


class NumberRole(StrEnum):
    MAIN = "main"
    BONUS = "bonus"


class BonusState(StrEnum):
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"
    PRESENT = "present"


class BonusStatus(StrEnum):
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"
    OFFICIAL = "official"
    RECONCILED = "reconciled"

    @property
    def canonical_state(self) -> BonusState:
        if self in (
            BonusStatus.OFFICIAL,
            BonusStatus.RECONCILED,
        ):
            return BonusState.PRESENT
        return BonusState(self.value)


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    OFFICIAL = "official"
    RECONCILED = "reconciled"
    DISPUTED = "disputed"


class PublicationStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


def _identifier(value: str, label: str) -> None:
    if (
        not isinstance(value, str)
        or not value.strip()
        or "\x00" in value
    ):
        raise ValueError(f"Invalid {label}")


def _positive(value: int, label: str) -> None:
    if type(value) is not int or value <= 0:
        raise ValueError(f"Invalid {label}")


def _date(value: date, label: str) -> None:
    if type(value) is not date:
        raise ValueError(f"Invalid {label}")


def _aware(value: datetime, label: str) -> None:
    if (
        not isinstance(value, datetime)
        or value.utcoffset() is None
    ):
        raise ValueError(f"{label} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class HistoricalNumberPool:
    code: str
    role: NumberRole
    values: tuple[int, ...]

    def __post_init__(self) -> None:
        _identifier(self.code, "pool code")

        if not isinstance(self.role, NumberRole):
            raise ValueError("Invalid number role")

        if not isinstance(self.values, tuple):
            raise ValueError("Pool values must be a tuple")

        if not self.values:
            raise ValueError("Number pool cannot be empty")

        for value in self.values:
            if type(value) is not int:
                raise ValueError("Number must be an integer")
            if not 0 <= value <= 32767:
                raise ValueError("Number outside storage range")

    def digit_text(self) -> str:
        """Render an ordered single-digit pool without losing zeros."""
        if any(value > 9 for value in self.values):
            raise ValueError("Pool is not a single-digit pool")

        return "".join(str(value) for value in self.values)


@dataclass(frozen=True, slots=True)
class HistoricalDrawKey:
    jurisdiction: str
    game: str
    draw_date: date
    draw_period: str

    def __post_init__(self) -> None:
        _identifier(self.jurisdiction, "jurisdiction")
        _identifier(self.game, "game")
        _identifier(self.draw_period, "draw period")
        _date(self.draw_date, "draw date")


@dataclass(frozen=True, slots=True)
class HistoricalResult:
    key: HistoricalDrawKey
    pools: tuple[HistoricalNumberPool, ...]
    bonus_state: BonusState

    def __post_init__(self) -> None:
        if not isinstance(self.key, HistoricalDrawKey):
            raise ValueError("Invalid drawing identity")

        if not isinstance(self.bonus_state, BonusState):
            raise ValueError("Invalid bonus state")

        if not isinstance(self.pools, tuple) or not self.pools:
            raise ValueError("At least one pool is required")

        if not all(
            isinstance(pool, HistoricalNumberPool)
            for pool in self.pools
        ):
            raise ValueError("Invalid number pool")

        codes = [pool.code for pool in self.pools]

        if len(set(codes)) != len(codes):
            raise ValueError("Duplicate pool codes")

        if not any(
            pool.role is NumberRole.MAIN
            for pool in self.pools
        ):
            raise ValueError("Main number pool required")

        has_bonus = any(
            pool.role is NumberRole.BONUS
            for pool in self.pools
        )

        if has_bonus != (
            self.bonus_state is BonusState.PRESENT
        ):
            raise ValueError("Bonus state does not match pools")

    def pool(self, code: str) -> HistoricalNumberPool:
        for pool in self.pools:
            if pool.code == code:
                return pool

        raise KeyError(code)

    def canonical_document(self) -> dict:
        """Return the accepted historical checksum document shape."""
        return {
            "jurisdiction": self.key.jurisdiction,
            "game": self.key.game,
            "draw_date": self.key.draw_date.isoformat(),
            "draw_period": self.key.draw_period,
            "bonus_state": self.bonus_state.value,
            "pools": [
                {
                    "code": pool.code,
                    "role": pool.role.value,
                    "values": list(pool.values),
                }
                for pool in sorted(
                    self.pools,
                    key=lambda item: item.code.encode("utf-8"),
                )
            ],
        }


@dataclass(frozen=True, slots=True)
class HistoricalDraw:
    draw_id: int
    game_id: int
    key: HistoricalDrawKey
    period_order: int
    timezone: str
    drawn_at: datetime | None = None

    def __post_init__(self) -> None:
        _positive(self.draw_id, "draw ID")
        _positive(self.game_id, "game ID")

        if not isinstance(self.key, HistoricalDrawKey):
            raise ValueError("Invalid drawing identity")

        if (
            type(self.period_order) is not int
            or not 0 <= self.period_order <= 32767
        ):
            raise ValueError("Invalid period order")

        _identifier(self.timezone, "timezone")
        ZoneInfo(self.timezone)

        if self.drawn_at is not None:
            _aware(self.drawn_at, "Draw timestamp")


@dataclass(frozen=True, slots=True)
class HistoricalRevision:
    revision_id: int
    draw_id: int
    game_id: int
    revision_number: int
    result: HistoricalResult
    result_checksum: str
    verification_status: VerificationStatus
    bonus_status: BonusStatus
    publication_status: PublicationStatus
    created_at: datetime
    rule_version_id: int | None = None
    draw_session_id: int | None = None
    historical_profile_id: int | None = None
    published_at: datetime | None = None
    revision_reason: str | None = None

    def __post_init__(self) -> None:
        for label, value in (
            ("revision ID", self.revision_id),
            ("draw ID", self.draw_id),
            ("game ID", self.game_id),
            ("revision number", self.revision_number),
        ):
            _positive(value, label)

        if not isinstance(self.result, HistoricalResult):
            raise ValueError("Invalid historical result")

        if not isinstance(self.result_checksum, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.result_checksum
        ):
            raise ValueError("Invalid result checksum")

        for value, expected_type in (
            (self.verification_status, VerificationStatus),
            (self.bonus_status, BonusStatus),
            (self.publication_status, PublicationStatus),
        ):
            if not isinstance(value, expected_type):
                raise ValueError("Invalid revision status")

        if self.bonus_status.canonical_state is not self.result.bonus_state:
            raise ValueError("Revision bonus status mismatch")

        for label, value in (
            ("rule version", self.rule_version_id),
            ("draw session", self.draw_session_id),
            ("historical profile", self.historical_profile_id),
        ):
            if value is not None:
                _positive(value, label)

        if (
            self.draw_session_id is not None
            and self.rule_version_id is None
        ):
            raise ValueError("Draw session requires a rule version")

        if self.historical_profile_id is not None and (
            self.rule_version_id is not None
            or self.draw_session_id is not None
        ):
            raise ValueError("Conflicting validation bases")

        _aware(self.created_at, "Creation timestamp")

        published = (
            self.publication_status
            is PublicationStatus.PUBLISHED
        )

        if published != (self.published_at is not None):
            raise ValueError("Publication timestamp mismatch")

        if self.published_at is not None:
            _aware(self.published_at, "Publication timestamp")

        if published and not (
            self.historical_profile_id is not None
            or (
                self.rule_version_id is not None
                and self.draw_session_id is not None
            )
        ):
            raise ValueError("Published revision requires validation basis")


@dataclass(frozen=True, slots=True)
class HistoricalDrawQuery:
    game_id: int
    date_from: date | None = None
    date_until: date | None = None
    month: int | None = None
    day: int | None = None
    draw_periods: tuple[str, ...] = ()
    verification_statuses: tuple[VerificationStatus, ...] = (
        VerificationStatus.OFFICIAL,
        VerificationStatus.RECONCILED,
    )
    limit: int = 100
    offset: int = 0

    def __post_init__(self) -> None:
        _positive(self.game_id, "game ID")

        for label, value in (
            ("start date", self.date_from),
            ("end date", self.date_until),
        ):
            if value is not None:
                _date(value, label)

        if (
            self.date_from is not None
            and self.date_until is not None
            and self.date_from > self.date_until
        ):
            raise ValueError("Reversed date range")

        if self.month is not None:
            if type(self.month) is not int or not 1 <= self.month <= 12:
                raise ValueError("Invalid month")

        if self.day is not None:
            if type(self.day) is not int or not 1 <= self.day <= 31:
                raise ValueError("Invalid day")

        if self.month is not None and self.day is not None:
            date(2000, self.month, self.day)

        if not isinstance(self.draw_periods, tuple):
            raise ValueError("Draw periods must be a tuple")

        for period in self.draw_periods:
            _identifier(period, "draw period")

        if len(set(self.draw_periods)) != len(self.draw_periods):
            raise ValueError("Duplicate draw periods")

        if not isinstance(self.verification_statuses, tuple):
            raise ValueError("Verification statuses must be a tuple")

        if not self.verification_statuses:
            raise ValueError("Verification filter cannot be empty")

        if not all(
            isinstance(status, VerificationStatus)
            for status in self.verification_statuses
        ):
            raise ValueError("Invalid verification filter")

        if len(set(self.verification_statuses)) != len(
            self.verification_statuses
        ):
            raise ValueError("Duplicate verification statuses")

        if type(self.limit) is not int or not 1 <= self.limit <= 1000:
            raise ValueError("Invalid page limit")

        if type(self.offset) is not int or self.offset < 0:
            raise ValueError("Invalid page offset")


@dataclass(frozen=True, slots=True)
class HistoricalDrawRecord:
    draw: HistoricalDraw
    revision: HistoricalRevision

    def __post_init__(self) -> None:
        if not isinstance(self.draw, HistoricalDraw):
            raise ValueError("Invalid draw")

        if not isinstance(self.revision, HistoricalRevision):
            raise ValueError("Invalid revision")

        if (
            self.draw.draw_id != self.revision.draw_id
            or self.draw.game_id != self.revision.game_id
            or self.draw.key != self.revision.result.key
        ):
            raise ValueError("Draw and revision identity mismatch")


@dataclass(frozen=True, slots=True)
class HistoricalDrawPage:
    records: tuple[HistoricalDrawRecord, ...]
    total: int
    limit: int
    offset: int

    def __post_init__(self) -> None:
        if type(self.total) is not int or self.total < 0:
            raise ValueError("Invalid total")

        if type(self.limit) is not int or not 1 <= self.limit <= 1000:
            raise ValueError("Invalid page limit")

        if type(self.offset) is not int or self.offset < 0:
            raise ValueError("Invalid page offset")

        if not isinstance(self.records, tuple):
            raise ValueError("Records must be a tuple")

        if not all(
            isinstance(record, HistoricalDrawRecord)
            for record in self.records
        ):
            raise ValueError("Invalid page record")

        if len(self.records) > self.limit:
            raise ValueError("Page exceeds limit")

        if len(self.records) > max(0, self.total - self.offset):
            raise ValueError("Page exceeds total")

        ids = [record.draw.draw_id for record in self.records]

        if len(set(ids)) != len(ids):
            raise ValueError("Duplicate drawing records")

    @property
    def has_more(self) -> bool:
        return self.offset + len(self.records) < self.total
