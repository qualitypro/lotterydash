
"""Exact decimal persistence for legacy Pass 7 offsets."""

from decimal import Decimal

from psycopg.types.json import Jsonb

from .calibration_importer import (
    MAPPING_ID,
    TEMPLATE_VERSION_ID,
    PRINTER_KEY,
    COORDINATE_SYSTEM,
    require,
    verify_database,
)


def exact_decimal(value):
    require(
        type(value) in (int, Decimal),
        "Offset must be an exact decimal",
    )

    number = Decimal(value)

    require(
        number.is_finite()
        and abs(number) < 10000,
        "Invalid offset magnitude",
    )

    require(
        number == number.quantize(
            Decimal("0.000001")
        ),
        "Offset precision exceeds database scale",
    )

    return number


def expected_offsets(sources):

    result = {}

    for key, pair in sources["offsets"].items():

        require(
            isinstance(pair, list)
            and len(pair) == 2,
            f"Invalid offset pair: {key}",
        )

        result[key] = (
            exact_decimal(pair[0]),
            exact_decimal(pair[1]),
        )

    require(
        len(result) == 231,
        "Expected exactly 231 field offsets",
    )

    return result


def verify_profile(conn, profile_id, sources):

    row = conn.execute("""
        SELECT
            p.*,
            printer.device_key
        FROM printing.calibration_profiles p
        JOIN printing.printers printer
            ON printer.id = p.printer_id
        WHERE p.id = %s
    """, (profile_id,)).fetchone()

    require(row is not None, "Calibration profile missing")

    require(
        str(row["mapping_revision_id"]) == MAPPING_ID,
        "Calibration mapping revision mismatch",
    )

    require(
        str(row["template_version_id"])
        == TEMPLATE_VERSION_ID,
        "Calibration template mismatch",
    )

    require(
        row["device_key"] == PRINTER_KEY,
        "Calibration printer mismatch",
    )

    require(
        row["profile_name"] == "Pass 7"
        and row["version_number"] == 1,
        "Unexpected calibration profile",
    )

    require(
        row["source_checksum"]
        == sources["manifest"]["offsets_sha256"],
        "Calibration source checksum mismatch",
    )

    require(
        row["coordinate_system"] == "physical_mm",
        "Calibration coordinate system mismatch",
    )

    require(
        row["metadata"]["coordinate_convention"]
        == COORDINATE_SYSTEM,
        "Calibration coordinate convention mismatch",
    )

    require(
        row["x_offset_mm"] == 0
        and row["y_offset_mm"] == 0
        and row["x_scale"] == 1
        and row["y_scale"] == 1
        and row["rotation_degrees"] == 0,
        "Unexpected global transformations",
    )

    return row


def offset_metadata(key, sources):

    return {
        "source_field_key": key,
        "source_profile": "pass7",
        "source_checksum":
            sources["manifest"]["offsets_sha256"],
        "coordinate_convention": COORDINATE_SYSTEM,
        "offset_kind": "absolute_correction",
        "residual_accuracy_verified": False,
    }


def reconcile_offsets(conn, profile_id, sources):

    verify_profile(conn, profile_id, sources)

    expected = expected_offsets(sources)

    rows = conn.execute("""
        SELECT
            o.field_id,
            o.mapping_revision_id,
            o.x_offset_mm,
            o.y_offset_mm,
            o.is_measured,
            o.confidence,
            o.metadata,
            f.field_key
        FROM printing.field_offsets o
        JOIN playslip.fields f
            ON f.id = o.field_id
           AND f.mapping_revision_id =
               o.mapping_revision_id
        WHERE o.profile_id = %s
    """, (profile_id,)).fetchall()

    require(
        len(rows) == len(expected),
        "Stored offset count mismatch",
    )

    actual = {
        row["field_key"]: row
        for row in rows
    }

    require(
        len(actual) == len(rows)
        and set(actual) == set(expected),
        "Stored offset field coverage mismatch",
    )

    for key, pair in expected.items():

        row = actual[key]

        require(
            str(row["mapping_revision_id"])
            == MAPPING_ID,
            f"Mapping revision mismatch: {key}",
        )

        require(
            isinstance(row["x_offset_mm"], Decimal)
            and isinstance(row["y_offset_mm"], Decimal),
            f"Unexpected numeric type: {key}",
        )

        require(
            row["x_offset_mm"] == pair[0]
            and row["y_offset_mm"] == pair[1],
            f"Offset precision mismatch: {key}",
        )

        require(
            row["is_measured"] is True,
            f"Measurement provenance mismatch: {key}",
        )

        require(
            row["confidence"] is None,
            f"Unexpected confidence value: {key}",
        )

        require(
            row["metadata"] == offset_metadata(
                key, sources
            ),
            f"Offset metadata mismatch: {key}",
        )

    return actual


def persist_offsets(conn, profile_id, sources):

    conn.execute(
        "SELECT pg_advisory_xact_lock(763428123)"
    )

    fields = verify_database(conn, sources)

    verify_profile(conn, profile_id, sources)

    expected = expected_offsets(sources)

    existing = conn.execute("""
        SELECT count(*) AS n
        FROM printing.field_offsets
        WHERE profile_id = %s
    """, (profile_id,)).fetchone()["n"]

    if existing:

        require(
            existing == len(expected),
            "Partial offset import detected",
        )

        reconcile_offsets(
            conn, profile_id, sources
        )

        return {
            "status": "skipped",
            "fields": len(expected),
            "inserted": 0,
            "skipped": len(expected),
        }

    for field in fields:

        key = field["field_key"]
        x, y = expected[key]

        conn.execute("""
            INSERT INTO printing.field_offsets (
                profile_id,
                mapping_revision_id,
                field_id,
                x_offset_mm,
                y_offset_mm,
                is_measured,
                metadata
            )
            VALUES (
                %s, %s, %s, %s, %s, TRUE, %s
            )
        """, (
            profile_id,
            MAPPING_ID,
            field["id"],
            x,
            y,
            Jsonb(offset_metadata(key, sources)),
        ))

    reconcile_offsets(
        conn, profile_id, sources
    )

    return {
        "status": "imported",
        "fields": len(expected),
        "inserted": len(expected),
        "skipped": 0,
    }
