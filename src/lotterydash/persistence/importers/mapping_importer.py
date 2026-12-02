"""Lossless legacy playslip mapping importer."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import math

from psycopg.types.json import Jsonb

from lotterydash.persistence.importers.template_importer import (
    load_sources,
    read_verified,
    require,
)


MAPPING_SPECS = (
    {
        "revision": 1,
        "path": "maps/pick3-mapping.json",
        "checksum":
            "b0711b282eb572c574854631ab1a2fc688ac815c78e5c575fc3b5a62bf7b909f",
        "prefixes": {"a": 43},
    },
    {
        "revision": 2,
        "path": "maps/cash3/field-map-231.json",
        "checksum":
            "6fee8c57c0594081bcaf6517a4b3317964cefdcaa1aaa91fc1f898331f2db941",
        "prefixes": {
            "a": 43,
            "b": 43,
            "c": 43,
            "d": 43,
            "e": 43,
            "global": 16,
        },
    },
)


def digest(raw):
    return sha256(raw).hexdigest()


def unique_keys(pairs):
    result = {}

    for key, value in pairs:

        require(
            key not in result,
            f"Duplicate JSON key: {key}",
        )

        result[key] = value

    return result


def reject_constant(value):
    raise ValueError(f"Non-finite JSON number: {value}")


def coordinate(value):

    require(
        type(value) in (int, float)
        and math.isfinite(value)
        and 0 <= value <= 1,
        f"Invalid normalized coordinate: {value!r}",
    )

    return value


def load_mappings(root, manifest_path):

    root = Path(root)

    template = load_sources(root, manifest_path)

    manifest = json.loads(
        Path(manifest_path).read_text()
    )

    inventory = {
        record["path"]: record
        for record in manifest["files"]
    }

    mappings = []

    for spec in MAPPING_SPECS:

        path = (root / spec["path"]).resolve()

        raw = read_verified(path, inventory)

        require(
            digest(raw) == spec["checksum"],
            f"Mapping checksum mismatch: {path}",
        )

        document = json.loads(
            raw.decode("utf-8-sig"),
            object_pairs_hook=unique_keys,
            parse_constant=reject_constant,
        )

        require(
            document["image_width"] == template["width"]
            and document["image_height"] == template["height"],
            "Mapping scan dimensions mismatch",
        )

        require(
            document.get("coordinate_system") in (
                None, "normalized",
            ),
            "Unexpected coordinate convention",
        )

        points = document["points"]

        require(
            isinstance(points, dict),
            "Mapping points must be an object",
        )

        fields = []
        prefixes = Counter()

        for key, point in sorted(points.items()):

            parts = key.split(".")

            # P08D.3A: Global options may have two components.
            require(
                all(parts)
                and (
                    (parts[0] == "global" and len(parts) >= 2)
                    or
                    (parts[0] != "global" and len(parts) >= 3)
                ),
                f"Invalid field key: {key}",
            )

            prefix = parts[0]

            require(
                prefix in spec["prefixes"],
                f"Unknown field prefix: {prefix}",
            )

            require(
                isinstance(point, dict),
                f"Invalid field point: {key}",
            )

            x = coordinate(point["x"])
            y = coordinate(point["y"])

            prefixes[prefix] += 1

            fields.append({
                "key": key,
                "prefix": prefix,
                "field_type": parts[1],
                "x": x,
                "y": y,
                "source_point": point,
            })

        require(
            dict(prefixes) == spec["prefixes"],
            f"Unexpected field distribution: {path}",
        )

        panels = []

        for prefix in sorted(prefixes):

            if prefix == "global":
                continue

            members = [
                field for field in fields
                if field["prefix"] == prefix
            ]

            xs = [field["x"] for field in members]
            ys = [field["y"] for field in members]

            x = min(xs)
            y = min(ys)

            width = max(xs) - x
            height = max(ys) - y

            # Avoid a floating-point boundary overshoot.
            if x + width > 1:
                width = math.nextafter(width, 0)

            if y + height > 1:
                height = math.nextafter(height, 0)

            require(
                width > 0 and height > 0,
                "Degenerate derived panel geometry",
            )

            panels.append({
                "prefix": prefix,
                "index": ord(prefix) - ord("a"),
                "label": prefix.upper(),
                "x": x,
                "y": y,
                "width": width,
                "height": height,
            })

        mappings.append({
            "revision": spec["revision"],
            "path": path,
            "raw": raw,
            "checksum": digest(raw),
            "document": document,
            "fields": fields,
            "panels": panels,
        })

    return template, mappings


def get_template_version(conn, template):

    row = conn.execute("""
        SELECT
            t.id AS template_id,
            t.is_active,
            v.id,
            v.scan_width_px,
            v.scan_height_px,
            v.dimensions_verified,
            v.source_document
        FROM playslip.templates t
        JOIN playslip.template_versions v
            ON v.template_id = t.id
        WHERE t.code = 'us-fl-pick3-legacy-scan'
          AND v.version_number = 1
    """).fetchone()

    require(row is not None, "Template version missing")

    require(
        row["scan_width_px"] == template["width"]
        and row["scan_height_px"] == template["height"],
        "Stored template dimensions mismatch",
    )

    require(
        row["source_document"]["scan_sha256"]
        == digest(template["image"]),
        "Stored template scan checksum mismatch",
    )

    require(
        not row["is_active"],
        "Unexpected active template",
    )

    asset = conn.execute("""
        SELECT content, checksum
        FROM playslip.template_assets
        WHERE template_version_id = %s
          AND asset_type = 'original_scan'
    """, (row["id"],)).fetchone()

    require(
        asset is not None
        and bytes(asset["content"]) == template["image"]
        and asset["checksum"] == digest(template["image"]),
        "Stored scan asset mismatch",
    )

    return row


def reconcile_mapping(conn, revision_id, mapping):

    revision = conn.execute("""
        SELECT *
        FROM playslip.mapping_revisions
        WHERE id = %s
    """, (revision_id,)).fetchone()

    require(
        revision is not None
        and revision["source_document"] == mapping["document"]
        and revision["source_checksum"] == mapping["checksum"]
        and revision["coordinate_system"] == "normalized",
        "Mapping revision mismatch",
    )

    rows = conn.execute("""
        SELECT
            f.field_key,
            f.field_type,
            f.x,
            f.y,
            f.metadata,
            p.label AS panel
        FROM playslip.fields f
        LEFT JOIN playslip.panels p
            ON p.id = f.panel_id
        WHERE f.mapping_revision_id = %s
        ORDER BY f.field_key
    """, (revision_id,)).fetchall()

    require(
        len(rows) == len(mapping["fields"]),
        "Stored field count mismatch",
    )

    # P08D.3B: Reconcile by identity, not collation order.
    actual_by_key = {
        row["field_key"]: row for row in rows
    }

    expected_by_key = {
        field["key"]: field for field in mapping["fields"]
    }

    require(
        len(actual_by_key) == len(rows),
        "Duplicate stored field keys",
    )

    require(
        len(expected_by_key) == len(mapping["fields"]),
        "Duplicate source field keys",
    )

    require(
        set(actual_by_key) == set(expected_by_key),
        "Stored and source field key sets differ",
    )

    for key, expected in expected_by_key.items():

        actual = actual_by_key[key]

        panel = (
            None if expected["prefix"] == "global"
            else expected["prefix"].upper()
        )

        comparisons = {
            "field_type": (
                actual["field_type"],
                expected["field_type"],
            ),
            "x": (actual["x"], expected["x"]),
            "y": (actual["y"], expected["y"]),
            "panel": (actual["panel"], panel),
            "source_point": (
                actual["metadata"]["source_point"],
                expected["source_point"],
            ),
        }

        for attribute, (stored, wanted) in comparisons.items():

            require(
                stored == wanted,
                f"Stored field mismatch: {key} "
                f"attribute={attribute} "
                f"stored={stored!r} expected={wanted!r}",
            )

    panels = conn.execute("""
        SELECT panel_index, label, x, y, width, height
        FROM playslip.panels
        WHERE mapping_revision_id = %s
        ORDER BY panel_index
    """, (revision_id,)).fetchall()

    require(
        len(panels) == len(mapping["panels"]),
        "Stored panel count mismatch",
    )

    for actual, expected in zip(
        panels, mapping["panels"]
    ):

        require(
            actual["panel_index"] == expected["index"],
            "Panel index mismatch",
        )

        for key in (
            "label", "x", "y", "width", "height",
        ):

            require(
                actual[key] == expected[key],
                f"Panel geometry mismatch: {key}",
            )

    asset = conn.execute("""
        SELECT content, checksum
        FROM playslip.template_assets
        WHERE template_version_id = %s
          AND asset_type = 'legacy_mapping_json'
          AND checksum = %s
    """, (
        revision["template_version_id"],
        mapping["checksum"],
    )).fetchall()

    require(
        len(asset) == 1
        and bytes(asset[0]["content"]) == mapping["raw"],
        "Original mapping binary asset mismatch",
    )


def import_mapping(conn, template_version_id, mapping):

    conn.execute("""
        SELECT pg_advisory_xact_lock(763428122)
    """)

    existing = conn.execute("""
        SELECT id
        FROM playslip.mapping_revisions
        WHERE template_version_id = %s
          AND revision_number = %s
        FOR UPDATE
    """, (
        template_version_id,
        mapping["revision"],
    )).fetchone()

    if existing:

        reconcile_mapping(
            conn, existing["id"], mapping
        )

        return {
            "status": "skipped",
            "revision_id": existing["id"],
            "revision": mapping["revision"],
            "fields": len(mapping["fields"]),
            "panels": len(mapping["panels"]),
        }

    revision_id = conn.execute("""
        INSERT INTO playslip.mapping_revisions (
            template_version_id,
            revision_number,
            mapping_method,
            coordinate_system,
            source_document,
            source_checksum,
            metadata
        )
        VALUES (
            %s, %s, 'imported', 'normalized',
            %s, %s, %s
        )
        RETURNING id
    """, (
        template_version_id,
        mapping["revision"],
        Jsonb(mapping["document"]),
        mapping["checksum"],
        Jsonb({
            "original_source_path": str(mapping["path"]),
            "coordinate_interpretation": "normalized",
            "coordinate_verification": "pending",
            "coordinate_reference": "original_scan",
            "point_geometry": "field_center_candidate",
            "importer_version": 1,
            "production_ready": False,
        }),
    )).fetchone()["id"]

    conn.execute("""
        INSERT INTO playslip.template_assets (
            template_version_id,
            asset_type,
            filename,
            media_type,
            content,
            checksum,
            size_bytes,
            metadata
        )
        VALUES (
            %s, 'legacy_mapping_json', %s,
            'application/json', %s, %s, %s, %s
        )
    """, (
        template_version_id,
        mapping["path"].name,
        mapping["raw"],
        mapping["checksum"],
        len(mapping["raw"]),
        Jsonb({
            "original_source_path": str(mapping["path"]),
            "mapping_revision": mapping["revision"],
        }),
    ))

    panel_ids = {}

    for panel in mapping["panels"]:

        panel_id = conn.execute("""
            INSERT INTO playslip.panels (
                mapping_revision_id,
                panel_index,
                label,
                x, y, width, height,
                metadata
            )
            VALUES (
                %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            RETURNING id
        """, (
            revision_id,
            panel["index"],
            panel["label"],
            panel["x"],
            panel["y"],
            panel["width"],
            panel["height"],
            Jsonb({
                "geometry_source": "field_center_bounds",
                "physical_boundary_verified": False,
            }),
        )).fetchone()["id"]

        panel_ids[panel["prefix"]] = panel_id

    for field in mapping["fields"]:

        conn.execute("""
            INSERT INTO playslip.fields (
                mapping_revision_id,
                panel_id,
                field_key,
                field_type,
                x, y,
                metadata
            )
            VALUES (
                %s, %s, %s, %s,
                %s, %s, %s
            )
        """, (
            revision_id,
            panel_ids.get(field["prefix"]),
            field["key"],
            field["field_type"],
            field["x"],
            field["y"],
            Jsonb({
                "source_point": field["source_point"],
                "source_prefix": field["prefix"],
                "geometry_source": "legacy_mapping",
            }),
        ))

    conn.execute("""
        INSERT INTO playslip.mapping_diagnostics (
            mapping_revision_id,
            diagnostic_code,
            severity,
            message,
            measurements
        )
        VALUES (
            %s,
            'coordinate_verification_pending',
            'warning',
            'Normalized coordinate interpretation requires review.',
            %s
        )
    """, (
        revision_id,
        Jsonb({
            "field_count": len(mapping["fields"]),
            "panel_count": len(mapping["panels"]),
            "physical_dimensions_verified": False,
        }),
    ))

    reconcile_mapping(conn, revision_id, mapping)

    return {
        "status": "imported",
        "revision_id": revision_id,
        "revision": mapping["revision"],
        "fields": len(mapping["fields"]),
        "panels": len(mapping["panels"]),
    }
