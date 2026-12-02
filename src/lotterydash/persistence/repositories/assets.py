"""Read-only PostgreSQL binary asset repository."""

from hashlib import sha256
import re

from .templates import PostgresTemplateRepository
from ..asset_models import AssetSummary, AssetSnapshot
from ..repository_models import BinaryAsset
from ..repository_errors import (
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)


# SQL identifiers are fixed internal constants.
# User input is never interpolated into identifiers.
ASSET_SOURCES = {
    "project": (
        "workspace.project_assets",
        "revision_id",
        "workspace.project_revisions",
    ),
    "template": (
        "playslip.template_assets",
        "template_version_id",
        "playslip.template_versions",
    ),
}


class PostgresAssetRepository(PostgresTemplateRepository):

    @staticmethod
    def _source(kind):
        if kind not in ASSET_SOURCES:
            raise RepositoryValidationError(
                "Unknown asset owner kind"
            )

        return ASSET_SOURCES[kind]

    @staticmethod
    def _asset_type(value):
        if value is None:
            return None

        if (
            not isinstance(value, str)
            or not value.strip()
            or value != value.strip()
            or chr(0) in value
            or len(value) > 255
        ):
            raise RepositoryValidationError(
                "Invalid asset type"
            )

        return value

    @staticmethod
    def _summary(row, kind):
        checksum = row["checksum"]

        if checksum is not None and not re.fullmatch(
            r"[0-9a-f]{64}", checksum
        ):
            raise RepositoryIntegrityError(
                "Malformed asset checksum"
            )

        size = row["size_bytes"]

        if size is not None and (
            type(size) is not int or size < 0
        ):
            raise RepositoryIntegrityError(
                "Invalid asset byte length"
            )

        for key in ("filename", "asset_type"):
            if (
                not isinstance(row[key], str)
                or not row[key].strip()
            ):
                raise RepositoryIntegrityError(
                    "Invalid stored asset " + key
                )

        return AssetSummary(
            asset_id=row["id"],
            owner_id=row["owner_id"],
            owner_kind=kind,
            asset_type=row["asset_type"],
            filename=row["filename"],
            media_type=row["media_type"],
            checksum=checksum,
            size_bytes=size,
            storage_uri=row["storage_uri"],
            has_binary_content=row["has_binary_content"],
            created_at=row["created_at"],
        )

    @classmethod
    def _snapshot(cls, row, kind):
        summary = cls._summary(row, kind)
        content = row["content"]

        if content is None:
            raise RepositoryIntegrityError(
                "Asset binary content is unavailable; "
                "external storage fallback is disabled"
            )

        if not isinstance(
            content, (bytes, bytearray, memoryview)
        ):
            raise RepositoryIntegrityError(
                "Invalid stored binary content"
            )

        content = bytes(content)

        if not summary.has_binary_content:
            raise RepositoryIntegrityError(
                "Inconsistent binary content indicator"
            )

        if summary.size_bytes is None:
            raise RepositoryIntegrityError(
                "Asset byte length is missing"
            )

        if len(content) != summary.size_bytes:
            raise RepositoryIntegrityError(
                "Asset byte length mismatch"
            )

        if summary.checksum is None:
            raise RepositoryIntegrityError(
                "Asset checksum is missing"
            )

        if sha256(content).hexdigest() != summary.checksum:
            raise RepositoryIntegrityError(
                "Asset SHA-256 checksum mismatch"
            )

        binary = BinaryAsset(
            asset_id=summary.asset_id,
            filename=summary.filename,
            media_type=summary.media_type,
            checksum=summary.checksum,
            content=content,
        )

        return AssetSnapshot(
            summary=summary,
            binary=binary,
            metadata_bytes=cls._document(
                row["metadata"], "asset metadata"
            ),
        )

    def _list_assets(
        self, kind, owner_id, *, asset_type=None
    ):
        self._uuid(owner_id)
        self._asset_type(asset_type)

        table, owner_column, parent = self._source(kind)

        query = f"""
            SELECT id,
                   {owner_column} AS owner_id,
                   asset_type,
                   filename,
                   media_type,
                   checksum,
                   size_bytes,
                   storage_uri,
                   content IS NOT NULL AS has_binary_content,
                   created_at
            FROM {table}
            WHERE {owner_column} = %s
        """

        parameters = [owner_id]

        if asset_type is not None:
            query += " AND asset_type = %s"
            parameters.append(asset_type)

        query += ' ORDER BY filename COLLATE "C", id'

        with self._read() as conn:
            exists = conn.execute(
                f"SELECT id FROM {parent} WHERE id = %s",
                (owner_id,),
            ).fetchone()

            if exists is None:
                raise RecordNotFoundError(
                    "Asset owner not found: " + str(owner_id)
                )

            return tuple(
                self._summary(row, kind)
                for row in conn.execute(
                    query, tuple(parameters)
                ).fetchall()
            )

    def _get_snapshot(self, kind, asset_id):
        self._uuid(asset_id)

        table, owner_column, _ = self._source(kind)

        with self._read() as conn:
            row = conn.execute(
                f"""
                SELECT *,
                       {owner_column} AS owner_id,
                       content IS NOT NULL
                           AS has_binary_content
                FROM {table}
                WHERE id = %s
                """,
                (asset_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Asset not found: " + str(asset_id)
                )

            return self._snapshot(row, kind)

    def list_project_assets(
        self, revision_id, *, asset_type=None
    ):
        return self._list_assets(
            "project",
            revision_id,
            asset_type=asset_type,
        )

    def list_template_assets(
        self, template_version_id, *, asset_type=None
    ):
        return self._list_assets(
            "template",
            template_version_id,
            asset_type=asset_type,
        )

    def get_project_asset_snapshot(self, asset_id):
        return self._get_snapshot("project", asset_id)

    def get_template_asset_snapshot(self, asset_id):
        return self._get_snapshot("template", asset_id)

    def get_project_asset(self, asset_id):
        return self.get_project_asset_snapshot(
            asset_id
        ).binary

    def get_template_asset(self, asset_id):
        return self.get_template_asset_snapshot(
            asset_id
        ).binary
