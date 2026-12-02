-- LotteryDash universal lottery game catalog.

CREATE TABLE lottery.jurisdictions (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    code TEXT NOT NULL UNIQUE
        CHECK (btrim(code) <> ''),
    name TEXT NOT NULL
        CHECK (btrim(name) <> ''),
    country_code CHAR(2) NOT NULL
        CHECK (country_code ~ '^[A-Z]{2}$'),
    region_code TEXT,
    timezone TEXT NOT NULL,
    website_url TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE lottery.games (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    jurisdiction_id BIGINT NOT NULL
        REFERENCES lottery.jurisdictions(id),
    code TEXT NOT NULL
        CHECK (btrim(code) <> ''),
    name TEXT NOT NULL
        CHECK (btrim(name) <> ''),
    description TEXT,
    timezone TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (jurisdiction_id, code),
    UNIQUE (id, jurisdiction_id)
);

CREATE TABLE lottery.game_aliases (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    game_id BIGINT NOT NULL,
    jurisdiction_id BIGINT NOT NULL,
    alias TEXT NOT NULL
        CHECK (btrim(alias) <> ''),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (game_id, jurisdiction_id)
        REFERENCES lottery.games(id, jurisdiction_id)
        ON DELETE CASCADE
);

CREATE UNIQUE INDEX uq_game_alias
    ON lottery.game_aliases (
        jurisdiction_id,
        lower(btrim(alias))
    );

CREATE TABLE lottery.game_rule_versions (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    game_id BIGINT NOT NULL
        REFERENCES lottery.games(id),
    version_number INTEGER NOT NULL
        CHECK (version_number > 0),
    effective_from DATE NOT NULL,
    effective_until DATE,
    description TEXT,
    source_url TEXT,
    verified_at TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        effective_until IS NULL
        OR effective_until > effective_from
    ),
    UNIQUE (game_id, version_number),
    UNIQUE (id, game_id)
);

-- PostgreSQL 18 temporal uniqueness prevents
-- overlapping effective periods for the same game.

ALTER TABLE lottery.game_rule_versions
    ADD COLUMN effective_period DATERANGE
    GENERATED ALWAYS AS (
        daterange(
            effective_from,
            effective_until,
            '[)'
        )
    ) STORED;

CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE lottery.game_rule_versions
    ADD CONSTRAINT game_rules_no_overlap
    EXCLUDE USING gist (
        game_id WITH =,
        effective_period WITH &&
    );

CREATE TABLE lottery.number_pools (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    rule_version_id BIGINT NOT NULL
        REFERENCES lottery.game_rule_versions(id),
    code TEXT NOT NULL
        CHECK (btrim(code) <> ''),
    name TEXT NOT NULL,
    minimum_number SMALLINT NOT NULL,
    maximum_number SMALLINT NOT NULL,
    selection_count SMALLINT NOT NULL
        CHECK (selection_count > 0),
    allow_duplicates BOOLEAN NOT NULL DEFAULT FALSE,
    order_matters BOOLEAN NOT NULL DEFAULT FALSE,
    display_order SMALLINT NOT NULL DEFAULT 0
        CHECK (display_order >= 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    CHECK (minimum_number >= 0),
    CHECK (maximum_number >= minimum_number),
    CHECK (
        allow_duplicates
        OR selection_count <=
            maximum_number - minimum_number + 1
    ),
    UNIQUE (rule_version_id, code),
    UNIQUE (id, rule_version_id)
);

CREATE TABLE lottery.draw_sessions (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    rule_version_id BIGINT NOT NULL
        REFERENCES lottery.game_rule_versions(id),
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    scheduled_time TIME,
    sales_cutoff_time TIME,
    display_order SMALLINT NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    UNIQUE (rule_version_id, code),
    UNIQUE (id, rule_version_id)
);

CREATE TABLE lottery.play_types (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    rule_version_id BIGINT NOT NULL
        REFERENCES lottery.game_rule_versions(id),
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    display_order SMALLINT NOT NULL DEFAULT 0,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    UNIQUE (rule_version_id, code),
    UNIQUE (id, rule_version_id)
);

CREATE TABLE lottery.wager_options (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    rule_version_id BIGINT NOT NULL
        REFERENCES lottery.game_rule_versions(id),
    amount NUMERIC(12,2) NOT NULL
        CHECK (amount > 0),
    currency_code CHAR(3) NOT NULL DEFAULT 'USD'
        CHECK (currency_code ~ '^[A-Z]{3}$'),
    label TEXT,
    display_order SMALLINT NOT NULL DEFAULT 0,
    UNIQUE (rule_version_id, amount, currency_code),
    UNIQUE (id, rule_version_id)
);

CREATE TABLE lottery.game_options (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    rule_version_id BIGINT NOT NULL
        REFERENCES lottery.game_rule_versions(id),
    code TEXT NOT NULL,
    name TEXT NOT NULL,
    value_type TEXT NOT NULL
        CHECK (
            value_type IN (
                'boolean',
                'integer',
                'decimal',
                'string',
                'enum',
                'object',
                'array'
            )
        ),
    default_value JSONB,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    is_required BOOLEAN NOT NULL DEFAULT FALSE,
    display_order SMALLINT NOT NULL DEFAULT 0,
    UNIQUE (rule_version_id, code),
    UNIQUE (id, rule_version_id)
);

CREATE INDEX idx_games_active
    ON lottery.games (jurisdiction_id, name)
    WHERE is_active;

CREATE INDEX idx_game_aliases_game
    ON lottery.game_aliases (game_id);

CREATE INDEX idx_game_rules_effective
    ON lottery.game_rule_versions (
        game_id,
        effective_from DESC
    );

CREATE FUNCTION lottery.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = clock_timestamp();
    RETURN NEW;
END;
$$;

CREATE TRIGGER jurisdictions_updated_at
    BEFORE UPDATE ON lottery.jurisdictions
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE TRIGGER games_updated_at
    BEFORE UPDATE ON lottery.games
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE VIEW lottery.current_game_rules AS
SELECT
    g.id AS game_id,
    g.code AS game_code,
    g.name AS game_name,
    g.jurisdiction_id,
    r.id AS rule_version_id,
    r.version_number,
    r.effective_from,
    r.effective_until,
    r.verified_at
FROM lottery.games g
JOIN lottery.game_rule_versions r
    ON r.game_id = g.id
WHERE g.is_active
  AND r.effective_period @>
      (now() AT TIME ZONE g.timezone)::date;

COMMENT ON TABLE lottery.game_rule_versions IS
    'Versioned rules with exclusive effective end dates';

COMMENT ON TABLE lottery.number_pools IS
    'Ordered or unordered number selection constraints';

COMMENT ON TABLE lottery.game_options IS
    'Extensible game-specific option definitions';
