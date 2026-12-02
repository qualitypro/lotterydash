"""Import original playslip templates and binary assets."""

from pathlib import Path
from hashlib import sha256
import json
import math
import struct

from psycopg.types.json import Jsonb


class TemplateImportError(ValueError):
    """Invalid or inconsistent template source."""


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise TemplateImportError(message)


def read_verified(path, inventory):
    path = Path(path).resolve()

    record = inventory.get(str(path))

    require(record is not None, f"Unknown source: {path}")

    require(
        record["status"] == "valid",
        f"Source not validated: {path}",
    )

    require(
        path.stat().st_size <= 64 * 1024 * 1024,
        f"Source exceeds size limit: {path}",
    )

    raw = path.read_bytes()

    require(
        digest(raw) == record["sha256"],
        f"Source changed since discovery: {path}",
    )

    require(
        len(raw) == record["size_bytes"],
        f"Source size mismatch: {path}",
    )

    return raw


def load_sources(root, manifest_path):

    manifest = json.loads(
        Path(manifest_path).read_text()
    )

    require(
        manifest["database"] == "lotterydash",
        "Unexpected manifest database",
    )

    inventory = {
        record["path"]: record
        for record in manifest["files"]
    }

    root = Path(root)

    image_path = root / "images/pick3-playslip.png"
    corners_path = root / "maps/pick3-slip-corners.json"
    calibration_path = root / "maps/cash3/calibration-manifest.json"
    mapping_path = root / "maps/cash3/field-map-231.json"
    original_path = root / "maps/pick3-mapping.json"

    image = read_verified(image_path, inventory)
    corners_raw = read_verified(corners_path, inventory)
    calibration_raw = read_verified(calibration_path, inventory)
    mapping_raw = read_verified(mapping_path, inventory)
    original_raw = read_verified(original_path, inventory)

    require(
        image[:8] == b"\x89PNG\r\n\x1a\n"
        and image[12:16] == b"IHDR",
        "Invalid PNG header",
    )

    width, height = struct.unpack(
        ">II", image[16:24]
    )

    require(
        (width, height) == (2550, 3510),
        "Unexpected scan dimensions",
    )

    corners_document = json.loads(corners_raw)
    corners = corners_document["corners"]

    require(
        set(corners) == {"tl", "tr", "br", "bl"},
        "Invalid corner keys",
    )

    for name, point in corners.items():

        require(
            isinstance(point, list)
            and len(point) == 2
            and all(
                type(value) in (int, float)
                and math.isfinite(value)
                and 0 <= value <= 1
                for value in point
            ),
            f"Invalid corner: {name}",
        )

    ordered = [
        corners[key]
        for key in ("tl", "tr", "br", "bl")
    ]

    area = abs(sum(
        a[0] * b[1] - b[0] * a[1]
        for a, b in zip(
            ordered, ordered[1:] + ordered[:1]
        )
    )) / 2

    require(area > 0, "Degenerate corner geometry")

    calibration = json.loads(calibration_raw)

    require(
        calibration["mapping_sha256"] == digest(mapping_raw),
        "Calibration mapping checksum mismatch",
    )

    require(
        (calibration_path.parent /
         calibration["mapping_file"]).resolve()
        == mapping_path.resolve(),
        "Calibration mapping path mismatch",
    )

    require(
        (calibration_path.parent /
         calibration["corners_file"]).resolve()
        == corners_path.resolve(),
        "Calibration corner path mismatch",
    )

    for raw, expected in (
        (mapping_raw, 231),
        (original_raw, 43),
    ):
        mapping = json.loads(raw)

        require(
            mapping["image_width"] == width
            and mapping["image_height"] == height,
            "Mapping image dimensions mismatch",
        )

        require(
            len(mapping["points"]) == expected,
            "Unexpected mapping field count",
        )

    return {
        "width": width,
        "height": height,
        "corners": corners,
        "corners_document": corners_document,
        "image": image,
        "image_path": image_path.resolve(),
        "corners_raw": corners_raw,
        "corners_path": corners_path.resolve(),
        "calibration_manifest_sha256": digest(calibration_raw),
        "mapping_sha256": digest(mapping_raw),
        "original_mapping_sha256": digest(original_raw),
    }


def import_template(conn, sources):

    identity = conn.execute("""
        SELECT current_database() AS db,
               current_user AS username
    """).fetchone()

    require(
        identity["db"] == "lotterydash"
        and identity["username"] == "lotterydash",
        "Unexpected database identity",
    )

    conn.execute("""
        SELECT pg_advisory_xact_lock(763428122)
    """)

    game = conn.execute("""
        SELECT g.id
        FROM lottery.games g
        JOIN lottery.jurisdictions j
            ON j.id = g.jurisdiction_id
        WHERE g.code = 'pick3'
          AND j.code = 'US-FL'
    """).fetchone()

    require(game is not None, "Pick 3 catalog missing")

    code = "us-fl-pick3-legacy-scan"

    template = conn.execute("""
        SELECT id, game_id
        FROM playslip.templates
        WHERE code = %s
        FOR UPDATE
    """, (code,)).fetchone()

    status = "skipped"

    if template is None:

        template = conn.execute("""
            INSERT INTO playslip.templates (
                game_id,
                code,
                name,
                description,
                is_active,
                metadata
            )
            VALUES (%s, %s, %s, %s, FALSE, %s)
            RETURNING id, game_id
        """, (
            game["id"],
            code,
            "Florida Pick 3 Legacy Playslip",
            "Original scanned Pick 3 playslip",
            Jsonb({
                "import_source": "legacy_scan",
                "importer_version": 1,
                "verification_status": "pending",
            }),
        )).fetchone()

        status = "imported"

    require(
        template["game_id"] == game["id"],
        "Template game mismatch",
    )

    source_document = {
        "scan_sha256": digest(sources["image"]),
        "corners_sha256": digest(sources["corners_raw"]),
        "calibration_manifest_sha256":
            sources["calibration_manifest_sha256"],
        "mapping_sha256": sources["mapping_sha256"],
        "original_mapping_sha256":
            sources["original_mapping_sha256"],
        "corner_document": sources["corners_document"],
        "coordinate_system": "pending_confirmation",
    }

    version_checksum = digest(
        json.dumps(
            source_document,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )

    version = conn.execute("""
        SELECT *
        FROM playslip.template_versions
        WHERE template_id = %s
          AND version_number = 1
    """, (template["id"],)).fetchone()

    if version is None:

        require(
            status == "imported",
            "Existing template has incomplete version history",
        )

        version = conn.execute("""
            INSERT INTO playslip.template_versions (
                template_id,
                version_number,
                scan_width_px,
                scan_height_px,
                orientation,
                dimensions_verified,
                slip_corners,
                source_document,
                source_checksum
            )
            VALUES (
                %s, 1, %s, %s,
                'portrait', FALSE, %s, %s, %s
            )
            RETURNING *
        """, (
            template["id"],
            sources["width"],
            sources["height"],
            Jsonb(sources["corners"]),
            Jsonb(source_document),
            version_checksum,
        )).fetchone()

    require(
        version["source_checksum"] == version_checksum,
        "Template version fingerprint mismatch",
    )

    require(
        version["source_document"] == source_document,
        "Template source document mismatch",
    )

    require(
        version["slip_corners"] == sources["corners"],
        "Stored corner geometry mismatch",
    )

    require(
        version["scan_width_px"] == sources["width"]
        and version["scan_height_px"] == sources["height"],
        "Stored scan dimensions mismatch",
    )

    require(
        not version["dimensions_verified"],
        "Unexpected physical dimension approval",
    )

    assets = (
        (
            "original_scan",
            sources["image_path"],
            sources["image"],
            "image/png",
        ),
        (
            "corner_geometry",
            sources["corners_path"],
            sources["corners_raw"],
            "application/json",
        ),
    )

    for asset_type, path, raw, media_type in assets:

        existing = conn.execute("""
            SELECT *
            FROM playslip.template_assets
            WHERE template_version_id = %s
              AND asset_type = %s
        """, (
            version["id"],
            asset_type,
        )).fetchall()

        require(
            len(existing) <= 1,
            "Duplicate template assets",
        )

        if not existing:

            require(
                status == "imported",
                "Existing template asset missing",
            )

            asset = conn.execute("""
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
                    %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                RETURNING *
            """, (
                version["id"],
                asset_type,
                path.name,
                media_type,
                raw,
                digest(raw),
                len(raw),
                Jsonb({
                    "original_source_path": str(path),
                    "import_source": "legacy_file",
                }),
            )).fetchone()

        else:

            asset = existing[0]

        require(
            bytes(asset["content"]) == raw,
            f"Binary asset mismatch: {path.name}",
        )

        require(
            asset["checksum"] == digest(raw),
            f"Asset checksum mismatch: {path.name}",
        )

        require(
            asset["size_bytes"] == len(raw),
            f"Asset size mismatch: {path.name}",
        )

    return {
        "status": status,
        "template_id": template["id"],
        "template_version_id": version["id"],
        "code": code,
        "scan_sha256": digest(sources["image"]),
        "scan_bytes": len(sources["image"]),
        "corner_sha256": digest(sources["corners_raw"]),
        "version_checksum": version_checksum,
    }
