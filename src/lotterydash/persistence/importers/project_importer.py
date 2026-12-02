"""Transactional importer for legacy LotteryDash projects."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
import json

from psycopg.types.json import Jsonb

from lotterydash.persistence.importers.game_catalog import (
    resolve_candidate,
)


class ProjectImportError(ValueError):
    """Invalid or unsupported legacy project."""


class DryRunRollback(Exception):
    """Force rollback after successful dry-run validation."""


def reject_duplicate_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ProjectImportError(
                f"Duplicate JSON key: {key}"
            )

        result[key] = value

    return result


def reject_nonfinite(value):
    raise ProjectImportError(
        f"Invalid JSON number: {value}"
    )


def read_source(path: Path):
    path = path.resolve()

    if path.stat().st_size > 32 * 1024 * 1024:
        raise ProjectImportError(
            "Project exceeds import size limit"
        )

    raw = path.read_bytes()

    document = json.loads(
        raw.decode("utf-8-sig"),
        object_pairs_hook=reject_duplicate_keys,
        parse_constant=reject_nonfinite,
    )

    if not isinstance(document, dict):
        raise ProjectImportError(
            "Project root must be an object"
        )

    return document, sha256(raw).hexdigest()


def parse_amount(value):
    if value is None or value == "":
        return None

    if isinstance(value, bool):
        raise ProjectImportError("Invalid wager")

    try:
        amount = Decimal(str(value))

    except InvalidOperation as exc:
        raise ProjectImportError(
            f"Invalid wager: {value!r}"
        ) from exc

    if not amount.is_finite() or amount < 0:
        raise ProjectImportError(
            f"Invalid wager: {value!r}"
        )

    if amount > Decimal("9999999999.99"):
        raise ProjectImportError(
            "Wager exceeds database precision"
        )

    if amount != amount.quantize(Decimal("0.01")):
        raise ProjectImportError(
            "Wager contains fractional cents"
        )

    return amount


def normalize_play(play, index):
    if not isinstance(play, dict):
        raise ProjectImportError(
            f"Panel {index}: expected object"
        )

    digits = play.get("digits")

    if digits is not None and not isinstance(digits, str):
        raise ProjectImportError(
            f"Panel {index}: digits must remain text"
        )

    raw_mode = play.get("mode", "")
    mode = str(raw_mode).strip().lower()

    mode = mode.replace("-", "_").replace(" ", "_")

    raw_void = play.get("is_void", play.get("void", False))

    if not isinstance(raw_void, bool):
        raise ProjectImportError(
            f"Panel {index}: invalid void flag"
        )

    is_void = raw_void or mode in {
        "void", "voided",
    }

    if mode in {
        "quick_pick", "quickpick", "qp",
    }:
        selection_mode = "quick_pick"

    elif mode in {
        "empty", "blank", "void", "voided",
    }:
        selection_mode = "empty"

    elif mode in {
        "", "manual", "normal",
    }:
        selection_mode = (
            "manual" if digits else "empty"
        )

    else:
        raise ProjectImportError(
            f"Panel {index}: unsupported mode {raw_mode!r}"
        )

    return {
        "panel_index": index,
        "selection_text": digits,
        "wager_amount": parse_amount(
            play.get("amount")
        ),
        "selection_mode": selection_mode,
        "is_void": is_void,
        "source_document": play,
    }


def validate_source(document):
    for key in ("name", "game"):
        value = document.get(key)

        if not isinstance(value, str) or not value.strip():
            raise ProjectImportError(
                f"Invalid project {key}"
            )

    schema_version = document.get(
        "schema_version", 1
    )

    if (
        type(schema_version) is not int
        or schema_version < 1
    ):
        raise ProjectImportError(
            "Invalid schema version"
        )

    for key in ("global_options", "game_setup"):
        value = document.get(key, {})

        if not isinstance(value, dict):
            raise ProjectImportError(
                f"{key} must be an object"
            )

    approved = document.get(
        "mapping_approved", False
    )

    if not isinstance(approved, bool):
        raise ProjectImportError(
            "Invalid mapping approval flag"
        )

    plays = document.get("plays")

    if not isinstance(plays, list):
        raise ProjectImportError(
            "Plays must be an array"
        )

    return [
        normalize_play(play, index)
        for index, play in enumerate(plays)
    ]


def resolve_game(conn, legacy_game):
    code = resolve_candidate(legacy_game)

    if not code:
        raise ProjectImportError(
            f"Unresolved game: {legacy_game}"
        )

    game = conn.execute("""
        SELECT g.id, g.code
        FROM lottery.games g
        JOIN lottery.jurisdictions j
            ON j.id = g.jurisdiction_id
        WHERE j.code = 'US-FL'
          AND g.code = %s
    """, (code,)).fetchone()

    if not game:
        raise ProjectImportError(
            f"Missing catalog game: {code}"
        )

    return game


def import_project(conn, path: Path):
    path = path.resolve()

    document, checksum = read_source(path)
    plays = validate_source(document)

    game = resolve_game(
        conn, document["game"]
    )

    conn.execute("""
        SELECT pg_advisory_xact_lock(763428121)
    """)

    existing = conn.execute("""
        SELECT
            p.id,
            p.game_id,
            p.current_revision,
            p.lock_version,
            p.status,
            r.source_checksum
        FROM workspace.projects p
        LEFT JOIN workspace.project_revisions r
            ON r.project_id = p.id
           AND r.revision_number = p.current_revision
        WHERE p.legacy_source_path = %s
        FOR UPDATE OF p
    """, (str(path),)).fetchall()

    if len(existing) > 1:
        raise ProjectImportError(
            "Multiple projects reference this source"
        )

    if existing:
        current = existing[0]

        if current["game_id"] != game["id"]:
            raise ProjectImportError(
                "Existing project game mismatch"
            )

        if current["status"] != "active":
            raise ProjectImportError(
                "Existing project is archived"
            )

        if current["source_checksum"] == checksum:
            return {
                "status": "skipped",
                "project_id": current["id"],
                "name": document["name"],
                "game": game["code"],
                "revision": current["current_revision"],
                "plays": len(plays),
                "sha256": checksum,
            }

        # Never overwrite a project modified since import.
        raise ProjectImportError(
            "Existing source has changed; "
            "revision reconciliation required"
        )

    project_id = conn.execute("""
        INSERT INTO workspace.projects (
            game_id,
            name,
            legacy_source_path,
            metadata
        )
        VALUES (%s, %s, %s, %s)
        RETURNING id
    """, (
        game["id"],
        document["name"],
        str(path),
        Jsonb({
            "import_source": "legacy_json",
            "importer_version": 1,
        }),
    )).fetchone()["id"]

    revision_id = conn.execute("""
        INSERT INTO workspace.project_revisions (
            project_id,
            revision_number,
            schema_version,
            revision_reason,
            global_options,
            game_setup,
            mapping_approved,
            source_document,
            source_checksum
        )
        VALUES (
            %s, 1, %s, %s,
            %s, %s, %s, %s, %s
        )
        RETURNING id
    """, (
        project_id,
        document.get("schema_version", 1),
        "Initial legacy JSON import",
        Jsonb(document.get("global_options", {})),
        Jsonb(document.get("game_setup", {})),
        document.get("mapping_approved", False),
        Jsonb(document),
        checksum,
    )).fetchone()["id"]

    for play in plays:

        play_id = conn.execute("""
            INSERT INTO workspace.project_plays (
                revision_id,
                panel_index,
                selection_text,
                wager_amount,
                selection_mode,
                is_void,
                source_document
            )
            VALUES (
                %s, %s, %s, %s,
                %s, %s, %s
            )
            RETURNING id
        """, (
            revision_id,
            play["panel_index"],
            play["selection_text"],
            play["wager_amount"],
            play["selection_mode"],
            play["is_void"],
            Jsonb(play["source_document"]),
        )).fetchone()["id"]

        original = play["source_document"]

        # Preserve legacy options without claiming
        # official rule-version compatibility.
        for key in (
            "play_type",
            "draw",
            "fireball",
            "mode",
        ):
            if key not in original:
                continue

            conn.execute("""
                INSERT INTO workspace.play_options (
                    play_id,
                    option_code,
                    option_value
                )
                VALUES (%s, %s, %s)
            """, (
                play_id,
                key,
                Jsonb(original[key]),
            ))

    conn.execute("""
        UPDATE workspace.projects
        SET current_revision = 1,
            lock_version = lock_version + 1
        WHERE id = %s
    """, (project_id,))

    return {
        "status": "imported",
        "project_id": project_id,
        "revision_id": revision_id,
        "name": document["name"],
        "game": game["code"],
        "revision": 1,
        "plays": len(plays),
        "sha256": checksum,
    }
