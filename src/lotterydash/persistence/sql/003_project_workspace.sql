-- LotteryDash project workspace persistence.

CREATE TABLE workspace.projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    game_id BIGINT
        REFERENCES lottery.games(id),
    name TEXT NOT NULL
        CHECK (btrim(name) <> ''),
    description TEXT,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    current_revision INTEGER
        CHECK (current_revision > 0),
    lock_version BIGINT NOT NULL DEFAULT 0
        CHECK (lock_version >= 0),
    legacy_source_path TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at TIMESTAMPTZ,
    CHECK (
        (status = 'archived' AND archived_at IS NOT NULL)
        OR
        (status = 'active' AND archived_at IS NULL)
    )
);

CREATE TABLE workspace.project_revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL
        REFERENCES workspace.projects(id),
    revision_number INTEGER NOT NULL
        CHECK (revision_number > 0),
    rule_version_id BIGINT
        REFERENCES lottery.game_rule_versions(id),
    schema_version INTEGER NOT NULL DEFAULT 1
        CHECK (schema_version > 0),
    revision_reason TEXT,
    global_options JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(global_options) = 'object'),
    game_setup JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(game_setup) = 'object'),
    mapping_approved BOOLEAN NOT NULL DEFAULT FALSE,
    source_document JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(source_document) = 'object'),
    source_checksum CHAR(64)
        CHECK (source_checksum ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (project_id, revision_number),
    UNIQUE (id, rule_version_id)
);

ALTER TABLE workspace.projects
    ADD CONSTRAINT projects_current_revision_fk
    FOREIGN KEY (id, current_revision)
    REFERENCES workspace.project_revisions (
        project_id,
        revision_number
    )
    DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE workspace.project_plays (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    revision_id UUID NOT NULL
        REFERENCES workspace.project_revisions(id),
    panel_index INTEGER NOT NULL
        CHECK (panel_index >= 0),
    rule_version_id BIGINT,
    play_type_id BIGINT,
    draw_session_id BIGINT,
    selection_text TEXT,
    wager_amount NUMERIC(12,2)
        CHECK (wager_amount >= 0),
    currency_code CHAR(3) NOT NULL DEFAULT 'USD'
        CHECK (currency_code ~ '^[A-Z]{3}$'),
    selection_mode TEXT NOT NULL DEFAULT 'manual'
        CHECK (
            selection_mode IN (
                'manual',
                'quick_pick',
                'empty'
            )
        ),
    is_void BOOLEAN NOT NULL DEFAULT FALSE,
    source_document JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(source_document) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (revision_id, rule_version_id)
        REFERENCES workspace.project_revisions (
            id, rule_version_id
        ),
    FOREIGN KEY (play_type_id, rule_version_id)
        REFERENCES lottery.play_types (
            id, rule_version_id
        ),
    FOREIGN KEY (draw_session_id, rule_version_id)
        REFERENCES lottery.draw_sessions (
            id, rule_version_id
        ),
    CHECK (
        rule_version_id IS NOT NULL
        OR (
            play_type_id IS NULL
            AND draw_session_id IS NULL
        )
    ),
    UNIQUE (revision_id, panel_index),
    UNIQUE (id, rule_version_id)
);

CREATE TABLE workspace.play_numbers (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    play_id UUID NOT NULL,
    rule_version_id BIGINT NOT NULL,
    number_pool_id BIGINT NOT NULL,
    position SMALLINT NOT NULL
        CHECK (position > 0),
    number_value SMALLINT NOT NULL
        CHECK (number_value >= 0),
    FOREIGN KEY (play_id, rule_version_id)
        REFERENCES workspace.project_plays (
            id, rule_version_id
        ),
    FOREIGN KEY (number_pool_id, rule_version_id)
        REFERENCES lottery.number_pools (
            id, rule_version_id
        ),
    UNIQUE (play_id, number_pool_id, position)
);

CREATE TABLE workspace.play_options (
    id BIGINT GENERATED ALWAYS AS IDENTITY
        PRIMARY KEY,
    play_id UUID NOT NULL
        REFERENCES workspace.project_plays(id),
    option_code TEXT NOT NULL
        CHECK (btrim(option_code) <> ''),
    option_value JSONB NOT NULL,
    UNIQUE (play_id, option_code)
);

CREATE TABLE workspace.project_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    revision_id UUID NOT NULL
        REFERENCES workspace.project_revisions(id),
    asset_type TEXT NOT NULL
        CHECK (btrim(asset_type) <> ''),
    filename TEXT NOT NULL
        CHECK (btrim(filename) <> ''),
    media_type TEXT,
    storage_uri TEXT,
    content BYTEA,
    checksum CHAR(64)
        CHECK (checksum ~ '^[0-9a-f]{64}$'),
    size_bytes BIGINT
        CHECK (size_bytes >= 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        storage_uri IS NOT NULL
        OR content IS NOT NULL
    ),
    CHECK (
        content IS NULL
        OR size_bytes IS NULL
        OR size_bytes = octet_length(content)
    )
);

CREATE TABLE workspace.drafts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL
        REFERENCES workspace.projects(id),
    draft_key TEXT NOT NULL DEFAULT 'autosave',
    base_revision INTEGER,
    draft_document JSONB NOT NULL
        CHECK (jsonb_typeof(draft_document) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (project_id, base_revision)
        REFERENCES workspace.project_revisions (
            project_id,
            revision_number
        ),
    UNIQUE (project_id, draft_key)
);

CREATE INDEX idx_projects_active
    ON workspace.projects (updated_at DESC)
    WHERE status = 'active';

CREATE INDEX idx_projects_game
    ON workspace.projects (game_id);

CREATE INDEX idx_project_assets_revision
    ON workspace.project_assets (revision_id);

CREATE TRIGGER projects_updated_at
    BEFORE UPDATE ON workspace.projects
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

CREATE TRIGGER drafts_updated_at
    BEFORE UPDATE ON workspace.drafts
    FOR EACH ROW
    EXECUTE FUNCTION lottery.set_updated_at();

-- Ensure each revision uses rules belonging to its game.

CREATE FUNCTION workspace.validate_revision_game()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    project_game BIGINT;
    rule_game BIGINT;
BEGIN
    IF NEW.rule_version_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT game_id INTO project_game
    FROM workspace.projects
    WHERE id = NEW.project_id;

    SELECT game_id INTO rule_game
    FROM lottery.game_rule_versions
    WHERE id = NEW.rule_version_id;

    IF project_game IS DISTINCT FROM rule_game THEN
        RAISE EXCEPTION
            'Project and rule version game mismatch'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_revision_game
    BEFORE INSERT OR UPDATE
    ON workspace.project_revisions
    FOR EACH ROW
    EXECUTE FUNCTION workspace.validate_revision_game();

-- Ensure panel rules match the parent revision,
-- including unresolved legacy projects.

CREATE FUNCTION workspace.validate_play_rule()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    parent_rule BIGINT;
BEGIN
    SELECT rule_version_id INTO parent_rule
    FROM workspace.project_revisions
    WHERE id = NEW.revision_id;

    IF NEW.rule_version_id IS DISTINCT FROM parent_rule THEN
        RAISE EXCEPTION
            'Play and revision rule mismatch'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_play_rule
    BEFORE INSERT OR UPDATE
    ON workspace.project_plays
    FOR EACH ROW
    EXECUTE FUNCTION workspace.validate_play_rule();

-- Validate individual number selections.

CREATE FUNCTION workspace.validate_play_number()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    pool lottery.number_pools%ROWTYPE;
BEGIN
    -- Serialize number changes for this play.
    PERFORM id
    FROM workspace.project_plays
    WHERE id = NEW.play_id
    FOR UPDATE;

    SELECT * INTO STRICT pool
    FROM lottery.number_pools
    WHERE id = NEW.number_pool_id;

    IF NEW.number_value < pool.minimum_number
       OR NEW.number_value > pool.maximum_number THEN
        RAISE EXCEPTION 'Number outside permitted range'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.position > pool.selection_count THEN
        RAISE EXCEPTION 'Invalid selection position'
            USING ERRCODE = '23514';
    END IF;

    IF NOT pool.allow_duplicates AND EXISTS (
        SELECT 1
        FROM workspace.play_numbers
        WHERE play_id = NEW.play_id
          AND number_pool_id = NEW.number_pool_id
          AND number_value = NEW.number_value
          AND id IS DISTINCT FROM NEW.id
    ) THEN
        RAISE EXCEPTION 'Duplicate number not permitted'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_play_number
    BEFORE INSERT OR UPDATE
    ON workspace.play_numbers
    FOR EACH ROW
    EXECUTE FUNCTION workspace.validate_play_number();

CREATE VIEW workspace.current_projects AS
SELECT
    p.id,
    p.name,
    p.game_id,
    p.status,
    p.lock_version,
    p.current_revision,
    r.id AS revision_id,
    r.rule_version_id,
    r.mapping_approved,
    p.created_at,
    p.updated_at
FROM workspace.projects p
LEFT JOIN workspace.project_revisions r
    ON r.project_id = p.id
    AND r.revision_number = p.current_revision
WHERE p.status = 'active';

COMMENT ON TABLE workspace.project_revisions IS
    'Versioned project snapshots; append-only repository policy';

COMMENT ON TABLE workspace.project_plays IS
    'Panel selections, including empty and voided panels';

COMMENT ON TABLE workspace.drafts IS
    'Recoverable unsaved project documents';
