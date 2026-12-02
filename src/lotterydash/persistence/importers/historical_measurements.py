
"""Preserve historical calibration measurement evidence."""

from pathlib import Path
from decimal import Decimal
from hashlib import sha256
from psycopg.types.json import Jsonb
import csv
import io
import json
import math


PROFILE_ID = "14ded785-878f-4626-a291-393870597101"
MAPPING_ID = "dbb67bd8-52da-47f1-8334-d847295b1167"
TEMPLATE_ID = "5c4461b6-0652-469d-9f34-83fc3120a024"

RUN_NAME = "Legacy measurements contributing to Pass 7"

SOURCE_HASHES = {
    "pass7-measurements.csv":
        "7477839c4e8f41b25d322661552898465fc89bd5731e60189d447258343a444d",
    "measurements.json":
        "9e16dab250a65b92d60753b3fbfdca0e10eed41248b6505bebd886fda96471be",
    "pass7-field-placement.csv":
        "a6f9ba566549936d7721f69db364d0b2b9365feace088ab5714f948d334ce600",
}

COLUMNS = {
    "field",
    "target_x_mm",
    "target_y_mm",
    "printed_x_mm",
    "printed_y_mm",
    "delta_x_mm",
    "delta_y_mm",
    "pass7_x_offset_mm",
    "pass7_y_offset_mm",
    "error_mm",
}


def require(condition, message):

    if not condition:
        raise ValueError(message)


def digest(raw):

    return sha256(raw).hexdigest()


def exact_decimal(value):

    number = Decimal(value)

    require(
        number.is_finite()
        and abs(number) < 10000,
        "Invalid measurement value",
    )

    require(
        number == number.quantize(
            Decimal("0.000001")
        ),
        "Measurement precision would be lost",
    )

    return number


def load_history(manifest_path):

    manifest = json.loads(
        Path(manifest_path).read_bytes()
    )

    require(
        manifest["database"] == "lotterydash"
        and manifest["profile_id"] == PROFILE_ID
        and manifest["mapping_revision_id"] == MAPPING_ID,
        "Historical manifest identity mismatch",
    )

    assets = {}

    for filename, checksum in SOURCE_HASHES.items():

        candidates = [
            record
            for record in manifest["files"]
            if record["filename"] == filename
            and record["sha256"] == checksum
            and record["status"] == "valid"
        ]

        require(
            len(candidates) == 1,
            f"Ambiguous historical source: {filename}",
        )

        record = candidates[0]
        path = Path(record["path"])
        raw = path.read_bytes()

        require(
            len(raw) == record["size_bytes"]
            and digest(raw) == checksum,
            f"Historical source changed: {filename}",
        )

        assets[filename] = {
            "path": str(path),
            "raw": raw,
            "checksum": checksum,
            "media_type": (
                "text/csv"
                if filename.endswith(".csv")
                else "application/json"
            ),
        }

    reader = csv.DictReader(
        io.StringIO(
            assets["pass7-measurements.csv"][
                "raw"
            ].decode("utf-8-sig")
        )
    )

    require(
        set(reader.fieldnames or []) == COLUMNS,
        "Unexpected measurement columns",
    )

    rows = {}

    for row in reader:

        key = row["field"]

        require(
            key not in rows,
            f"Duplicate measurement: {key}",
        )

        values = {
            column: exact_decimal(row[column])
            for column in COLUMNS
            if column != "field"
        }

        require(
            values["error_mm"] >= 0,
            f"Negative reported error: {key}",
        )

        for axis in ("x", "y"):

            difference = abs(
                values[f"target_{axis}_mm"]
                - values[f"printed_{axis}_mm"]
                - values[f"delta_{axis}_mm"]
            )

            require(
                difference <= Decimal("0.0015"),
                f"Measurement delta mismatch: {key}",
            )

        radial = math.hypot(
            float(values["delta_x_mm"]),
            float(values["delta_y_mm"]),
        )

        require(
            abs(radial - float(values["error_mm"]))
            <= 0.0015,
            f"Reported radial error mismatch: {key}",
        )

        rows[key] = {
            "values": values,
            "source": row,
        }

    require(
        len(rows) == 231,
        "Incomplete historical measurements",
    )

    document = json.loads(
        assets["measurements.json"]["raw"]
    )

    require(
        len(document["corners"]) == 4,
        "Invalid historical corner inventory",
    )

    require(
        set(document["measurements"]) == set(rows),
        "JSON and CSV field coverage mismatch",
    )

    return {
        "assets": assets,
        "rows": rows,
        "measurement_document": document,
    }


def field_context(conn):

    profile = conn.execute("""
        SELECT id, mapping_revision_id,
               template_version_id, is_verified
        FROM printing.calibration_profiles
        WHERE id = %s
    """, (PROFILE_ID,)).fetchone()

    require(
        profile is not None
        and str(profile["mapping_revision_id"])
            == MAPPING_ID
        and str(profile["template_version_id"])
            == TEMPLATE_ID,
        "Calibration profile association mismatch",
    )

    require(
        profile["is_verified"] is False,
        "Unexpected calibration approval state",
    )

    rows = conn.execute("""
        SELECT f.id, f.field_key,
               o.x_offset_mm, o.y_offset_mm
        FROM playslip.fields f
        JOIN printing.field_offsets o
          ON o.field_id = f.id
         AND o.mapping_revision_id =
             f.mapping_revision_id
        WHERE f.mapping_revision_id = %s
          AND o.profile_id = %s
    """, (MAPPING_ID, PROFILE_ID)).fetchall()

    require(
        len(rows) == 231,
        "Incomplete permanent field context",
    )

    return {
        row["field_key"]: row
        for row in rows
    }


def preserve_asset(conn, filename, asset):

    existing = conn.execute("""
        SELECT id, content, checksum, size_bytes
        FROM playslip.template_assets
        WHERE template_version_id = %s
          AND asset_type = 'historical_measurement_source'
          AND filename = %s
    """, (TEMPLATE_ID, filename)).fetchall()

    require(
        len(existing) <= 1,
        f"Duplicate historical asset: {filename}",
    )

    if existing:

        row = existing[0]

        require(
            bytes(row["content"]) == asset["raw"]
            and row["checksum"] == asset["checksum"]
            and row["size_bytes"] == len(asset["raw"]),
            f"Historical asset conflict: {filename}",
        )

        return str(row["id"])

    row = conn.execute("""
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
            %s, 'historical_measurement_source',
            %s, %s, %s, %s, %s, %s
        )
        RETURNING id
    """, (
        TEMPLATE_ID,
        filename,
        asset["media_type"],
        asset["raw"],
        asset["checksum"],
        len(asset["raw"]),
        Jsonb({
            "original_source_path": asset["path"],
            "import_source": "legacy_calibration",
            "physical_residual_verified": False,
        }),
    )).fetchone()

    return str(row["id"])


def reconcile_history(conn, run_id, sources):

    stored = conn.execute("""
        SELECT
            f.field_key,
            m.expected_x_mm,
            m.expected_y_mm,
            m.measured_x_mm,
            m.measured_y_mm,
            m.error_x_mm,
            m.error_y_mm,
            m.metadata
        FROM printing.calibration_measurements m
        JOIN playslip.fields f
          ON f.id = m.field_id
         AND f.mapping_revision_id =
             m.mapping_revision_id
        WHERE m.run_id = %s
    """, (run_id,)).fetchall()

    require(
        len(stored) == 231,
        "Historical measurement count mismatch",
    )

    by_key = {
        row["field_key"]: row
        for row in stored
    }

    require(
        set(by_key) == set(sources["rows"]),
        "Historical measurement coverage mismatch",
    )

    for key, source in sources["rows"].items():

        row = by_key[key]
        values = source["values"]

        for axis in ("x", "y"):

            expected = values[f"target_{axis}_mm"]
            measured = values[f"printed_{axis}_mm"]

            require(
                row[f"expected_{axis}_mm"] == expected
                and row[f"measured_{axis}_mm"] == measured,
                f"Stored coordinate mismatch: {key}",
            )

            require(
                row[f"error_{axis}_mm"]
                == measured - expected,
                f"Generated error mismatch: {key}",
            )

        require(
            row["metadata"]["source_csv_row"]
                == source["source"],
            f"Original CSV row mismatch: {key}",
        )

        require(
            row["metadata"][
                "physical_residual_verified"
            ] is False,
            "Invalid physical verification claim",
        )

    return by_key


def import_history(conn, sources):

    identity = conn.execute("""
        SELECT current_database() AS db,
               current_user AS username
    """).fetchone()

    require(
        identity["db"] == "lotterydash"
        and identity["username"] == "lotterydash",
        "Incorrect database identity",
    )

    conn.execute(
        "SELECT pg_advisory_xact_lock(763428124)"
    )

    fields = field_context(conn)

    require(
        set(fields) == set(sources["rows"]),
        "Historical field association mismatch",
    )

    for key, source in sources["rows"].items():

        values = source["values"]
        field = fields[key]

        require(
            values["pass7_x_offset_mm"]
                == field["x_offset_mm"]
            and values["pass7_y_offset_mm"]
                == field["y_offset_mm"],
            f"Pass 7 offset mismatch: {key}",
        )

    asset_ids = {
        filename: preserve_asset(
            conn, filename, asset
        )
        for filename, asset in sources["assets"].items()
    }

    source_document = {
        "import_source": "historical_calibration",
        "relationship": "measurements_contributing_to_pass7",
        "source_asset_ids": asset_ids,
        "source_hashes": SOURCE_HASHES,
        "coordinate_frame_verified": False,
        "physical_residual_verified": False,
        "historical_run_timestamp_verified": False,
        "reported_error_direction": "target_minus_printed",
        "database_error_direction": "measured_minus_expected",
    }

    existing = conn.execute("""
        SELECT id, source_document
        FROM printing.calibration_runs
        WHERE profile_id = %s
          AND run_name = %s
        FOR UPDATE
    """, (PROFILE_ID, RUN_NAME)).fetchall()

    require(
        len(existing) <= 1,
        "Duplicate historical calibration run",
    )

    if existing:

        require(
            existing[0]["source_document"]
                == source_document,
            "Historical calibration provenance conflict",
        )

        run_id = existing[0]["id"]

        reconcile_history(conn, run_id, sources)

        return {
            "status": "skipped",
            "run_id": str(run_id),
            "measurements": 231,
            "asset_ids": asset_ids,
        }

    # Timestamps represent archival insertion,
    # not a verified historical measurement date.
    # Run-level residual metrics remain NULL.

    run = conn.execute("""
        INSERT INTO printing.calibration_runs (
            profile_id,
            mapping_revision_id,
            run_name,
            status,
            expected_field_count,
            measured_field_count,
            source_document,
            notes
        )
        VALUES (
            %s, %s, %s, 'completed',
            231, 231, %s, %s
        )
        RETURNING id
    """, (
        PROFILE_ID,
        MAPPING_ID,
        RUN_NAME,
        Jsonb(source_document),
        "Historical evidence archived. "
        "Completed denotes archival coverage, "
        "not physical Pass 7 verification.",
    )).fetchone()

    run_id = run["id"]

    for key, source in sources["rows"].items():

        values = source["values"]

        conn.execute("""
            INSERT INTO printing.calibration_measurements (
                run_id,
                mapping_revision_id,
                field_id,
                sample_number,
                expected_x_mm,
                expected_y_mm,
                measured_x_mm,
                measured_y_mm,
                metadata
            )
            VALUES (
                %s, %s, %s, 1,
                %s, %s, %s, %s, %s
            )
        """, (
            run_id,
            MAPPING_ID,
            fields[key]["id"],
            values["target_x_mm"],
            values["target_y_mm"],
            values["printed_x_mm"],
            values["printed_y_mm"],
            Jsonb({
                "source_csv_row": source["source"],
                "coordinate_frame_verified": False,
                "physical_residual_verified": False,
                "historical_measurement": True,
            }),
        ))

    reconcile_history(conn, run_id, sources)

    return {
        "status": "imported",
        "run_id": str(run_id),
        "measurements": 231,
        "asset_ids": asset_ids,
    }
