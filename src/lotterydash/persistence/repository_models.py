"""Storage-independent repository value objects."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID
import json

from .repository_errors import (
    RepositoryValidationError,
    RepositoryIntegrityError,
)


def encode_document(document: dict[str, Any]) -> bytes:
    """Encode a JSON-compatible document deterministically."""
    if not isinstance(document, dict):
        raise RepositoryValidationError(
            "Document must be a JSON object"
        )

    try:
        return json.dumps(
            document,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise RepositoryValidationError(
            "Document is not JSON-compatible"
        ) from exc


@dataclass(frozen=True, slots=True)
class ProjectToken:
    project_id: UUID
    revision_number: int
    lock_version: int

    def __post_init__(self):
        if not isinstance(self.project_id, UUID):
            raise RepositoryValidationError(
                "Project identifier must be a UUID"
            )

        if (
            type(self.revision_number) is not int
            or self.revision_number < 1
        ):
            raise RepositoryValidationError(
                "Revision number must be positive"
            )

        if (
            type(self.lock_version) is not int
            or self.lock_version < 0
        ):
            raise RepositoryValidationError(
                "Lock version must be nonnegative"
            )


@dataclass(frozen=True, slots=True)
class ProjectSummary:
    token: ProjectToken
    name: str
    game_code: str | None
    status: str
    updated_at: datetime
    rule_version_id: int | None = None
    mapping_revision_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ProjectSnapshot:
    summary: ProjectSummary
    revision_id: UUID
    document_bytes: bytes

    def __post_init__(self):
        if not isinstance(self.document_bytes, bytes):
            raise RepositoryValidationError(
                "Snapshot document must be immutable bytes"
            )

        try:
            document = json.loads(self.document_bytes)
        except (ValueError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid snapshot document"
            ) from exc

        if encode_document(document) != self.document_bytes:
            raise RepositoryIntegrityError(
                "Snapshot document is not canonical"
            )

    @classmethod
    def from_document(
        cls,
        summary,
        revision_id,
        document,
    ):
        return cls(
            summary,
            revision_id,
            encode_document(document),
        )

    @property
    def document(self):
        # Return a fresh copy on every access.
        return json.loads(self.document_bytes)

    @property
    def document_checksum(self):
        # Canonical snapshot checksum, not original file hash.
        return sha256(self.document_bytes).hexdigest()


@dataclass(frozen=True, slots=True)
class GameSummary:
    game_id: int
    jurisdiction_code: str
    code: str
    name: str
    is_active: bool


@dataclass(frozen=True, slots=True)
class RuleSummary:
    rule_version_id: int
    game_id: int
    version_number: int
    effective_from: str
    effective_until: str | None
    verified_at: datetime | None


@dataclass(frozen=True, slots=True)
class MappingSummary:
    mapping_revision_id: UUID
    template_version_id: UUID
    revision_number: int
    coordinate_system: str
    field_count: int
    approval_status: str


@dataclass(frozen=True, slots=True)
class CalibrationSummary:
    profile_id: UUID
    printer_id: UUID
    mapping_revision_id: UUID
    profile_name: str
    version_number: int
    is_verified: bool
    offset_count: int


@dataclass(frozen=True, slots=True)
class FieldOffset:
    field_key: str
    x_offset_mm: Decimal
    y_offset_mm: Decimal


@dataclass(frozen=True, slots=True)
class BinaryAsset:
    asset_id: UUID
    filename: str
    media_type: str | None
    checksum: str
    content: bytes

    def __post_init__(self):
        if not isinstance(self.content, bytes):
            raise RepositoryValidationError(
                "Asset content must be immutable bytes"
            )

        actual = sha256(self.content).hexdigest()

        if actual != self.checksum:
            raise RepositoryIntegrityError(
                f"Asset checksum mismatch: {self.filename}"
            )

    @property
    def size_bytes(self):
        return len(self.content)


@dataclass(frozen=True, slots=True)
class PrintJobSummary:
    job_id: UUID
    project_revision_id: UUID
    mapping_revision_id: UUID
    calibration_profile_id: UUID
    printer_id: UUID
    status: str
    is_test: bool
    copies: int
