"""Read-only PostgreSQL physical and logical mapping repository."""

from collections import defaultdict
from uuid import UUID
import json
import math
import re

from .templates import PostgresTemplateRepository
from ..repository_models import MappingSummary, encode_document
from ..repository_errors import (
    RecordNotFoundError,
    RepositoryIntegrityError,
    RepositoryValidationError,
)
from ..mapping_models import (
    MappingSnapshot,
    PanelSnapshot,
    PhysicalFieldSnapshot,
    LogicalFieldSnapshot,
)


MAPPING_QUERY = """
    SELECT m.*,
           v.scan_width_px,
           v.scan_height_px,
           v.paper_width_mm,
           v.paper_height_mm,
           (
               SELECT count(*)
               FROM playslip.fields f
               WHERE f.mapping_revision_id = m.id
           ) AS field_count,
           COALESCE(
               (
                   SELECT a.decision
                   FROM playslip.mapping_approvals a
                   WHERE a.mapping_revision_id = m.id
                   ORDER BY a.id DESC
                   LIMIT 1
               ),
               'pending'
           ) AS approval_status
    FROM playslip.mapping_revisions m
    JOIN playslip.template_versions v
      ON v.id = m.template_version_id
"""


class PostgresMappingRepository(PostgresTemplateRepository):

    @staticmethod
    def _json_value(value):
        try:
            return json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        except (ValueError, TypeError, UnicodeError) as exc:
            raise RepositoryIntegrityError(
                "Invalid stored logical value"
            ) from exc

    @staticmethod
    def _geometry_number(value, label, *, positive=False):
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < 0
            or (positive and value == 0)
        ):
            raise RepositoryIntegrityError(
                "Invalid geometry: " + label
            )
        return float(value)

    @classmethod
    def _geometry(cls, row, bounds, *, panel=False):
        x = cls._geometry_number(row["x"], "x")
        y = cls._geometry_number(row["y"], "y")

        width = row["width"]
        height = row["height"]

        if panel or width is not None:
            width = cls._geometry_number(
                width, "width", positive=True
            )

        if panel or height is not None:
            height = cls._geometry_number(
                height, "height", positive=True
            )

        bx, by = bounds

        # Coordinates may represent field centers rather than
        # upper-left corners. Do not infer rectangle semantics
        # for physical fields.
        if bx is not None and x > bx:
            raise RepositoryIntegrityError(
                "Horizontal coordinate exceeds bounds"
            )

        if by is not None and y > by:
            raise RepositoryIntegrityError(
                "Vertical coordinate exceeds bounds"
            )

        if panel:
            if bx is not None and x + width > bx + 1e-12:
                raise RepositoryIntegrityError(
                    "Panel exceeds horizontal bounds"
                )
            if by is not None and y + height > by + 1e-12:
                raise RepositoryIntegrityError(
                    "Panel exceeds vertical bounds"
                )

        return x, y, width, height

    @staticmethod
    def _bounds(row):
        coordinate_system = row["coordinate_system"]

        if coordinate_system == "normalized":
            return 1.0, 1.0

        if coordinate_system == "image_px":
            return row["scan_width_px"], row["scan_height_px"]

        if coordinate_system == "physical_mm":
            return (
                float(row["paper_width_mm"])
                if row["paper_width_mm"] is not None else None,
                float(row["paper_height_mm"])
                if row["paper_height_mm"] is not None else None,
            )

        raise RepositoryIntegrityError(
            "Unknown mapping coordinate system"
        )

    @staticmethod
    def _summary(row):
        if row["approval_status"] not in {
            "pending", "approved", "rejected", "revoked"
        }:
            raise RepositoryIntegrityError(
                "Unknown mapping approval status"
            )

        if row["revision_number"] < 1:
            raise RepositoryIntegrityError(
                "Invalid mapping revision number"
            )

        return MappingSummary(
            mapping_revision_id=row["id"],
            template_version_id=row["template_version_id"],
            revision_number=row["revision_number"],
            coordinate_system=row["coordinate_system"],
            field_count=row["field_count"],
            approval_status=row["approval_status"],
        )

    @staticmethod
    def _require_version(conn, version_id):
        row = conn.execute(
            "SELECT id FROM playslip.template_versions "
            "WHERE id = %s",
            (version_id,),
        ).fetchone()

        if row is None:
            raise RecordNotFoundError(
                "Template version not found"
            )

    def _get_row(self, conn, mapping_revision_id):
        row = conn.execute(
            MAPPING_QUERY + " WHERE m.id = %s",
            (mapping_revision_id,),
        ).fetchone()

        if row is None:
            raise RecordNotFoundError(
                "Mapping revision not found: "
                + str(mapping_revision_id)
            )

        return row

    def list_mappings(self, *, template_version_id=None):
        query = MAPPING_QUERY
        parameters = ()

        if template_version_id is not None:
            self._uuid(template_version_id)
            query += " WHERE m.template_version_id = %s"
            parameters = (template_version_id,)

        query += (
            " ORDER BY m.template_version_id,"
            " m.revision_number, m.id"
        )

        with self._read() as conn:
            if template_version_id is not None:
                self._require_version(
                    conn, template_version_id
                )

            return tuple(
                self._summary(row)
                for row in conn.execute(
                    query, parameters
                ).fetchall()
            )

    def get_mapping(self, mapping_revision_id):
        self._uuid(mapping_revision_id)

        with self._read() as conn:
            return self._summary(
                self._get_row(conn, mapping_revision_id)
            )

    def get_mapping_document(self, mapping_revision_id):
        return self.get_snapshot(
            mapping_revision_id
        ).source_document

    def get_latest_mapping(self, template_version_id):
        self._uuid(template_version_id)

        with self._read() as conn:
            self._require_version(
                conn, template_version_id
            )

            row = conn.execute(
                MAPPING_QUERY
                + " WHERE m.template_version_id = %s"
                + " ORDER BY m.revision_number DESC LIMIT 1",
                (template_version_id,),
            ).fetchone()

            if row is None:
                raise RecordNotFoundError(
                    "Template version has no mappings"
                )

            return self._snapshot(conn, row)

    def get_snapshot(self, mapping_revision_id):
        self._uuid(mapping_revision_id)

        with self._read() as conn:
            return self._snapshot(
                conn,
                self._get_row(conn, mapping_revision_id),
            )

    def _snapshot(self, conn, row):
        summary = self._summary(row)
        mapping_id = summary.mapping_revision_id
        bounds = self._bounds(row)

        if row["mapping_method"] not in {
            "manual", "automap", "hybrid", "imported"
        }:
            raise RepositoryIntegrityError(
                "Invalid mapping method"
            )

        checksum = row["source_checksum"]

        if checksum is not None and not re.fullmatch(
            r"[0-9a-f]{64}", checksum
        ):
            raise RepositoryIntegrityError(
                "Malformed mapping source checksum"
            )

        parent_id = row["parent_revision_id"]

        if parent_id is not None:
            parent = conn.execute(
                "SELECT template_version_id, revision_number "
                "FROM playslip.mapping_revisions WHERE id = %s",
                (parent_id,),
            ).fetchone()

            if (
                parent is None
                or parent["template_version_id"]
                    != summary.template_version_id
                or parent["revision_number"]
                    >= summary.revision_number
            ):
                raise RepositoryIntegrityError(
                    "Invalid mapping revision ancestry"
                )

        panel_rows = conn.execute("""
            SELECT *
            FROM playslip.panels
            WHERE mapping_revision_id = %s
            ORDER BY panel_index, id
        """, (mapping_id,)).fetchall()

        panels = []

        for item in panel_rows:
            x, y, width, height = self._geometry(
                item, bounds, panel=True
            )

            panels.append(PanelSnapshot(
                panel_id=item["id"],
                mapping_revision_id=mapping_id,
                panel_index=item["panel_index"],
                label=item["label"],
                x=x,
                y=y,
                width=width,
                height=height,
                metadata_bytes=self._document(
                    item["metadata"], "panel metadata"
                ),
            ))

        panel_ids = {panel.panel_id for panel in panels}

        if len({p.panel_index for p in panels}) != len(panels):
            raise RepositoryIntegrityError(
                "Duplicate panel index"
            )

        logical_rows = conn.execute("""
            SELECT fm.*
            FROM playslip.field_mappings fm
            JOIN playslip.fields f ON f.id = fm.field_id
            WHERE f.mapping_revision_id = %s
            ORDER BY fm.field_id, fm.logical_key, fm.id
        """, (mapping_id,)).fetchall()

        logical_by_field = defaultdict(list)

        for item in logical_rows:
            position = item["selection_position"]

            if position is not None and position < 1:
                raise RepositoryIntegrityError(
                    "Invalid logical selection position"
                )

            if not item["logical_key"].strip():
                raise RepositoryIntegrityError(
                    "Empty logical mapping key"
                )

            logical_by_field[item["field_id"]].append(
                LogicalFieldSnapshot(
                    logical_mapping_id=item["id"],
                    field_id=item["field_id"],
                    logical_key=item["logical_key"],
                    logical_value_bytes=self._json_value(
                        item["logical_value"]
                    ),
                    number_pool_id=item["number_pool_id"],
                    selection_position=position,
                    metadata_bytes=self._document(
                        item["metadata"], "logical metadata"
                    ),
                )
            )

        field_rows = conn.execute("""
            SELECT *
            FROM playslip.fields
            WHERE mapping_revision_id = %s
            ORDER BY field_key COLLATE "C", id
        """, (mapping_id,)).fetchall()

        fields = []

        for item in field_rows:
            x, y, width, height = self._geometry(
                item, bounds
            )

            panel_id = item["panel_id"]

            if panel_id is not None and panel_id not in panel_ids:
                raise RepositoryIntegrityError(
                    "Field references an unrelated panel"
                )

            confidence = item["confidence"]

            if confidence is not None and (
                not math.isfinite(confidence)
                or not 0 <= confidence <= 1
            ):
                raise RepositoryIntegrityError(
                    "Invalid field confidence"
                )

            fields.append(PhysicalFieldSnapshot(
                field_id=item["id"],
                mapping_revision_id=mapping_id,
                panel_id=panel_id,
                field_key=item["field_key"],
                field_type=item["field_type"],
                label=item["label"],
                x=x,
                y=y,
                width=width,
                height=height,
                confidence=confidence,
                is_enabled=item["is_enabled"],
                metadata_bytes=self._document(
                    item["metadata"], "field metadata"
                ),
                logical_mappings=tuple(
                    logical_by_field[item["id"]]
                ),
            ))

        if len(fields) != summary.field_count:
            raise RepositoryIntegrityError(
                "Mapping field inventory mismatch"
            )

        if len({f.field_key for f in fields}) != len(fields):
            raise RepositoryIntegrityError(
                "Duplicate physical field key"
            )

        return MappingSnapshot(
            summary=summary,
            parent_revision_id=parent_id,
            mapping_method=row["mapping_method"],
            algorithm_version=row["algorithm_version"],
            source_document_bytes=self._document(
                row["source_document"], "mapping source"
            ),
            source_checksum=checksum,
            metadata_bytes=self._document(
                row["metadata"], "mapping metadata"
            ),
            created_at=row["created_at"],
            panels=tuple(panels),
            fields=tuple(fields),
        )
