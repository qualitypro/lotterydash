"""Source-backed baseline lottery game definitions."""

from datetime import date
from decimal import Decimal

from psycopg.types.json import Jsonb

from lotterydash.persistence import Database


BASELINE_DATE = date(2026, 11, 23)

RULES = {
    "pick3": {
        "source": (
            "https://floridalottery.com/"
            "games/draw-games/pick-3"
        ),
        "pools": [
            ("digits", "Primary digits", 0, 9, 3, True, True),
        ],
        "sessions": [
            ("midday", "Midday", "13:30", "13:19"),
            ("evening", "Evening", "21:45", "21:34"),
        ],
        "play_types": [
            ("straight", "Straight", {
                "positions": [1, 2, 3],
                "match_order": True,
            }),
            ("box", "Box", {
                "positions": [1, 2, 3],
                "match_order": False,
                "distinct_digits_minimum": 2,
            }),
            ("straight_box", "Straight/Box", {
                "fixed_total_wager": "1.00",
                "distinct_digits_minimum": 2,
            }),
            ("combo", "Combo", {
                "pricing": "per_unique_permutation",
                "distinct_digits_minimum": 2,
                "unit_wagers": ["0.50", "1.00"],
            }),
            ("front_pair", "Front Pair", {
                "positions": [1, 2],
            }),
            ("back_pair", "Back Pair", {
                "positions": [2, 3],
            }),
        ],
        "wagers": ["0.50", "1.00"],
        "options": [
            ("fireball", "Fireball", "boolean", False, {
                "scope": "ticket",
                "price_multiplier": 2,
            }),
            ("quick_pick", "Quick Pick", "boolean", False, {
                "scope": "play",
                "partial_selection_supported": True,
            }),
            ("advance_play", "Advance Play", "integer", 1, {
                "minimum": 1,
                "maximum_requires_verification": True,
            }),
        ],
        "metadata": {
            "drawing_weekdays": [1, 2, 3, 4, 5, 6, 7],
            "selection_model": "ordered_digits",
            "draw_both_supported": True,
        },
    },
    "powerball": {
        "source": (
            "https://floridalottery.com/"
            "games/draw-games/powerball"
        ),
        "pools": [
            ("white", "White balls", 1, 69, 5, False, False),
            ("powerball", "Powerball", 1, 26, 1, False, False),
        ],
        "sessions": [
            ("evening", "Evening", "22:59", "22:00"),
        ],
        "play_types": [
            ("standard", "Standard", {
                "match_order": False,
                "required_pools": ["white", "powerball"],
            }),
        ],
        "wagers": ["2.00"],
        "options": [
            ("power_play", "Power Play", "boolean", False, {
                "scope": "ticket",
                "additional_cost": "1.00",
            }),
            ("double_play", "Double Play", "boolean", False, {
                "additional_cost": "1.00",
            }),
            ("quick_pick", "Quick Pick", "boolean", False, {
                "scope": "pool",
            }),
            ("advance_play", "Advance Play", "integer", 1, {
                "minimum": 1,
                "maximum": 52,
            }),
        ],
        "metadata": {
            "drawing_weekdays": [1, 3, 6],
            "selection_model": "multiple_pools",
        },
    },
}


def populate_rules(database=None):
    db = database or Database()
    stats = {"created": 0, "existing": 0}

    with db.transaction() as conn:

        identity = conn.execute("""
            SELECT current_database() AS db,
                   current_user AS username
        """).fetchone()

        assert identity["db"] == "lotterydash"
        assert identity["username"] == "lotterydash"

        conn.execute("""
            SELECT pg_advisory_xact_lock(763428120)
        """)

        for code, spec in RULES.items():

            game = conn.execute("""
                SELECT g.id
                FROM lottery.games g
                JOIN lottery.jurisdictions j
                    ON j.id = g.jurisdiction_id
                WHERE j.code = 'US-FL'
                  AND g.code = %s
                FOR UPDATE OF g
            """, (code,)).fetchone()

            assert game, f"Missing game: {code}"

            existing = conn.execute("""
                SELECT id, metadata, effective_from,
                       source_url
                FROM lottery.game_rule_versions
                WHERE game_id = %s
                  AND version_number = 1
            """, (game["id"],)).fetchone()

            if existing:
                assert existing["metadata"].get(
                    "catalog_source"
                ) == "P08B.1", (
                    f"Existing independent rule: {code}"
                )

                assert existing["effective_from"] == BASELINE_DATE
                assert existing["source_url"] == spec["source"]

                stats["existing"] += 1
                continue

            metadata = {
                **spec["metadata"],
                "catalog_source": "P08B.1",
                "date_basis": "observed_baseline",
                "historical_effective_date_verified": False,
                "validation_complete": False,
            }

            rule = conn.execute("""
                INSERT INTO lottery.game_rule_versions (
                    game_id,
                    version_number,
                    effective_from,
                    description,
                    source_url,
                    verified_at,
                    metadata
                )
                VALUES (
                    %s, 1, %s,
                    'Source-backed application baseline',
                    %s, now(), %s
                )
                RETURNING id
            """, (
                game["id"],
                BASELINE_DATE,
                spec["source"],
                Jsonb(metadata),
            )).fetchone()["id"]

            for index, pool in enumerate(spec["pools"]):
                conn.execute("""
                    INSERT INTO lottery.number_pools (
                        rule_version_id,
                        code, name,
                        minimum_number,
                        maximum_number,
                        selection_count,
                        allow_duplicates,
                        order_matters,
                        display_order
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                """, (rule, *pool, index))

            for index, session in enumerate(spec["sessions"]):
                conn.execute("""
                    INSERT INTO lottery.draw_sessions (
                        rule_version_id,
                        code, name,
                        scheduled_time,
                        sales_cutoff_time,
                        display_order
                    )
                    VALUES (
                        %s, %s, %s,
                        %s::time, %s::time, %s
                    )
                """, (rule, *session, index))

            for index, play in enumerate(spec["play_types"]):
                key, name, config = play

                conn.execute("""
                    INSERT INTO lottery.play_types (
                        rule_version_id,
                        code, name,
                        configuration,
                        display_order
                    )
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    rule, key, name,
                    Jsonb(config), index,
                ))

            for index, wager in enumerate(spec["wagers"]):
                conn.execute("""
                    INSERT INTO lottery.wager_options (
                        rule_version_id,
                        amount,
                        display_order
                    )
                    VALUES (%s, %s, %s)
                """, (
                    rule, Decimal(wager), index,
                ))

            for index, option in enumerate(spec["options"]):
                key, name, kind, default, config = option

                conn.execute("""
                    INSERT INTO lottery.game_options (
                        rule_version_id,
                        code, name,
                        value_type,
                        default_value,
                        configuration,
                        display_order
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s, %s
                    )
                """, (
                    rule, key, name, kind,
                    Jsonb(default),
                    Jsonb(config),
                    index,
                ))

            conn.execute("""
                UPDATE lottery.games
                SET metadata = metadata || %s
                WHERE id = %s
            """, (
                Jsonb({
                    "verification_status": "core_baseline",
                    "core_rules_verified": True,
                    "official_rules_verified": False,
                }),
                game["id"],
            ))

            stats["created"] += 1

    return stats
