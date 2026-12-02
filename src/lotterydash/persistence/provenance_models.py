"""Immutable historical ingestion and provenance domain records."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
import json
import math
from decimal import Decimal
import re
from uuid import UUID


class ProvenanceValidationError(ValueError):
    """Invalid provenance domain data."""


class BatchTransitionError(ProvenanceValidationError):
    """Unsupported import batch lifecycle transition."""


class SourceType(StrEnum):
    OFFICIAL_ARCHIVE = "official_archive"
    REST_API = "rest_api"
    MANUAL = "manual"


class ImportBatchStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in {
            self.COMPLETED,
            self.FAILED,
            self.CANCELLED,
        }


class ComparisonStatus(StrEnum):
    UNVERIFIED = "unverified"
    MATCHED = "matched"
    CONFLICTING = "conflicting"
    OFFICIAL = "official"
    PARTIAL = "partial"


def require(condition, message):
    if not condition:
        raise ProvenanceValidationError(message)


def positive_id(value, label):
    require(
        type(value) is int
        and 1 <= value <= 9223372036854775807,
        f"{label} must be a positive bigint",
    )
    return value


def uuid_value(value, label):
    require(
        isinstance(value, UUID),
        f"{label} must be a UUID",
    )
    return value


def nonblank(value, label):
    require(
        type(value) is str
        and bool(value.strip())
        and "\x00" not in value,
        f"{label} must be nonblank text",
    )

    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise ProvenanceValidationError(
            f"{label} contains invalid Unicode"
        ) from exc

    return value


def optional_text(value, label):
    if value is not None:
        nonblank(value, label)
    return value


def boolean(value, label):
    require(
        type(value) is bool,
        f"{label} must be boolean",
    )
    return value


def timestamp(value, label):
    require(
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() is not None,
        f"{label} must be timezone-aware",
    )
    return value


def calendar_date(value, label):
    if value is not None:
        require(
            type(value) is date,
            f"{label} must be a calendar date",
        )
    return value


def checksum(value, label):
    require(
        type(value) is str
        and re.fullmatch(r"[0-9a-f]{64}", value) is not None,
        f"{label} must be a lowercase SHA-256 digest",
    )
    return value


def enum_value(value, expected, label):
    require(
        isinstance(value, expected),
        f"{label} must be {expected.__name__}",
    )
    return value


def _validate_json(value, ancestors):
    kind = type(value)

    if value is None or kind in (bool, int):
        return

    if kind is float:
        require(
            math.isfinite(value),
            "JSON numbers must be finite",
        )
        return

    if kind is Decimal:
        require(
            value.is_finite(),
            "JSON numbers must be finite",
        )
        return

    if kind is str:
        require("\x00" not in value, "JSON contains NUL")

        try:
            value.encode("utf-8")
        except UnicodeError as exc:
            raise ProvenanceValidationError(
                "JSON contains invalid Unicode"
            ) from exc

        return

    require(
        kind in (dict, list),
        "Unsupported JSON value",
    )

    identity = id(value)

    require(
        identity not in ancestors,
        "Circular JSON document",
    )

    ancestors.add(identity)

    try:
        if kind is dict:
            for key, child in value.items():
                require(
                    type(key) is str,
                    "JSON object keys must be strings",
                )
                _validate_json(key, ancestors)
                _validate_json(child, ancestors)
        else:
            for child in value:
                _validate_json(child, ancestors)
    finally:
        ancestors.remove(identity)


# Explicit resource limits for provenance JSON.
# These are application limits, not PostgreSQL's full numeric range.
_JSON_MAX_INTEGER_DIGITS = 4300
_JSON_MAX_FRACTIONAL_DIGITS = 16383


def _json_number_text(value):
    """Canonical finite JSON number without context rounding."""

    if type(value) is int:
        value = Decimal(value)

    elif type(value) is float:
        require(
            math.isfinite(value),
            "JSON numbers must be finite",
        )
        # A float may already have lost source precision.
        # Preserve its shortest round-trip decimal representation.
        value = Decimal(repr(value))

    require(
        type(value) is Decimal and value.is_finite(),
        "Invalid JSON number",
    )

    if value.is_zero():
        return "0"

    sign, digits, exponent = value.as_tuple()

    # Remove insignificant trailing zeros without Decimal.normalize(),
    # which could round using the current decimal context.
    end = len(digits)

    while end > 1 and digits[end - 1] == 0:
        end -= 1
        exponent += 1

    digits = digits[:end]

    integer_digits = max(1, len(digits) + exponent)
    fractional_digits = max(0, -exponent)

    require(
        integer_digits <= _JSON_MAX_INTEGER_DIGITS,
        "JSON integer magnitude exceeds application limit",
    )

    require(
        fractional_digits <= _JSON_MAX_FRACTIONAL_DIGITS,
        "JSON fractional precision exceeds application limit",
    )

    text = "".join(str(digit) for digit in digits)

    if exponent >= 0:
        text += "0" * exponent

    else:
        point = len(text) + exponent

        if point <= 0:
            text = "0." + ("0" * -point) + text
        else:
            text = text[:point] + "." + text[point:]

    return ("-" if sign else "") + text


def _json_encode_exact(value):
    """Serialize validated JSON values without binary float conversion."""

    kind = type(value)

    if value is None:
        return "null"

    if kind is bool:
        return "true" if value else "false"

    if kind in (int, float, Decimal):
        return _json_number_text(value)

    if kind is str:
        return json.dumps(value, ensure_ascii=False)

    if kind is list:
        return "[" + ",".join(
            _json_encode_exact(child)
            for child in value
        ) + "]"

    if kind is dict:
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False)
            + ":"
            + _json_encode_exact(value[key])
            for key in sorted(value)
        ) + "}"

    raise ProvenanceValidationError(
        "Unsupported JSON value"
    )


def _json_decode_exact(encoded):
    """Decode JSON using exact integers and decimal fractions."""

    def reject_constant(value):
        raise ProvenanceValidationError(
            f"Invalid JSON constant: {value}"
        )

    def unique_pairs(pairs):
        result = {}

        for key, value in pairs:
            require(
                key not in result,
                "Duplicate JSON object key",
            )

            result[key] = value

        return result

    return json.loads(
        encoded,
        parse_int=int,
        parse_float=Decimal,
        parse_constant=reject_constant,
        object_pairs_hook=unique_pairs,
    )


@dataclass(frozen=True, slots=True)
class FrozenJSON:
    """Defensive immutable, numerically lossless JSON snapshot.

    Decimal fractions are returned as Decimal values.
    Integral canonical values are returned as integers.
    Numeric strings remain strings.

    This representation is not the PostgreSQL payload checksum
    format. Database checksums must be calculated by PostgreSQL.
    """

    encoded: str

    def __post_init__(self):
        require(
            type(self.encoded) is str,
            "Encoded JSON must be text",
        )

        try:
            value = _json_decode_exact(self.encoded)

            _validate_json(value, set())

            normalized = _json_encode_exact(value)

        except (
            ValueError,
            TypeError,
            OverflowError,
            ArithmeticError,
            RecursionError,
        ) as exc:
            raise ProvenanceValidationError(
                "Invalid JSON snapshot"
            ) from exc

        object.__setattr__(self, "encoded", normalized)

    @classmethod
    def from_value(cls, value):
        try:
            _validate_json(value, set())

            return cls(_json_encode_exact(value))

        except (
            ValueError,
            TypeError,
            OverflowError,
            ArithmeticError,
            RecursionError,
        ) as exc:
            raise ProvenanceValidationError(
                "Invalid JSON value"
            ) from exc

    def value(self):
        return _json_decode_exact(self.encoded)

    def object(self) -> dict:
        result = self.value()

        require(
            type(result) is dict,
            "JSON object required",
        )

        return result


EMPTY_OBJECT = FrozenJSON("{}")


def json_object(value, label):
    require(
        isinstance(value, FrozenJSON),
        f"{label} must be a FrozenJSON snapshot",
    )

    require(
        type(value.value()) is dict,
        f"{label} must contain a JSON object",
    )

    return value


def allowed_batch_transitions(status):
    enum_value(status, ImportBatchStatus, "status")

    if status is ImportBatchStatus.PENDING:
        return frozenset({
            ImportBatchStatus.RUNNING,
            ImportBatchStatus.CANCELLED,
        })

    if status is ImportBatchStatus.RUNNING:
        return frozenset({
            ImportBatchStatus.COMPLETED,
            ImportBatchStatus.FAILED,
            ImportBatchStatus.CANCELLED,
        })

    return frozenset()


def require_batch_transition(current, target):
    enum_value(current, ImportBatchStatus, "current")
    enum_value(target, ImportBatchStatus, "target")

    if target not in allowed_batch_transitions(current):
        raise BatchTransitionError(
            f"Invalid batch transition: {current} -> {target}"
        )


@dataclass(frozen=True, slots=True)
class DataSourceDefinition:
    code: str
    name: str
    source_type: SourceType
    website_url: str | None = None
    attribution: str | None = None
    is_active: bool = True
    configuration: FrozenJSON = EMPTY_OBJECT

    def __post_init__(self):
        nonblank(self.code, "code")
        nonblank(self.name, "name")
        enum_value(self.source_type, SourceType, "source_type")
        optional_text(self.website_url, "website_url")
        optional_text(self.attribution, "attribution")
        boolean(self.is_active, "is_active")
        json_object(self.configuration, "configuration")


@dataclass(frozen=True, slots=True)
class DataSource:
    source_id: int
    definition: DataSourceDefinition
    created_at: datetime

    def __post_init__(self):
        positive_id(self.source_id, "source_id")

        require(
            isinstance(self.definition, DataSourceDefinition),
            "Invalid source definition",
        )

        timestamp(self.created_at, "created_at")


@dataclass(frozen=True, slots=True)
class GameDataSourceDefinition:
    game_id: int
    source_id: int
    external_game_code: str
    endpoint_url: str | None = None
    is_enabled: bool = False
    capabilities: FrozenJSON = EMPTY_OBJECT

    def __post_init__(self):
        positive_id(self.game_id, "game_id")
        positive_id(self.source_id, "source_id")
        nonblank(self.external_game_code, "external_game_code")
        optional_text(self.endpoint_url, "endpoint_url")
        boolean(self.is_enabled, "is_enabled")
        json_object(self.capabilities, "capabilities")


@dataclass(frozen=True, slots=True)
class GameDataSource:
    game_data_source_id: int
    definition: GameDataSourceDefinition

    def __post_init__(self):
        positive_id(
            self.game_data_source_id,
            "game_data_source_id",
        )

        require(
            isinstance(
                self.definition,
                GameDataSourceDefinition,
            ),
            "Invalid game source definition",
        )


@dataclass(frozen=True, slots=True)
class ImportBatchRequest:
    game_data_source_id: int
    game_id: int
    requested_from: date | None = None
    requested_until: date | None = None
    artifact_sha256: str | None = None
    metadata: FrozenJSON = EMPTY_OBJECT

    def __post_init__(self):
        positive_id(
            self.game_data_source_id,
            "game_data_source_id",
        )

        positive_id(self.game_id, "game_id")

        calendar_date(self.requested_from, "requested_from")
        calendar_date(self.requested_until, "requested_until")

        if (
            self.requested_from is not None
            and self.requested_until is not None
        ):
            require(
                self.requested_until >= self.requested_from,
                "Invalid requested date range",
            )

        if self.artifact_sha256 is not None:
            checksum(
                self.artifact_sha256,
                "artifact_sha256",
            )

        json_object(self.metadata, "metadata")


@dataclass(frozen=True, slots=True)
class ImportBatch:
    batch_id: UUID
    request: ImportBatchRequest
    status: ImportBatchStatus
    created_at: datetime
    completed_at: datetime | None = None

    def __post_init__(self):
        uuid_value(self.batch_id, "batch_id")

        require(
            isinstance(self.request, ImportBatchRequest),
            "Invalid batch request",
        )

        enum_value(self.status, ImportBatchStatus, "status")
        timestamp(self.created_at, "created_at")

        require(
            self.status.terminal
            == (self.completed_at is not None),
            "Terminal status and completion timestamp disagree",
        )

        if self.completed_at is not None:
            timestamp(self.completed_at, "completed_at")

            require(
                self.completed_at >= self.created_at,
                "Completion precedes creation",
            )


@dataclass(frozen=True, slots=True)
class SourceObservationInput:
    batch_id: UUID
    game_data_source_id: int
    game_id: int
    draw_id: int
    external_draw_id: str
    payload: FrozenJSON
    comparison_status: ComparisonStatus
    revision_id: int | None = None

    def __post_init__(self):
        uuid_value(self.batch_id, "batch_id")

        positive_id(
            self.game_data_source_id,
            "game_data_source_id",
        )

        positive_id(self.game_id, "game_id")
        positive_id(self.draw_id, "draw_id")
        nonblank(self.external_draw_id, "external_draw_id")
        json_object(self.payload, "payload")

        enum_value(
            self.comparison_status,
            ComparisonStatus,
            "comparison_status",
        )

        if self.revision_id is not None:
            positive_id(self.revision_id, "revision_id")

        if self.comparison_status is ComparisonStatus.MATCHED:
            require(
                self.revision_id is not None,
                "Matched observation requires a revision",
            )


@dataclass(frozen=True, slots=True)
class SourceObservation:
    observation_id: int
    observation: SourceObservationInput
    payload_checksum: str
    observed_at: datetime

    def __post_init__(self):
        positive_id(self.observation_id, "observation_id")

        require(
            isinstance(
                self.observation,
                SourceObservationInput,
            ),
            "Invalid source observation",
        )

        checksum(self.payload_checksum, "payload_checksum")
        timestamp(self.observed_at, "observed_at")


@dataclass(frozen=True, slots=True)
class ImportErrorInput:
    batch_id: UUID
    error_code: str
    message: str
    external_draw_id: str | None = None
    payload: FrozenJSON | None = None

    def __post_init__(self):
        uuid_value(self.batch_id, "batch_id")
        nonblank(self.error_code, "error_code")
        nonblank(self.message, "message")
        optional_text(self.external_draw_id, "external_draw_id")

        require(
            self.payload is None
            or isinstance(self.payload, FrozenJSON),
            "Invalid error payload",
        )


@dataclass(frozen=True, slots=True)
class ImportErrorRecord:
    error_id: int
    error: ImportErrorInput
    created_at: datetime

    def __post_init__(self):
        positive_id(self.error_id, "error_id")

        require(
            isinstance(self.error, ImportErrorInput),
            "Invalid import error",
        )

        timestamp(self.created_at, "created_at")
