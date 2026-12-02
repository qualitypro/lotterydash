"""Immutable project draft identities and snapshots."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID
import json

from .repository_models import ProjectToken, encode_document
from .repository_errors import (
    RepositoryValidationError,
    RepositoryIntegrityError,
)


def validate_draft_key(value):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 120
        or value != value.strip()
        or chr(0) in value
    ):
        raise RepositoryValidationError("Invalid draft key")
    return value


@dataclass(frozen=True, slots=True)
class DraftToken:
    draft_id: UUID
    project_id: UUID
    draft_key: str
    lock_version: int

    def __post_init__(self):
        if not isinstance(self.draft_id, UUID):
            raise RepositoryValidationError("Invalid draft UUID")
        if not isinstance(self.project_id, UUID):
            raise RepositoryValidationError("Invalid project UUID")

        validate_draft_key(self.draft_key)

        if type(self.lock_version) is not int or self.lock_version < 1:
            raise RepositoryValidationError("Invalid draft lock version")


@dataclass(frozen=True, slots=True)
class DraftSnapshot:
    token: DraftToken
    base_token: ProjectToken
    document_bytes: bytes
    document_checksum: str
    created_at: datetime
    updated_at: datetime

    def __post_init__(self):
        if not isinstance(self.token, DraftToken):
            raise RepositoryValidationError("Invalid draft token")

        if not isinstance(self.base_token, ProjectToken):
            raise RepositoryValidationError("Invalid base token")

        if self.token.project_id != self.base_token.project_id:
            raise RepositoryIntegrityError("Draft project mismatch")

        if type(self.document_bytes) is not bytes:
            raise RepositoryIntegrityError("Draft bytes required")

        try:
            document = json.loads(self.document_bytes)
            canonical = encode_document(document)
        except Exception as exc:
            raise RepositoryIntegrityError("Invalid draft document") from exc

        if canonical != self.document_bytes:
            raise RepositoryIntegrityError("Noncanonical draft document")

        if sha256(canonical).hexdigest() != self.document_checksum:
            raise RepositoryIntegrityError("Draft checksum mismatch")

        for value in (self.created_at, self.updated_at):
            if not isinstance(value, datetime) or value.utcoffset() is None:
                raise RepositoryIntegrityError("Invalid draft timestamp")

        if self.updated_at < self.created_at:
            raise RepositoryIntegrityError("Invalid draft timestamp order")

    @classmethod
    def from_document(
        cls, token, base_token, document, created_at, updated_at
    ):
        content = encode_document(document)

        return cls(
            token=token,
            base_token=base_token,
            document_bytes=content,
            document_checksum=sha256(content).hexdigest(),
            created_at=created_at,
            updated_at=updated_at,
        )

    @property
    def document(self):
        return json.loads(self.document_bytes)

    def is_stale(self, current_token):
        if not isinstance(current_token, ProjectToken):
            raise RepositoryValidationError("Invalid project token")

        if current_token.project_id != self.token.project_id:
            raise RepositoryValidationError("Unrelated project token")

        return current_token != self.base_token
