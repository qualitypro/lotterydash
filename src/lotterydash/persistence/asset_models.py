"""Immutable binary asset inventory and metadata models."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID
import json

from .repository_models import BinaryAsset


@dataclass(frozen=True, slots=True)
class AssetSummary:
    asset_id: UUID
    owner_id: UUID
    owner_kind: str
    asset_type: str
    filename: str
    media_type: str | None
    checksum: str | None
    size_bytes: int | None
    storage_uri: str | None
    has_binary_content: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AssetSnapshot:
    summary: AssetSummary
    binary: BinaryAsset
    metadata_bytes: bytes

    @property
    def metadata(self) -> dict[str, Any]:
        return json.loads(self.metadata_bytes)

    @property
    def content(self) -> bytes:
        return self.binary.content
