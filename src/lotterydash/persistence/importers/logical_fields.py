"""Interpret legacy Pick 3 playslip field keys."""

from collections import Counter
import re

from psycopg.types.json import Jsonb

from lotterydash.persistence.importers.template_importer import (
    require,
)


PLAY_TYPES = {
    "str": "straight",
    "box": "box",
    "str-box": "straight_box",
    "combo": "combo",
    "front-pair": "front_pair",
    "back-pair": "back_pair",
}

WAGERS = {
    "half-dollar": "0.50",
    "1-dollar": "1.00",
}

DRAW_SESSIONS = {
    "mid": ["midday"],
    "eve": ["evening"],
    "both": ["midday", "evening"],
}

GLOBAL_QUICK_PICKS = {
    "5-dollar": "5.00",
    "10-dollar": "10.00",
}

EXPECTED_COUNTS = {
    "digit": 180,
    "play_type": 36,
    "draw_sessions": 18,
    "advance_days": 13,
    "wager_amount": 12,
    "quick_pick": 6,
    "void": 6,
    "quick_pick_amount": 2,
    "fireball": 1,
}


def interpret_field(key):

    parts = key.split(".")

    require(
        len(parts) >= 2 and all(parts),
        f"Malformed field key: {key}",
    )

    prefix = parts[0]

    def result(logical_key, value, position=None):

        return {
            "logical_key": logical_key,
            "logical_value": value,
            "selection_position": position,
            "scope": (
                "slip" if prefix == "global"
                else "panel"
            ),
            "panel_index": (
                None if prefix == "global"
                else ord(prefix) - ord("a")
            ),
        }

    if prefix == "global":

        if parts == ["global", "fireball"]:
            return result("fireball", True)

        if len(parts) == 3:

            category, value = parts[1:]

            if category == "days":

                require(
                    value in {str(n) for n in range(2, 15)},
                    f"Invalid advance days: {key}",
                )

                return result(
                    "advance_days",
                    int(value),
                )

            if category == "quick-picks":

                require(
                    value in GLOBAL_QUICK_PICKS,
                    f"Unknown global Quick Pick: {key}",
                )

                return result(
                    "quick_pick_amount",
                    {
                        "amount": GLOBAL_QUICK_PICKS[value],
                        "currency": "USD",
                    },
                )

        raise ValueError(f"Unknown global field: {key}")

    require(
        prefix in {"a", "b", "c", "d", "e"},
        f"Invalid panel prefix: {key}",
    )

    if len(parts) == 4:

        category, column, digit = parts[1:]

        require(
            category == "num"
            and re.fullmatch(r"col[123]", column)
            and re.fullmatch(r"[0-9]", digit),
            f"Invalid digit field: {key}",
        )

        return result(
            "digit",
            int(digit),
            int(column[-1]),
        )

    require(
        len(parts) == 3,
        f"Invalid panel field: {key}",
    )

    category, value = parts[1:]

    if category == "num":

        if value == "QP":
            return result("quick_pick", True)

        if value == "VOID":
            return result("void", True)

    if category == "type":

        require(
            value in PLAY_TYPES,
            f"Unknown play type: {key}",
        )

        return result(
            "play_type",
            PLAY_TYPES[value],
        )

    if category == "amount":

        require(
            value in WAGERS,
            f"Unknown wager amount: {key}",
        )

        return result(
            "wager_amount",
            {
                "amount": WAGERS[value],
                "currency": "USD",
            },
        )

    if category == "draw-time":

        require(
            value in DRAW_SESSIONS,
            f"Unknown draw session: {key}",
        )

        return result(
            "draw_sessions",
            DRAW_SESSIONS[value],
        )

    raise ValueError(f"Unrecognized field: {key}")


def get_rule_context(conn, revision_id):

    rows = conn.execute("""
        SELECT
            r.id AS rule_version_id,
            p.id AS number_pool_id,
            p.minimum_number,
            p.maximum_number,
            p.selection_count,
            p.allow_duplicates,
            p.order_matters
        FROM playslip.mapping_revisions m
        JOIN playslip.template_versions v
            ON v.id = m.template_version_id
        JOIN playslip.templates t
            ON t.id = v.template_id
        JOIN lottery.games g
            ON g.id = t.game_id
        JOIN lottery.jurisdictions j
            ON j.id = g.jurisdiction_id
        JOIN lottery.game_rule_versions r
            ON r.game_id = g.id
        JOIN lottery.number_pools p
            ON p.rule_version_id = r.id
        WHERE m.id = %s
          AND j.code = 'US-FL'
          AND g.code = 'pick3'
          AND r.version_number = 1
          AND p.code = 'digits'
    """, (revision_id,)).fetchall()

    require(
        len(rows) == 1,
        "Expected exactly one Pick 3 number pool",
    )

    context = rows[0]

    require(
        context["minimum_number"] == 0
        and context["maximum_number"] == 9
        and context["selection_count"] == 3
        and context["allow_duplicates"]
        and context["order_matters"],
        "Unexpected Pick 3 number pool definition",
    )

    rule_id = context["rule_version_id"]

    for table, expected in (
        ("play_types", set(PLAY_TYPES.values())),
        ("draw_sessions", {"midday", "evening"}),
        (
            "game_options",
            {"fireball", "quick_pick", "advance_play"},
        ),
    ):

        codes = {
            row["code"]
            for row in conn.execute(
                f"""
                SELECT code
                FROM lottery.{table}
                WHERE rule_version_id = %s
                """,
                (rule_id,),
            ).fetchall()
        }

        require(
            expected <= codes,
            f"Missing catalog codes in {table}",
        )

    amounts = {
        str(row["amount"])
        for row in conn.execute("""
            SELECT amount
            FROM lottery.wager_options
            WHERE rule_version_id = %s
              AND currency_code = 'USD'
        """, (rule_id,)).fetchall()
    }

    require(
        set(WAGERS.values()) <= amounts,
        "Missing catalog wager options",
    )

    return context


def persist_logical_fields(conn, revision_id):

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

    context = get_rule_context(conn, revision_id)

    fields = conn.execute("""
        SELECT
            f.id,
            f.field_key,
            p.panel_index
        FROM playslip.fields f
        LEFT JOIN playslip.panels p
            ON p.id = f.panel_id
        WHERE f.mapping_revision_id = %s
    """, (revision_id,)).fetchall()

    require(bool(fields), "Mapping has no fields")

    interpreted = []

    # Validate every field before inserting anything.
    for field in fields:

        logical = interpret_field(field["field_key"])

        require(
            field["panel_index"] == logical["panel_index"],
            f"Panel association mismatch: {field['field_key']}",
        )

        interpreted.append((field, logical))

    distribution = Counter()
    inserted = 0
    skipped = 0

    for field, logical in interpreted:

        key = logical["logical_key"]
        value = logical["logical_value"]
        position = logical["selection_position"]

        pool_id = (
            context["number_pool_id"]
            if key == "digit"
            else None
        )

        metadata = {
            "source_field_key": field["field_key"],
            "scope": logical["scope"],
            "panel_index": logical["panel_index"],
            "interpreter_version": 1,
            "catalog_rule_version_id":
                context["rule_version_id"],
            "historical_rule_compatibility_verified": False,
        }

        existing = conn.execute("""
            SELECT *
            FROM playslip.field_mappings
            WHERE field_id = %s
        """, (field["id"],)).fetchall()

        require(
            len(existing) <= 1,
            f"Unexpected multiple mappings: {field['field_key']}",
        )

        if not existing:

            conn.execute("""
                INSERT INTO playslip.field_mappings (
                    field_id,
                    logical_key,
                    logical_value,
                    number_pool_id,
                    selection_position,
                    metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (
                field["id"],
                key,
                Jsonb(value),
                pool_id,
                position,
                Jsonb(metadata),
            ))

            inserted += 1

        else:

            skipped += 1

        stored = conn.execute("""
            SELECT *
            FROM playslip.field_mappings
            WHERE field_id = %s
        """, (field["id"],)).fetchall()

        require(
            len(stored) == 1,
            "Expected exactly one logical mapping",
        )

        row = stored[0]

        require(
            row["logical_key"] == key
            and row["logical_value"] == value
            and row["number_pool_id"] == pool_id
            and row["selection_position"] == position
            and row["metadata"] == metadata,
            f"Logical reconciliation failed: {field['field_key']}",
        )

        distribution[key] += 1

    return {
        "inserted": inserted,
        "skipped": skipped,
        "fields": len(fields),
        "distribution": dict(distribution),
    }
