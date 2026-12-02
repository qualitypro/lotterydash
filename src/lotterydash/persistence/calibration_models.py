"""Immutable printer and calibration repository snapshots."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from uuid import UUID
import json

from .repository_errors import RepositoryIntegrityError
from .repository_models import encode_document


def require(condition, message):
    if not condition:
        raise RepositoryIntegrityError(message)


def require_uuid(value, name):
    require(isinstance(value, UUID), f"Invalid {name}")


def require_text(value, name):
    require(
        isinstance(value, str) and bool(value.strip()),
        f"Invalid {name}",
    )


def require_timestamp(value, name):
    require(
        isinstance(value, datetime)
        and value.utcoffset() is not None,
        f"Invalid {name}",
    )


def require_decimal(value, name, positive=False):
    require(
        isinstance(value, Decimal) and value.is_finite(),
        f"Invalid {name}",
    )

    if positive:
        require(value > 0, f"Nonpositive {name}")


def freeze_document(value):
    try:
        require(isinstance(value, dict), "Expected JSON object")
        return encode_document(value)
    except RepositoryIntegrityError:
        raise
    except Exception as exc:
        raise RepositoryIntegrityError(
            "Invalid stored JSON document"
        ) from exc


@dataclass(frozen=True, slots=True)
class PrinterSnapshot:
    printer_id: UUID
    device_key: str
    name: str
    manufacturer: str | None
    model: str | None
    driver_name: str | None
    device_uri: str | None
    is_active: bool
    configuration_bytes: bytes
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_row(cls, row):
        require_uuid(row["id"], "printer identifier")
        require_text(row["device_key"], "device key")
        require_text(row["name"], "printer name")

        require(
            type(row["is_active"]) is bool,
            "Invalid printer activation status",
        )

        require_timestamp(row["created_at"], "creation time")
        require_timestamp(row["updated_at"], "update time")

        require(
            row["updated_at"] >= row["created_at"],
            "Invalid printer timestamp ordering",
        )

        return cls(
            printer_id=row["id"],
            device_key=row["device_key"],
            name=row["name"],
            manufacturer=row["manufacturer"],
            model=row["model"],
            driver_name=row["driver_name"],
            device_uri=row["device_uri"],
            is_active=row["is_active"],
            configuration_bytes=freeze_document(
                row["configuration"]
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def configuration(self):
        return json.loads(self.configuration_bytes)


@dataclass(frozen=True, slots=True)
class CalibrationProfileSnapshot:
    profile_id: UUID
    printer_id: UUID
    template_version_id: UUID
    mapping_revision_id: UUID
    profile_name: str
    version_number: int
    coordinate_system: str
    x_offset_mm: Decimal
    y_offset_mm: Decimal
    x_scale: Decimal
    y_scale: Decimal
    rotation_degrees: Decimal
    mark_diameter_mm: Decimal
    is_verified: bool
    verified_at: datetime | None
    offset_count: int
    source_document_bytes: bytes
    source_checksum: str | None
    metadata_bytes: bytes
    created_at: datetime

    @classmethod
    def from_row(cls, row):
        for key in (
            "id",
            "printer_id",
            "template_version_id",
            "mapping_revision_id",
        ):
            require_uuid(row[key], key)

        require_text(row["profile_name"], "profile name")

        require(
            type(row["version_number"]) is int
            and row["version_number"] >= 1,
            "Invalid calibration version",
        )

        require(
            row["coordinate_system"] == "physical_mm",
            "Unsupported calibration coordinate system",
        )

        for key in (
            "x_offset_mm",
            "y_offset_mm",
            "rotation_degrees",
        ):
            require_decimal(row[key], key)

        for key in (
            "x_scale",
            "y_scale",
            "mark_diameter_mm",
        ):
            require_decimal(row[key], key, positive=True)

        require(
            type(row["is_verified"]) is bool,
            "Invalid calibration verification status",
        )

        require(
            row["is_verified"]
            == (row["verified_at"] is not None),
            "Inconsistent verification timestamp",
        )

        require_timestamp(row["created_at"], "creation time")

        if row["verified_at"] is not None:
            require_timestamp(
                row["verified_at"],
                "verification time",
            )

            require(
                row["verified_at"] >= row["created_at"],
                "Invalid verification timestamp ordering",
            )

        require(
            type(row["offset_count"]) is int
            and row["offset_count"] >= 0,
            "Invalid offset inventory",
        )

        checksum = row["source_checksum"]

        if checksum is not None:
            require(
                isinstance(checksum, str)
                and len(checksum) == 64
                and all(
                    char in "0123456789abcdef"
                    for char in checksum
                ),
                "Malformed calibration source checksum",
            )

        return cls(
            profile_id=row["id"],
            printer_id=row["printer_id"],
            template_version_id=row["template_version_id"],
            mapping_revision_id=row["mapping_revision_id"],
            profile_name=row["profile_name"],
            version_number=row["version_number"],
            coordinate_system=row["coordinate_system"],
            x_offset_mm=row["x_offset_mm"],
            y_offset_mm=row["y_offset_mm"],
            x_scale=row["x_scale"],
            y_scale=row["y_scale"],
            rotation_degrees=row["rotation_degrees"],
            mark_diameter_mm=row["mark_diameter_mm"],
            is_verified=row["is_verified"],
            verified_at=row["verified_at"],
            offset_count=row["offset_count"],
            source_document_bytes=freeze_document(
                row["source_document"]
            ),
            source_checksum=checksum,
            metadata_bytes=freeze_document(row["metadata"]),
            created_at=row["created_at"],
        )

    @property
    def source_document(self):
        return json.loads(self.source_document_bytes)

    @property
    def metadata(self):
        return json.loads(self.metadata_bytes)

    @property
    def document_checksum(self):
        return sha256(
            self.source_document_bytes
        ).hexdigest()
