
"""Archive historical PDFs and calibration profile documents."""

from pathlib import Path
from hashlib import sha256
from psycopg.types.json import Jsonb
import json

from .historical_measurements import (
    PROFILE_ID,
    MAPPING_ID,
    TEMPLATE_ID,
    require,
)


EXPECTED = {
    "panel-a-four-corner-proof.pdf":
        "0d877bee446aeac83f836bd3fe9d5f6a9a5850150d95c9007c52a5ec9514f501",
    "pick3-calibration.pdf":
        "0dcb5cac7ebc364b376ecad3f503ed0d87f8f1c8beff1f8e52cf97522836be76",
    "pick3-231-pass2.pdf":
        "f99e984659591f8c3ab1956c04870e058b47d7ecf5e0bc11cb4ee93fc947e694",
    "pick3-231-pass3-squares.pdf":
        "aa379fa4d62dc44ee0c7d29807c22396a993c1839ca19aefa5d6e9a03b32a6c8",
    "pick3-231-pass4-squares.pdf":
        "ce1941f7a05dbd9a8e92c6e89d2958a61bfbc815e928c6f170cde828a81ebf03",
    "pick3-231-pass5.pdf":
        "26921320728923c1c0a16796d34d0e7d44865f29af3763964a080dc8bfc224a5",
    "pick3-231-pass6.pdf":
        "052dd4511a3e212f5916d97f6e3d66c6bced6082988259870cfb013247326613",
    "pick3-231-pass7-validation.pdf":
        "3d1ea158c86bed69fee7fc668eb0867ac2ecd1ab70effd9059d3fddbf7e054c2",
    "pick3-231-calibration.pdf":
        "b4dcb6fc3097d4766ba5285cb925b52c73515aa1f99691929d460b099fc2fad5",
    "sprint04-five-panel-test.pdf":
        "a290b825ae7788779bfa8493c98668c5f37938887729948feb678183b00df605",
    "pass4-profile.json":
        "718e2ba15ee138910a74bc1fbfb1ee971b491e70ce5e13a43a3745e43222a6d2",
    "pass5-profile.json":
        "9ea5fde8b3ff766ea6461cf7b143c16e49c4a66cc20b0b5682da373719629c63",
    "pass6-profile.json":
        "9eca7b602806c42fbae33263dc66fb5fe28281b04e422cea6e0ca3d4e33cde24",
}


ASSET_TYPES = (
    "historical_calibration_pdf",
    "historical_calibration_profile",
)


def digest(raw):

    return sha256(raw).hexdigest()


def load_artifacts(manifest_path):

    manifest = json.loads(
        Path(manifest_path).read_bytes()
    )

    require(
        manifest["database"] == "lotterydash"
        and manifest["profile_id"] == PROFILE_ID
        and manifest["mapping_revision_id"] == MAPPING_ID,
        "Historical manifest identity mismatch",
    )

    artifacts = []

    for filename, checksum in EXPECTED.items():

        matches = [
            record
            for record in manifest["files"]
            if record["filename"] == filename
            and record["sha256"] == checksum
            and record["status"] == "valid"
        ]

        require(
            len(matches) == 1,
            f"Missing or ambiguous artifact: {filename}",
        )

        record = matches[0]
        path = Path(record["path"])
        raw = path.read_bytes()

        require(
            len(raw) == record["size_bytes"]
            and digest(raw) == checksum,
            f"Artifact fingerprint mismatch: {filename}",
        )

        is_pdf = filename.endswith(".pdf")

        if is_pdf:

            require(
                raw.startswith(b"%PDF-")
                and b"%%EOF" in raw[-4096:],
                f"Invalid PDF structure: {filename}",
            )

            require(
                record["metadata"].get(
                    "pdfinfo_exit_status"
                ) == 0,
                f"PDF discovery validation missing: {filename}",
            )

            require(
                record["metadata"].get("Pages") == "1",
                f"Unexpected page count: {filename}",
            )

            document = None

        else:

            document = json.loads(raw)

            require(
                isinstance(document, dict)
                and "version" in document
                and "square_mm" in document,
                f"Invalid calibration profile: {filename}",
            )

        metadata = {
            "import_source": "legacy_calibration_archive",
            "original_source_path": str(path),
            "original_modified_at": record["modified_at"],
            "discovery_metadata": record["metadata"],
            "archive_only": True,
            "submission_verified": False,
            "project_association_verified": False,
            "mapping_association_verified": False,
            "physical_accuracy_verified": False,
            "production_approved": False,
        }

        if document is not None:

            metadata["legacy_profile_document"] = document

        artifacts.append({
            "filename": filename,
            "path": str(path),
            "raw": raw,
            "checksum": checksum,
            "asset_type": (
                ASSET_TYPES[0]
                if is_pdf else ASSET_TYPES[1]
            ),
            "media_type": (
                "application/pdf"
                if is_pdf else "application/json"
            ),
            "metadata": metadata,
        })

    require(
        len(artifacts) == 13,
        "Unexpected historical artifact count",
    )

    require(
        len({
            artifact["checksum"]
            for artifact in artifacts
        }) == 13,
        "Duplicate artifact contents",
    )

    return artifacts


def reconcile_artifact(conn, asset_id, artifact):

    row = conn.execute("""
        SELECT *
        FROM playslip.template_assets
        WHERE id = %s
    """, (asset_id,)).fetchone()

    require(
        row is not None,
        "Historical asset missing",
    )

    require(
        str(row["template_version_id"]) == TEMPLATE_ID
        and row["filename"] == artifact["filename"]
        and row["asset_type"] == artifact["asset_type"]
        and row["media_type"] == artifact["media_type"]
        and row["checksum"] == artifact["checksum"]
        and row["size_bytes"] == len(artifact["raw"])
        and bytes(row["content"]) == artifact["raw"]
        and row["metadata"] == artifact["metadata"],
        f"Historical asset reconciliation failed: "
        f"{artifact['filename']}",
    )

    require(
        digest(bytes(row["content"])) == row["checksum"],
        "Stored binary checksum mismatch",
    )

    return row


def import_artifacts(conn, artifacts):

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

    template = conn.execute("""
        SELECT v.id, t.is_active
        FROM playslip.template_versions v
        JOIN playslip.templates t
          ON t.id = v.template_id
        WHERE v.id = %s
    """, (TEMPLATE_ID,)).fetchone()

    require(
        template is not None
        and template["is_active"] is False,
        "Unexpected template activation state",
    )

    results = []

    for artifact in artifacts:

        existing = conn.execute("""
            SELECT id
            FROM playslip.template_assets
            WHERE template_version_id = %s
              AND asset_type = %s
              AND filename = %s
            FOR UPDATE
        """, (
            TEMPLATE_ID,
            artifact["asset_type"],
            artifact["filename"],
        )).fetchall()

        require(
            len(existing) <= 1,
            "Duplicate historical artifact records",
        )

        if existing:

            asset_id = existing[0]["id"]
            status = "skipped"

        else:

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
                    %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                RETURNING id
            """, (
                TEMPLATE_ID,
                artifact["asset_type"],
                artifact["filename"],
                artifact["media_type"],
                artifact["raw"],
                artifact["checksum"],
                len(artifact["raw"]),
                Jsonb(artifact["metadata"]),
            )).fetchone()

            asset_id = row["id"]
            status = "imported"

        reconcile_artifact(
            conn, asset_id, artifact
        )

        results.append({
            "asset_id": str(asset_id),
            "filename": artifact["filename"],
            "status": status,
            "checksum": artifact["checksum"],
            "size_bytes": len(artifact["raw"]),
        })

    return results
