"""Preserve exact original legacy project document bytes."""

from pathlib import Path
from hashlib import sha256
import json

from psycopg.types.json import Jsonb


ASSET_TYPE = "legacy_project_json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_projects(conn):

    rows = conn.execute("""
        SELECT
            p.id AS project_id,
            p.name,
            p.legacy_source_path,
            r.id AS revision_id,
            r.revision_number,
            r.source_document,
            r.source_checksum
        FROM workspace.projects p
        JOIN workspace.project_revisions r
          ON r.project_id = p.id
         AND r.revision_number = 1
        WHERE p.legacy_source_path IS NOT NULL
        ORDER BY p.name
    """).fetchall()

    result = []

    for row in rows:

        path = Path(row["legacy_source_path"])

        require(
            path.is_file(),
            f"Missing project source: {path}",
        )

        require(
            path.stat().st_size <= 32 * 1024 * 1024,
            f"Project source too large: {path}",
        )

        raw = path.read_bytes()
        checksum = sha256(raw).hexdigest()

        require(
            checksum == row["source_checksum"],
            f"Project checksum mismatch: {path}",
        )

        require(
            json.loads(raw) == row["source_document"],
            f"Project document mismatch: {path}",
        )

        result.append({
            **row,
            "path": path,
            "raw": raw,
            "checksum": checksum,
            "filename": path.name,
        })

    return result


def asset_metadata(project):

    return {
        "archive_only": True,
        "original_source_path": str(project["path"]),
        "original_revision_number": project["revision_number"],
        "source_checksum": project["checksum"],
        "byte_preservation": True,
        "importer_version": 1,
    }


def reconcile_asset(conn, project):

    rows = conn.execute("""
        SELECT *
        FROM workspace.project_assets
        WHERE revision_id = %s
          AND asset_type = %s
    """, (
        project["revision_id"],
        ASSET_TYPE,
    )).fetchall()

    require(
        len(rows) == 1,
        f"Expected one original asset: {project['name']}",
    )

    row = rows[0]

    require(
        row["filename"] == project["filename"],
        "Archived filename mismatch",
    )

    require(
        row["media_type"] == "application/json",
        "Archived media type mismatch",
    )

    require(
        row["content"] is not None,
        "Missing original binary content",
    )

    raw = bytes(row["content"])

    require(
        raw == project["raw"],
        "Archived original bytes mismatch",
    )

    require(
        row["size_bytes"] == len(raw),
        "Archived size mismatch",
    )

    require(
        row["checksum"] == sha256(raw).hexdigest()
        == project["checksum"],
        "Archived checksum mismatch",
    )

    require(
        row["metadata"] == asset_metadata(project),
        "Archived metadata mismatch",
    )

    return row


def archive_project(conn, project):

    conn.execute(
        "SELECT pg_advisory_xact_lock(763428125)"
    )

    revision = conn.execute("""
        SELECT id, source_checksum, source_document
        FROM workspace.project_revisions
        WHERE id = %s AND project_id = %s
        FOR UPDATE
    """, (
        project["revision_id"],
        project["project_id"],
    )).fetchone()

    require(
        revision is not None,
        "Original project revision missing",
    )

    require(
        revision["source_checksum"] == project["checksum"]
        and revision["source_document"]
        == json.loads(project["raw"]),
        "Original project revision changed",
    )

    existing = conn.execute("""
        SELECT count(*) AS n
        FROM workspace.project_assets
        WHERE revision_id = %s
          AND asset_type = %s
    """, (
        project["revision_id"],
        ASSET_TYPE,
    )).fetchone()["n"]

    if existing:

        row = reconcile_asset(conn, project)

        return {
            "status": "skipped",
            "asset_id": str(row["id"]),
            "project": project["name"],
        }

    conn.execute("""
        INSERT INTO workspace.project_assets (
            revision_id,
            asset_type,
            filename,
            media_type,
            content,
            checksum,
            size_bytes,
            metadata
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """, (
        project["revision_id"],
        ASSET_TYPE,
        project["filename"],
        "application/json",
        project["raw"],
        project["checksum"],
        len(project["raw"]),
        Jsonb(asset_metadata(project)),
    ))

    row = reconcile_asset(conn, project)

    return {
        "status": "imported",
        "asset_id": str(row["id"]),
        "project": project["name"],
    }
