
"""Lossless import of legacy Pass 7 calibration assets."""

from pathlib import Path
from decimal import Decimal
from hashlib import sha256
import json

from psycopg.types.json import Jsonb


MAPPING_ID = "dbb67bd8-52da-47f1-8334-d847295b1167"
TEMPLATE_VERSION_ID = "5c4461b6-0652-469d-9f34-83fc3120a024"

PRINTER_KEY = "cups:Brother_MFC_9130CW"

COORDINATE_SYSTEM = (
    "absolute mm from original mapping; "
    "positive X right, positive Y up"
)

EXPECTED_HASHES = {
    "maps/cash3/field-map-231.json":
        "6fee8c57c0594081bcaf6517a4b3317964cefdcaa1aaa91fc1f898331f2db941",
    "maps/cash3/pass7-field-offsets.json":
        "a7f325cc90506de810e0d2dc62f00b84606db37397e314f623173a310cf3f849",
    "maps/cash3/calibration-manifest.json":
        "96d26d075e83494b6d6c35547ae7c8f48fb54d59732f15c25ed02d79fff1380d",
    "maps/pick3-slip-corners.json":
        "b2af0b7e85603d398e4d6fd9192ded28b67dd82a3af748adf839f4de2c8d4aad",
}


class CalibrationImportError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise CalibrationImportError(message)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate key: {key}")
        result[key] = value
    return result


def reject_constant(value):
    raise CalibrationImportError(
        f"Invalid JSON constant: {value}"
    )


def decode(raw, exact=False):
    return json.loads(
        raw,
        parse_float=Decimal if exact else float,
        object_pairs_hook=unique_keys,
        parse_constant=reject_constant,
    )


def load_calibration(root):
    root = Path(root)
    assets = {}

    for relative, expected in EXPECTED_HASHES.items():
        path = root / relative
        raw = path.read_bytes()

        require(
            sha256(raw).hexdigest() == expected,
            f"Source fingerprint changed: {relative}",
        )

        assets[path.name] = {
            "path": str(path.resolve()),
            "raw": raw,
            "checksum": expected,
        }

    profile = decode(
        assets["pass7-field-offsets.json"]["raw"],
        exact=True,
    )

    manifest = decode(
        assets["calibration-manifest.json"]["raw"]
    )

    mapping = decode(
        assets["field-map-231.json"]["raw"]
    )

    require(profile["complete"] is True, "Incomplete profile")
    require(profile["measured"] == 231, "Measured count")
    require(profile["total"] == 231, "Total count")
    require(profile["square_mm"] == Decimal("1.7"), "Mark size")

    require(
        profile["coordinate_system"] == COORDINATE_SYSTEM,
        "Unexpected coordinate system",
    )

    require(
        manifest["coordinate_system"] == COORDINATE_SYSTEM,
        "Manifest coordinate system mismatch",
    )

    require(manifest["game"] == "pick3", "Game mismatch")
    require(manifest["profile"] == "pass7", "Profile mismatch")
    require(manifest["field_count"] == 231, "Field count")

    require(
        manifest["mapping_file"] == "field-map-231.json",
        "Mapping filename mismatch",
    )

    require(
        manifest["offsets_file"] == "pass7-field-offsets.json",
        "Offset filename mismatch",
    )

    require(
        manifest["mapping_sha256"]
        == assets["field-map-231.json"]["checksum"],
        "Mapping checksum mismatch",
    )

    require(
        manifest["offsets_sha256"]
        == assets["pass7-field-offsets.json"]["checksum"],
        "Offset checksum mismatch",
    )

    offsets = profile["field_offsets_mm"]

    require(
        len(offsets) == 231
        and set(offsets) == set(mapping["points"]),
        "Offset field coverage mismatch",
    )

    for key, pair in offsets.items():

        require(
            isinstance(pair, list) and len(pair) == 2,
            f"Invalid offset pair: {key}",
        )

        for value in pair:
            require(
                type(value) in (int, Decimal),
                f"Invalid numeric offset: {key}",
            )

            value = Decimal(value)

            require(
                value.is_finite()
                and abs(value) < 10000
                and value == value.quantize(
                    Decimal("0.000001")
                ),
                f"Offset cannot be stored losslessly: {key}",
            )

    return {
        "assets": assets,
        "profile": profile,
        "manifest": manifest,
        "offsets": offsets,
        "mapping": mapping,
    }


def verify_database(conn, sources):

    identity = conn.execute("""
        SELECT current_database() AS db,
               current_user AS username
    """).fetchone()

    require(
        identity["db"] == "lotterydash"
        and identity["username"] == "lotterydash",
        "Unexpected database identity",
    )

    revision = conn.execute("""
        SELECT id, template_version_id,
               source_checksum, coordinate_system
        FROM playslip.mapping_revisions
        WHERE id = %s
    """, (MAPPING_ID,)).fetchone()

    require(revision is not None, "Mapping revision missing")

    require(
        str(revision["template_version_id"])
        == TEMPLATE_VERSION_ID,
        "Template version mismatch",
    )

    require(
        revision["source_checksum"]
        == sources["manifest"]["mapping_sha256"],
        "Database mapping checksum mismatch",
    )

    require(
        revision["coordinate_system"] == "normalized",
        "Unexpected mapping coordinate system",
    )

    fields = conn.execute("""
        SELECT id, field_key, x, y
        FROM playslip.fields
        WHERE mapping_revision_id = %s
    """, (MAPPING_ID,)).fetchall()

    require(
        len(fields) == 231
        and {row["field_key"] for row in fields}
        == set(sources["offsets"]),
        "Database field coverage mismatch",
    )

    for row in fields:
        point = sources["mapping"]["points"][row["field_key"]]

        require(
            row["x"] == float(point["x"])
            and row["y"] == float(point["y"]),
            f"Stored coordinate mismatch: {row['field_key']}",
        )

    return fields


def register_printer(
    conn, device_key, name, manufacturer,
    model, active, configuration,
):

    existing = conn.execute("""
        SELECT *
        FROM printing.printers
        WHERE device_key = %s
    """, (device_key,)).fetchone()

    if existing:

        require(
            existing["name"] == name
            and existing["manufacturer"] == manufacturer
            and existing["model"] == model
            and existing["is_active"] == active
            and existing["configuration"] == configuration,
            f"Existing printer differs: {device_key}",
        )

        return existing["id"]

    return conn.execute("""
        INSERT INTO printing.printers (
            device_key, name, manufacturer,
            model, is_active, configuration
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (
        device_key, name, manufacturer,
        model, active, Jsonb(configuration),
    )).fetchone()["id"]


def preserve_asset(conn, filename, asset):

    rows = conn.execute("""
        SELECT id, content, checksum, size_bytes
        FROM playslip.template_assets
        WHERE template_version_id = %s
          AND asset_type = 'calibration_source'
          AND filename = %s
    """, (TEMPLATE_VERSION_ID, filename)).fetchall()

    require(len(rows) <= 1, "Duplicate calibration assets")

    if rows:

        row = rows[0]

        require(
            bytes(row["content"]) == asset["raw"]
            and row["checksum"] == asset["checksum"]
            and row["size_bytes"] == len(asset["raw"]),
            f"Existing asset mismatch: {filename}",
        )

        return row["id"]

    return conn.execute("""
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
            %s, 'calibration_source', %s,
            'application/json', %s, %s, %s, %s
        )
        RETURNING id
    """, (
        TEMPLATE_VERSION_ID,
        filename,
        asset["raw"],
        asset["checksum"],
        len(asset["raw"]),
        Jsonb({
            "original_source_path": asset["path"],
            "profile": "pass7",
        }),
    )).fetchone()["id"]


def import_profile(conn, sources):

    conn.execute(
        "SELECT pg_advisory_xact_lock(763428123)"
    )

    fields = verify_database(conn, sources)

    brother_id = register_printer(
        conn,
        PRINTER_KEY,
        "Brother_MFC_9130CW",
        "Brother",
        "MFC-9130CW",
        True,
        {
            "cups_queue": "Brother_MFC_9130CW",
            "discovered_state": "idle",
            "default_destination": False,
            "legacy_print_options": {
                "media": "Custom.3.25x8.5in",
                "InputSlot": "Manual",
                "print-scaling": "none",
                "sides": "one-sided",
                "copies": 1,
            },
        },
    )

    hp_id = register_printer(
        conn,
        "cups:HP_LaserJet_CM1415fnw_E9426E",
        "HP_LaserJet_CM1415fnw_E9426E",
        "HP",
        "LaserJet CM1415fnw",
        False,
        {
            "cups_queue": "HP_LaserJet_CM1415fnw_E9426E",
            "discovered_state": "disabled",
            "default_destination": False,
        },
    )

    asset_ids = {}

    for filename in (
        "pass7-field-offsets.json",
        "calibration-manifest.json",
    ):
        asset_ids[filename] = str(
            preserve_asset(
                conn, filename, sources["assets"][filename]
            )
        )

    source_asset = sources["assets"][
        "pass7-field-offsets.json"
    ]

    source_document = decode(source_asset["raw"])

    metadata = {
        "import_source": "legacy_pass7",
        "mapping_revision_id": MAPPING_ID,
        "source_asset_ids": asset_ids,
        "coordinate_convention": COORDINATE_SYSTEM,
        "paper_width_mm": "82.55",
        "paper_height_mm": "215.90",
        "physical_dimensions_verified": False,
        "mark_shape": "square",
        "mark_side_mm": "1.7",
        "legacy_max_measured_error_mm": "3.096",
        "residual_error_verified": False,
        "source_profile_complete": True,
        "expected_offset_count": 231,
        "verification_status": "pending",
    }

    existing = conn.execute("""
        SELECT *
        FROM printing.calibration_profiles
        WHERE printer_id = %s
          AND mapping_revision_id = %s
          AND profile_name = 'Pass 7'
          AND version_number = 1
    """, (brother_id, MAPPING_ID)).fetchone()

    if existing:

        require(
            existing["source_checksum"]
            == source_asset["checksum"]
            and existing["source_document"] == source_document
            and existing["metadata"] == metadata
            and not existing["is_verified"]
            and str(existing["template_version_id"])
                == TEMPLATE_VERSION_ID
            and existing["x_offset_mm"] == 0
            and existing["y_offset_mm"] == 0
            and existing["x_scale"] == 1
            and existing["y_scale"] == 1
            and existing["rotation_degrees"] == 0
            and existing["mark_diameter_mm"] == Decimal("1.7"),
            "Existing calibration profile differs",
        )

        profile_id = existing["id"]
        status = "skipped"

    else:

        profile_id = conn.execute("""
            INSERT INTO printing.calibration_profiles (
                printer_id,
                template_version_id,
                mapping_revision_id,
                profile_name,
                version_number,
                x_offset_mm,
                y_offset_mm,
                x_scale,
                y_scale,
                rotation_degrees,
                mark_diameter_mm,
                coordinate_system,
                is_verified,
                source_document,
                source_checksum,
                metadata
            )
            VALUES (
                %s, %s, %s,
                'Pass 7', 1,
                0, 0, 1, 1, 0, 1.7,
                'physical_mm', FALSE,
                %s, %s, %s
            )
            RETURNING id
        """, (
            brother_id,
            TEMPLATE_VERSION_ID,
            MAPPING_ID,
            Jsonb(source_document),
            source_asset["checksum"],
            Jsonb(metadata),
        )).fetchone()["id"]

        status = "imported"

    return {
        "status": status,
        "profile_id": profile_id,
        "brother_id": brother_id,
        "hp_id": hp_id,
        "asset_ids": asset_ids,
        "field_count": len(fields),
    }
