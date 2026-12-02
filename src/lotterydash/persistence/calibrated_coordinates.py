
"""Read-only reconstruction of legacy Pass 7 coordinates.

This module does not approve mappings, verify physical
printer accuracy, render PDFs, or submit print jobs.
"""

from decimal import Decimal
from types import SimpleNamespace
from hashlib import sha256
import json
import math

from lotterydash.slip_geometry import scan_to_slip

from .importers.calibration_importer import (
    COORDINATE_SYSTEM,
    MAPPING_ID,
    require,
)


MM_TO_PT = 72.0 / 25.4


def load_calibrated_positions(conn, profile_id):

    profile = conn.execute("""
        SELECT
            p.*,
            v.slip_corners,
            v.dimensions_verified,
            r.coordinate_system AS mapping_coordinates,
            r.source_checksum AS mapping_checksum
        FROM printing.calibration_profiles p
        JOIN playslip.template_versions v
            ON v.id = p.template_version_id
        JOIN playslip.mapping_revisions r
            ON r.id = p.mapping_revision_id
           AND r.template_version_id = v.id
        WHERE p.id = %s
    """, (profile_id,)).fetchone()

    require(profile is not None, "Profile missing")

    require(
        str(profile["mapping_revision_id"]) == MAPPING_ID,
        "Unsupported mapping revision",
    )

    require(
        profile["mapping_coordinates"] == "normalized",
        "Unsupported mapping coordinates",
    )

    require(
        profile["coordinate_system"] == "physical_mm",
        "Unsupported calibration coordinates",
    )

    require(
        profile["x_offset_mm"] == 0
        and profile["y_offset_mm"] == 0
        and profile["x_scale"] == 1
        and profile["y_scale"] == 1
        and profile["rotation_degrees"] == 0,
        "Unsupported global transformation",
    )

    metadata = profile["metadata"]

    require(
        metadata["coordinate_convention"]
        == COORDINATE_SYSTEM,
        "Coordinate convention mismatch",
    )

    require(
        metadata["mark_shape"] == "square",
        "Unsupported mark geometry",
    )

    width_mm = float(
        Decimal(metadata["paper_width_mm"])
    )

    height_mm = float(
        Decimal(metadata["paper_height_mm"])
    )

    side_mm = float(
        Decimal(metadata["mark_side_mm"])
    )

    require(
        width_mm == 82.55
        and height_mm == 215.90
        and side_mm == 1.7,
        "Unexpected legacy paper or mark dimensions",
    )

    require(
        profile["mark_diameter_mm"]
        == Decimal("1.7"),
        "Mark size mismatch",
    )

    # Verify preserved source assets using database data.
    assets = {}

    for filename, asset_id in metadata[
        "source_asset_ids"
    ].items():

        asset = conn.execute("""
            SELECT filename, content, checksum,
                   size_bytes, template_version_id
            FROM playslip.template_assets
            WHERE id = %s
        """, (asset_id,)).fetchone()

        require(asset is not None, "Source asset missing")

        raw = bytes(asset["content"])

        require(
            asset["filename"] == filename
            and asset["template_version_id"]
                == profile["template_version_id"]
            and len(raw) == asset["size_bytes"]
            and sha256(raw).hexdigest()
                == asset["checksum"],
            "Source asset integrity failure",
        )

        assets[filename] = asset

    require(
        set(assets) == {
            "pass7-field-offsets.json",
            "calibration-manifest.json",
        },
        "Unexpected calibration asset inventory",
    )

    manifest = json.loads(
        bytes(assets[
            "calibration-manifest.json"
        ]["content"])
    )

    require(
        manifest["mapping_sha256"]
        == profile["mapping_checksum"]
        and manifest["offsets_sha256"]
        == profile["source_checksum"]
        and manifest["offsets_sha256"]
        == assets["pass7-field-offsets.json"]["checksum"]
        and manifest["field_count"] == 231,
        "Calibration manifest mismatch",
    )

    corners_document = profile["slip_corners"]

    if "corners" in corners_document:
        corners_document = corners_document["corners"]

    corners = SimpleNamespace(**{
        key: tuple(
            float(value)
            for value in corners_document[key]
        )
        for key in ("tl", "tr", "br", "bl")
    })

    rows = conn.execute("""
        SELECT
            f.field_key,
            f.x,
            f.y,
            o.x_offset_mm,
            o.y_offset_mm
        FROM playslip.fields f
        LEFT JOIN printing.field_offsets o
            ON o.field_id = f.id
           AND o.mapping_revision_id =
               f.mapping_revision_id
           AND o.profile_id = %s
        WHERE f.mapping_revision_id = %s
        ORDER BY f.field_key
    """, (
        profile_id,
        profile["mapping_revision_id"],
    )).fetchall()

    require(
        len(rows) == 231,
        "Unexpected physical field count",
    )

    positions = {}

    width = width_mm * MM_TO_PT
    height = height_mm * MM_TO_PT
    half = side_mm * MM_TO_PT / 2

    for row in rows:

        key = row["field_key"]

        require(
            isinstance(row["x_offset_mm"], Decimal)
            and isinstance(row["y_offset_mm"], Decimal),
            f"Missing exact offset: {key}",
        )

        point = SimpleNamespace(
            x=row["x"],
            y=row["y"],
        )

        u, v = scan_to_slip(point, corners)

        require(
            math.isfinite(u)
            and math.isfinite(v)
            and 0 <= u <= 1
            and 0 <= v <= 1,
            f"Invalid projected coordinate: {key}",
        )

        x = (
            u * width
            + float(row["x_offset_mm"]) * MM_TO_PT
        )

        y = (
            (1 - v) * height
            + float(row["y_offset_mm"]) * MM_TO_PT
        )

        require(
            math.isfinite(x)
            and math.isfinite(y)
            and half <= x <= width - half
            and half <= y <= height - half,
            f"Calibrated mark outside paper: {key}",
        )

        require(
            key not in positions,
            f"Duplicate calibrated field: {key}",
        )

        positions[key] = (x, y)

    return positions
