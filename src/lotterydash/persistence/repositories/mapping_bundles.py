"""Consistent database-only reconstruction of imported mappings."""

from contextlib import contextmanager
from hashlib import sha256
import json
import math

from .diagnostics import PostgresDiagnosticRepository
from .assets import PostgresAssetRepository

from ..mapping_bundle import MappingBundle
from ..repository_errors import RepositoryIntegrityError


class _SharedDiagnosticReader(PostgresDiagnosticRepository):
    """Reuse an already established read-only transaction."""

    def __init__(self, connection):
        self._connection = connection

    @contextmanager
    def _read(self):
        yield self._connection


class PostgresMappingBundleRepository(
    PostgresDiagnosticRepository
):

    @staticmethod
    def _single(items, label):
        items = tuple(items)

        if len(items) != 1:
            raise RepositoryIntegrityError(
                f"Expected one {label}; found {len(items)}"
            )

        return items[0]

    @staticmethod
    def _json_asset(asset):
        try:
            document = json.loads(
                asset.content.decode("utf-8-sig")
            )
        except (ValueError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid binary JSON asset"
            ) from exc

        if not isinstance(document, dict):
            raise RepositoryIntegrityError(
                "Binary JSON asset is not an object"
            )

        return document

    @staticmethod
    def _verify_points(document, rows):
        points = document.get("points")

        if not isinstance(points, dict):
            raise RepositoryIntegrityError(
                "Legacy mapping points are missing"
            )

        expected = {
            row["field_key"]: (row["x"], row["y"])
            for row in rows
        }

        if set(points) != set(expected):
            raise RepositoryIntegrityError(
                "Legacy mapping field inventory mismatch"
            )

        for key, point in points.items():
            if not isinstance(point, dict):
                raise RepositoryIntegrityError(
                    "Invalid legacy point geometry"
                )

            x = point.get("x")
            y = point.get("y")

            if any(
                type(value) not in (int, float)
                or not math.isfinite(value)
                for value in (x, y)
            ):
                raise RepositoryIntegrityError(
                    "Invalid legacy coordinate"
                )

            if (x, y) != expected[key]:
                raise RepositoryIntegrityError(
                    "Legacy coordinate mismatch: " + key
                )

    def get_bundle(self, mapping_revision_id):
        self._uuid(mapping_revision_id)

        with self._read() as conn:
            row = self._get_row(
                conn, mapping_revision_id
            )

            mapping = self._snapshot(conn, row)

            review = _SharedDiagnosticReader(
                conn
            ).get_review(mapping_revision_id)

            version_id = mapping.summary.template_version_id

            template = conn.execute("""
                SELECT *
                FROM playslip.template_versions
                WHERE id = %s
            """, (version_id,)).fetchone()

            if template is None:
                raise RepositoryIntegrityError(
                    "Missing template version"
                )

            asset_rows = conn.execute("""
                SELECT *,
                       template_version_id AS owner_id,
                       content IS NOT NULL
                           AS has_binary_content
                FROM playslip.template_assets
                WHERE template_version_id = %s
                ORDER BY filename COLLATE "C", id
            """, (version_id,)).fetchall()

            assets = tuple(
                PostgresAssetRepository._snapshot(
                    item, "template"
                )
                for item in asset_rows
            )

            raw_mapping = conn.execute("""
                SELECT source_checksum, source_document
                FROM playslip.mapping_revisions
                WHERE id = %s
            """, (mapping_revision_id,)).fetchone()

            mapping_asset = self._single(
                (
                    asset for asset in assets
                    if asset.summary.asset_type
                        == "legacy_mapping_json"
                    and asset.summary.checksum
                        == raw_mapping["source_checksum"]
                ),
                "original mapping document",
            )

            scan_asset = self._single(
                (
                    asset for asset in assets
                    if asset.summary.asset_type
                        == "original_scan"
                ),
                "original scan",
            )

            corner_asset = self._single(
                (
                    asset for asset in assets
                    if asset.summary.asset_type
                        == "corner_geometry"
                ),
                "corner geometry document",
            )

            document = self._json_asset(mapping_asset)

            if document != raw_mapping["source_document"]:
                raise RepositoryIntegrityError(
                    "Mapping source document parity failed"
                )

            if sha256(
                mapping_asset.content
            ).hexdigest() != raw_mapping["source_checksum"]:
                raise RepositoryIntegrityError(
                    "Original mapping checksum mismatch"
                )

            field_rows = conn.execute("""
                SELECT field_key, x, y
                FROM playslip.fields
                WHERE mapping_revision_id = %s
            """, (mapping_revision_id,)).fetchall()

            self._verify_points(document, field_rows)

            corner_document = self._json_asset(
                corner_asset
            )

            if (
                corner_document.get("corners")
                != template["slip_corners"]
            ):
                raise RepositoryIntegrityError(
                    "Original corner geometry mismatch"
                )

            return MappingBundle(
                mapping_revision_id=mapping_revision_id,
                template_version_id=version_id,
                mapping=mapping,
                review=review,
                mapping_asset=mapping_asset,
                scan_asset=scan_asset,
                corner_asset=corner_asset,
                template_document_bytes=self._document(
                    template["source_document"],
                    "template source document",
                ),
                assets=assets,
            )
