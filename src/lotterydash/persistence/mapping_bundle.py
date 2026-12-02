"""Database-backed immutable legacy mapping reconstruction."""

from dataclasses import dataclass
from uuid import UUID
import json

from .asset_models import AssetSnapshot
from .diagnostic_models import MappingReviewSnapshot
from .repository_errors import (
    RepositoryIntegrityError,
    RecordNotFoundError,
)


@dataclass(frozen=True, slots=True)
class MappingBundle:
    mapping_revision_id: UUID
    template_version_id: UUID
    mapping: object
    review: MappingReviewSnapshot
    mapping_asset: AssetSnapshot
    scan_asset: AssetSnapshot
    corner_asset: AssetSnapshot
    template_document_bytes: bytes
    assets: tuple[AssetSnapshot, ...]

    @property
    def legacy_mapping_document(self):
        return json.loads(
            self.mapping_asset.content.decode("utf-8-sig")
        )

    @property
    def corner_document(self):
        return json.loads(
            self.corner_asset.content.decode("utf-8-sig")
        )

    @property
    def template_document(self):
        return json.loads(self.template_document_bytes)

    @property
    def scan_bytes(self):
        return self.scan_asset.content

    @property
    def points(self):
        document = self.legacy_mapping_document
        points = document.get("points")

        if not isinstance(points, dict):
            raise RepositoryIntegrityError(
                "Legacy mapping points are missing"
            )

        return points

    @property
    def production_eligible(self):
        return self.review.eligibility.eligible

    def get_asset(self, filename):
        matches = tuple(
            item for item in self.assets
            if item.summary.filename == filename
        )

        if not matches:
            raise RecordNotFoundError(
                "Bundle asset not found: " + str(filename)
            )

        if len(matches) != 1:
            raise RepositoryIntegrityError(
                "Ambiguous bundle asset filename"
            )

        return matches[0]
