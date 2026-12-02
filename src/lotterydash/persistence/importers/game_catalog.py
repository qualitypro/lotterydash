"""Idempotent registration of candidate lottery games."""

from __future__ import annotations

import re

from psycopg.types.json import Jsonb

from lotterydash.persistence import Database


JURISDICTION = {
    "code": "US-FL",
    "name": "Florida Lottery",
    "country_code": "US",
    "region_code": "FL",
    "timezone": "America/New_York",
    "website_url": "https://flalottery.com/",
}


GAMES = (
    (
        "pick2",
        "Pick 2",
        "ordered_digits",
        ("Pick 2", "Pick-2", "Cash 2", "cash2"),
    ),
    (
        "pick3",
        "Pick 3",
        "ordered_digits",
        ("Pick 3", "Pick-3", "Cash 3", "cash3", "cash-3"),
    ),
    (
        "pick4",
        "Pick 4",
        "ordered_digits",
        ("Pick 4", "Pick-4", "Cash 4", "cash4", "Play 4"),
    ),
    (
        "pick5",
        "Pick 5",
        "ordered_digits",
        ("Pick 5", "Pick-5"),
    ),
    (
        "fantasy5",
        "Fantasy 5",
        "number_draw",
        ("Fantasy 5", "Fantasy-5"),
    ),
    (
        "cash4life",
        "Cash4Life",
        "multiple_pools",
        ("Cash 4 Life", "Cash-4-Life"),
    ),
    (
        "florida-lotto",
        "Florida Lotto",
        "number_draw",
        ("Florida Lotto", "Lotto", "floridalotto"),
    ),
    (
        "powerball",
        "Powerball",
        "multiple_pools",
        ("Powerball", "Power Ball", "Power-Ball"),
    ),
    (
        "mega-millions",
        "Mega Millions",
        "multiple_pools",
        ("Mega Millions", "MegaMillions"),
    ),
    (
        "jackpot-triple-play",
        "Jackpot Triple Play",
        "multiple_selections",
        ("Jackpot Triple Play", "JackpotTriplePlay"),
    ),
    (
        "cash-pop",
        "Cash Pop",
        "single_number",
        ("Cash Pop", "CashPop"),
    ),
)


def normalize_game_key(value: str) -> str:
    return re.sub(
        r"[^a-z0-9]+",
        "",
        value.casefold(),
    )


def candidate_game_codes():
    result = {}

    for code, name, category, aliases in GAMES:
        for value in (code, name, *aliases):

            key = normalize_game_key(value)

            if key in result and result[key] != code:
                raise ValueError(
                    f"Ambiguous game identifier: {value}"
                )

            result[key] = code

    return result


def resolve_candidate(value: str):
    return candidate_game_codes().get(
        normalize_game_key(value)
    )


def populate_catalog(database=None):
    db = database or Database()

    stats = {
        "jurisdictions_created": 0,
        "games_created": 0,
        "aliases_created": 0,
        "existing_games": 0,
    }

    with db.transaction() as conn:

        identity = conn.execute("""
            SELECT
                current_database() AS database,
                current_user AS username
        """).fetchone()

        if (
            identity["database"] != "lotterydash"
            or identity["username"] != "lotterydash"
        ):
            raise RuntimeError(
                "Unexpected database identity"
            )

        conn.execute("""
            SELECT pg_advisory_xact_lock(763428120)
        """)

        jurisdiction = conn.execute("""
            INSERT INTO lottery.jurisdictions (
                code,
                name,
                country_code,
                region_code,
                timezone,
                website_url
            )
            VALUES (
                %(code)s,
                %(name)s,
                %(country_code)s,
                %(region_code)s,
                %(timezone)s,
                %(website_url)s
            )
            ON CONFLICT (code) DO NOTHING
            RETURNING id
        """, JURISDICTION).fetchone()

        if jurisdiction:
            stats["jurisdictions_created"] += 1

        jurisdiction = conn.execute("""
            SELECT id, country_code, region_code
            FROM lottery.jurisdictions
            WHERE code = %s
        """, (
            JURISDICTION["code"],
        )).fetchone()

        assert jurisdiction["country_code"] == "US"
        assert jurisdiction["region_code"] == "FL"

        jurisdiction_id = jurisdiction["id"]

        for code, name, category, aliases in GAMES:

            game = conn.execute("""
                INSERT INTO lottery.games (
                    jurisdiction_id,
                    code,
                    name,
                    timezone,
                    is_active,
                    metadata
                )
                VALUES (
                    %s, %s, %s, %s, FALSE, %s
                )
                ON CONFLICT (
                    jurisdiction_id, code
                ) DO NOTHING
                RETURNING id
            """, (
                jurisdiction_id,
                code,
                name,
                JURISDICTION["timezone"],
                Jsonb({
                    "category": category,
                    "catalog_source": "P08B",
                    "verification_status": "pending",
                    "official_rules_verified": False,
                }),
            )).fetchone()

            if game:
                stats["games_created"] += 1
            else:
                stats["existing_games"] += 1

            game = conn.execute("""
                SELECT id
                FROM lottery.games
                WHERE jurisdiction_id = %s
                  AND code = %s
            """, (
                jurisdiction_id, code
            )).fetchone()

            game_id = game["id"]

            for alias in sorted(set(aliases)):

                existing = conn.execute("""
                    SELECT game_id
                    FROM lottery.game_aliases
                    WHERE jurisdiction_id = %s
                      AND lower(btrim(alias)) =
                          lower(btrim(%s))
                """, (
                    jurisdiction_id, alias
                )).fetchone()

                if existing:

                    if existing["game_id"] != game_id:
                        raise RuntimeError(
                            f"Conflicting alias: {alias}"
                        )

                    continue

                conn.execute("""
                    INSERT INTO lottery.game_aliases (
                        game_id,
                        jurisdiction_id,
                        alias
                    )
                    VALUES (%s, %s, %s)
                """, (
                    game_id,
                    jurisdiction_id,
                    alias,
                ))

                stats["aliases_created"] += 1

    return stats
