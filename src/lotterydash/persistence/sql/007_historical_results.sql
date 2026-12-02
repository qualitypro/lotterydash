-- LotteryDash historical results foundation.
-- Candidate migration: disposable acceptance required.

CREATE TABLE ingestion.data_sources (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code TEXT NOT NULL UNIQUE CHECK (btrim(code) <> ''),
    name TEXT NOT NULL CHECK (btrim(name) <> ''),
    source_type TEXT NOT NULL CHECK (
        source_type IN ('official_archive', 'rest_api', 'manual')
    ),
    website_url TEXT,
    attribution TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(configuration) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ingestion.game_data_sources (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    game_id BIGINT NOT NULL REFERENCES lottery.games(id),
    source_id BIGINT NOT NULL
        REFERENCES ingestion.data_sources(id),
    external_game_code TEXT NOT NULL
        CHECK (btrim(external_game_code) <> ''),
    endpoint_url TEXT,
    is_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    capabilities JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(capabilities) = 'object'),
    UNIQUE (game_id, source_id),
    UNIQUE (source_id, external_game_code),
    UNIQUE (id, game_id)
);

CREATE TABLE ingestion.import_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    game_data_source_id BIGINT NOT NULL,
    game_id BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN (
            'pending', 'running', 'completed',
            'failed', 'cancelled'
        )
    ),
    requested_from DATE,
    requested_until DATE,
    artifact_sha256 CHAR(64)
        CHECK (artifact_sha256 ~ '^[0-9a-f]{64}$'),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    FOREIGN KEY (game_data_source_id, game_id)
        REFERENCES ingestion.game_data_sources(id, game_id),
    CHECK (
        requested_until IS NULL OR requested_from IS NULL
        OR requested_until >= requested_from
    ),
    CHECK (
        completed_at IS NULL OR completed_at >= created_at
    ),
    UNIQUE (id, game_data_source_id, game_id)
);

CREATE TABLE lottery.draws (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    game_id BIGINT NOT NULL REFERENCES lottery.games(id),
    draw_date DATE NOT NULL,
    draw_period TEXT NOT NULL CHECK (btrim(draw_period) <> ''),
    period_order SMALLINT NOT NULL CHECK (period_order >= 0),
    timezone TEXT NOT NULL CHECK (btrim(timezone) <> ''),
    drawn_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (game_id, draw_date, draw_period),
    UNIQUE (game_id, draw_date, period_order),
    UNIQUE (id, game_id)
);

CREATE TABLE lottery.draw_revisions (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    draw_id BIGINT NOT NULL,
    game_id BIGINT NOT NULL,
    revision_number INTEGER NOT NULL CHECK (revision_number > 0),
    rule_version_id BIGINT,
    draw_session_id BIGINT,
    verification_status TEXT NOT NULL CHECK (
        verification_status IN (
            'unverified', 'official', 'reconciled', 'disputed'
        )
    ),
    bonus_status TEXT NOT NULL DEFAULT 'unknown' CHECK (
        bonus_status IN (
            'unknown', 'not_applicable',
            'official', 'reconciled'
        )
    ),
    result_checksum CHAR(64) NOT NULL
        CHECK (result_checksum ~ '^[0-9a-f]{64}$'),
    revision_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (draw_id, game_id)
        REFERENCES lottery.draws(id, game_id),
    FOREIGN KEY (rule_version_id, game_id)
        REFERENCES lottery.game_rule_versions(id, game_id),
    FOREIGN KEY (draw_session_id, rule_version_id)
        REFERENCES lottery.draw_sessions(id, rule_version_id),
    CHECK (
        draw_session_id IS NULL OR rule_version_id IS NOT NULL
    ),
    UNIQUE (draw_id, revision_number),
    UNIQUE (id, draw_id, game_id)
);

CREATE TABLE lottery.draw_numbers (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id BIGINT NOT NULL
        REFERENCES lottery.draw_revisions(id),
    pool_code TEXT NOT NULL CHECK (btrim(pool_code) <> ''),
    number_role TEXT NOT NULL CHECK (
        number_role IN ('main', 'bonus')
    ),
    position SMALLINT NOT NULL CHECK (position > 0),
    number_value SMALLINT NOT NULL CHECK (number_value >= 0),
    UNIQUE (revision_id, pool_code, position)
);

CREATE TABLE ingestion.draw_source_records (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id UUID NOT NULL,
    game_data_source_id BIGINT NOT NULL,
    game_id BIGINT NOT NULL,
    draw_id BIGINT NOT NULL,
    revision_id BIGINT,
    external_draw_id TEXT NOT NULL
        CHECK (btrim(external_draw_id) <> ''),
    payload JSONB NOT NULL
        CHECK (jsonb_typeof(payload) = 'object'),
    payload_checksum CHAR(64) NOT NULL
        CHECK (payload_checksum ~ '^[0-9a-f]{64}$'),
    comparison_status TEXT NOT NULL CHECK (
        comparison_status IN (
            'unverified', 'matched', 'conflicting',
            'official', 'partial'
        )
    ),
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (batch_id, game_data_source_id, game_id)
        REFERENCES ingestion.import_batches(
            id, game_data_source_id, game_id
        ),
    FOREIGN KEY (draw_id, game_id)
        REFERENCES lottery.draws(id, game_id),
    FOREIGN KEY (revision_id, draw_id, game_id)
        REFERENCES lottery.draw_revisions(id, draw_id, game_id),
    UNIQUE (batch_id, external_draw_id)
);

CREATE TABLE ingestion.import_errors (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id UUID NOT NULL REFERENCES ingestion.import_batches(id),
    external_draw_id TEXT,
    error_code TEXT NOT NULL CHECK (btrim(error_code) <> ''),
    message TEXT NOT NULL,
    payload JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_draws_chronological
    ON lottery.draws(game_id, draw_date DESC, period_order DESC);

CREATE INDEX idx_draw_numbers_value
    ON lottery.draw_numbers(pool_code, number_value, revision_id);

CREATE INDEX idx_source_records_draw
    ON ingestion.draw_source_records(draw_id);

CREATE INDEX idx_source_records_provider
    ON ingestion.draw_source_records(
        game_data_source_id, external_draw_id
    );

CREATE INDEX idx_import_batches_source
    ON ingestion.import_batches(
        game_data_source_id, created_at DESC
    );

CREATE INDEX idx_import_errors_batch
    ON ingestion.import_errors(batch_id);

CREATE FUNCTION lottery.validate_draw_revision_rule()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    drawing_date DATE;
    rule_period DATERANGE;
    drawing_period TEXT;
    session_code TEXT;
BEGIN
    IF NEW.rule_version_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT draw_date, draw_period
      INTO STRICT drawing_date, drawing_period
      FROM lottery.draws
     WHERE id = NEW.draw_id;

    SELECT effective_period INTO STRICT rule_period
      FROM lottery.game_rule_versions
     WHERE id = NEW.rule_version_id;

    IF NOT (rule_period @> drawing_date) THEN
        RAISE EXCEPTION 'Rule not effective on drawing date'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.draw_session_id IS NOT NULL THEN
        SELECT code INTO STRICT session_code
          FROM lottery.draw_sessions
         WHERE id = NEW.draw_session_id;

        IF session_code IS DISTINCT FROM drawing_period THEN
            RAISE EXCEPTION 'Drawing session mismatch'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER validate_draw_revision_rule
    BEFORE INSERT OR UPDATE ON lottery.draw_revisions
    FOR EACH ROW
    EXECUTE FUNCTION lottery.validate_draw_revision_rule();

CREATE VIEW lottery.current_draw_results AS
SELECT
    d.id AS draw_id,
    d.game_id,
    d.draw_date,
    d.draw_period,
    d.period_order,
    d.timezone,
    r.id AS revision_id,
    r.revision_number,
    r.rule_version_id,
    r.verification_status,
    r.bonus_status,
    r.result_checksum
FROM lottery.draws d
JOIN LATERAL (
    SELECT *
      FROM lottery.draw_revisions
     WHERE draw_id = d.id
     ORDER BY revision_number DESC
     LIMIT 1
) r ON TRUE;

COMMENT ON TABLE lottery.draws IS
    'Stable drawing identities independent of rule versions';

COMMENT ON TABLE lottery.draw_revisions IS
    'Versioned result snapshots; unresolved historical rules allowed';

COMMENT ON TABLE lottery.draw_numbers IS
    'Ordered main and bonus values grouped by logical pool';

COMMENT ON TABLE ingestion.draw_source_records IS
    'Provider-specific observations with acquisition provenance';

COMMENT ON VIEW lottery.current_draw_results IS
    'Latest revision including disputed results; consumers must check status';


-- Candidate extension to migration 007.
-- Not authorized for production deployment.
-- Requires a fresh, empty historical results schema.

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM lottery.draw_revisions) THEN
        RAISE EXCEPTION
            'Publication candidate requires empty historical schema';
    END IF;
END;
$$;

ALTER TABLE lottery.draw_revisions
    ADD COLUMN publication_status TEXT
        NOT NULL DEFAULT 'draft'
        CHECK (publication_status IN ('draft', 'published')),
    ADD COLUMN published_at TIMESTAMPTZ,
    ADD CONSTRAINT draw_revision_publication_consistency
        CHECK (
            (publication_status = 'draft'
                AND published_at IS NULL)
            OR
            (publication_status = 'published'
                AND published_at IS NOT NULL)
        );

-- Explicit, configurable pool roles.
-- Stored in existing number pool metadata.
-- No Pick 3 or FIREBALL-specific branching.

CREATE FUNCTION lottery.validate_result_content(
    target_revision BIGINT
)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    result_row lottery.draw_revisions%ROWTYPE;
    pool_row RECORD;
    actual_count BIGINT;
    distinct_count BIGINT;
    minimum_position INTEGER;
    maximum_position INTEGER;
    configured_role TEXT;
BEGIN
    SELECT *
      INTO STRICT result_row
      FROM lottery.draw_revisions
     WHERE id = target_revision;

    -- Even unresolved historical results must have
    -- at least one main number.

    IF NOT EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'main'
    ) THEN
        RAISE EXCEPTION 'Result contains no main numbers'
            USING ERRCODE = '23514';
    END IF;

    -- Preserve the distinction between missing bonus
    -- information and an actual bonus value of zero.

    IF result_row.bonus_status IN (
        'unknown', 'not_applicable'
    ) AND EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'bonus'
    ) THEN
        RAISE EXCEPTION
            'Bonus values inconsistent with bonus status'
            USING ERRCODE = '23514';
    END IF;

    IF result_row.bonus_status IN (
        'official', 'reconciled'
    ) AND NOT EXISTS (
        SELECT 1
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND number_role = 'bonus'
    ) THEN
        RAISE EXCEPTION 'Verified bonus value missing'
            USING ERRCODE = '23514';
    END IF;

    -- Positions must be consecutive within every pool.

    IF EXISTS (
        SELECT pool_code
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
         GROUP BY pool_code
        HAVING min(position) <> 1
            OR max(position) <> count(*)
            OR count(DISTINCT number_role) <> 1
    ) THEN
        RAISE EXCEPTION 'Invalid number pool positions or roles'
            USING ERRCODE = '23514';
    END IF;

    -- Unresolved historical rules are supported.
    -- Game-specific validation cannot be claimed
    -- when the historical rule version is unknown.

    IF result_row.rule_version_id IS NULL THEN
        RETURN;
    END IF;

    IF NOT EXISTS (
        SELECT 1
          FROM lottery.number_pools
         WHERE rule_version_id = result_row.rule_version_id
    ) THEN
        RAISE EXCEPTION 'Rule contains no number pools'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
          FROM lottery.draw_numbers n
         WHERE n.revision_id = target_revision
           AND NOT EXISTS (
               SELECT 1
                 FROM lottery.number_pools p
                WHERE p.rule_version_id =
                      result_row.rule_version_id
                  AND p.code = n.pool_code
           )
    ) THEN
        RAISE EXCEPTION 'Unknown number pool'
            USING ERRCODE = '23514';
    END IF;

    FOR pool_row IN
        SELECT *
          FROM lottery.number_pools
         WHERE rule_version_id = result_row.rule_version_id
         ORDER BY id
    LOOP
        configured_role :=
            pool_row.metadata ->> 'number_role';

        IF configured_role IS NULL
           OR configured_role NOT IN ('main', 'bonus')
        THEN
            RAISE EXCEPTION
                'Pool % requires explicit number_role metadata',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        SELECT count(*),
               count(DISTINCT number_value),
               min(position),
               max(position)
          INTO actual_count,
               distinct_count,
               minimum_position,
               maximum_position
          FROM lottery.draw_numbers
         WHERE revision_id = target_revision
           AND pool_code = pool_row.code;

        IF EXISTS (
            SELECT 1
              FROM lottery.draw_numbers
             WHERE revision_id = target_revision
               AND pool_code = pool_row.code
               AND (
                   number_value < pool_row.minimum_number
                   OR number_value > pool_row.maximum_number
                   OR number_role <> configured_role
               )
        ) THEN
            RAISE EXCEPTION
                'Invalid number range or role in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        IF NOT pool_row.allow_duplicates
           AND actual_count <> distinct_count
        THEN
            RAISE EXCEPTION
                'Duplicate values in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;

        IF configured_role = 'bonus'
           AND result_row.bonus_status = 'unknown'
        THEN
            IF actual_count <> 0 THEN
                RAISE EXCEPTION
                    'Unknown bonus pool contains values'
                    USING ERRCODE = '23514';
            END IF;

            CONTINUE;
        END IF;

        IF configured_role = 'bonus'
           AND result_row.bonus_status = 'not_applicable'
        THEN
            RAISE EXCEPTION
                'Configured bonus pool contradicts bonus status'
                USING ERRCODE = '23514';
        END IF;

        IF actual_count <> pool_row.selection_count THEN
            RAISE EXCEPTION
                'Pool % expected % numbers but received %',
                pool_row.code,
                pool_row.selection_count,
                actual_count
                USING ERRCODE = '23514';
        END IF;

        IF minimum_position <> 1
           OR maximum_position <> actual_count
        THEN
            RAISE EXCEPTION
                'Invalid positions in pool %',
                pool_row.code
                USING ERRCODE = '23514';
        END IF;
    END LOOP;
END;
$$;

CREATE FUNCTION lottery.guard_result_publication()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.publication_status <> 'draft' THEN
            RAISE EXCEPTION
                'New result revisions must begin as drafts'
                USING ERRCODE = '23514';
        END IF;

        RETURN NEW;
    END IF;

    IF OLD.publication_status = 'published' THEN
        RAISE EXCEPTION
            'Published result revisions are immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    IF NEW.publication_status = 'published' THEN

        -- Publication must be a separate transition,
        -- not a simultaneous change of result identity
        -- or verification metadata.

        IF (
            to_jsonb(NEW)
                - 'publication_status'
                - 'published_at'
        ) IS DISTINCT FROM (
            to_jsonb(OLD)
                - 'publication_status'
                - 'published_at'
        ) THEN
            RAISE EXCEPTION
                'Publication cannot modify revision content'
                USING ERRCODE = '23514';
        END IF;

        PERFORM lottery.validate_result_content(OLD.id);

        NEW.published_at := clock_timestamp();
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_result_publication
    BEFORE INSERT OR UPDATE OR DELETE
    ON lottery.draw_revisions
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_result_publication();

-- Serialize number edits against the parent revision.
-- A published revision cannot receive new numbers,
-- lose numbers, or have its numbers changed.

CREATE FUNCTION lottery.guard_result_numbers()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    parent_id BIGINT;
    parent_status TEXT;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.revision_id <> OLD.revision_id THEN
            RAISE EXCEPTION
                'Number cannot move between result revisions'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        parent_id := OLD.revision_id;
    ELSE
        parent_id := NEW.revision_id;
    END IF;

    SELECT publication_status
      INTO STRICT parent_status
      FROM lottery.draw_revisions
     WHERE id = parent_id
       FOR UPDATE;

    IF parent_status = 'published' THEN
        RAISE EXCEPTION
            'Published result numbers are immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_result_numbers
    BEFORE INSERT OR UPDATE OR DELETE
    ON lottery.draw_numbers
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_result_numbers();

-- Explicit publication API for the future repository.

CREATE FUNCTION lottery.publish_draw_revision(
    target_revision BIGINT
)
RETURNS BIGINT
LANGUAGE plpgsql
AS $$
DECLARE
    target_draw BIGINT;
    current_status TEXT;
BEGIN
    SELECT draw_id
      INTO STRICT target_draw
      FROM lottery.draw_revisions
     WHERE id = target_revision;

    -- Serialize publication attempts for the same draw.

    PERFORM id
       FROM lottery.draws
      WHERE id = target_draw
        FOR UPDATE;

    SELECT publication_status
      INTO STRICT current_status
      FROM lottery.draw_revisions
     WHERE id = target_revision
       AND draw_id = target_draw
       FOR UPDATE;

    IF current_status = 'published' THEN
        RETURN target_revision;
    END IF;

    UPDATE lottery.draw_revisions
       SET publication_status = 'published'
     WHERE id = target_revision;

    RETURN target_revision;
END;
$$;

-- Drafts never appear in the current result view.

CREATE OR REPLACE VIEW lottery.current_draw_results AS
SELECT
    d.id AS draw_id,
    d.game_id,
    d.draw_date,
    d.draw_period,
    d.period_order,
    d.timezone,
    r.id AS revision_id,
    r.revision_number,
    r.rule_version_id,
    r.verification_status,
    r.bonus_status,
    r.result_checksum
FROM lottery.draws d
JOIN LATERAL (
    SELECT *
      FROM lottery.draw_revisions
     WHERE draw_id = d.id
       AND publication_status = 'published'
     ORDER BY revision_number DESC
     LIMIT 1
) r ON TRUE;

COMMENT ON VIEW lottery.current_draw_results IS
    'Latest published result; consumers must check verification status';

COMMENT ON COLUMN lottery.draw_revisions.publication_status IS
    'Independent lifecycle state for draft and sealed results';

COMMENT ON FUNCTION lottery.publish_draw_revision(BIGINT) IS
    'Validate and publish a historical result revision';


-- P10B.3A.3
-- Candidate only. Not authorized for production.
--
-- Drawing identities are immutable after creation.
-- Corrections to results require new revisions.
-- Source observations are append-only evidence.

CREATE FUNCTION lottery.guard_draw_identity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'Historical drawing identities cannot be deleted'
            USING ERRCODE = '23514';
    END IF;

    IF NEW IS DISTINCT FROM OLD THEN
        RAISE EXCEPTION
            'Historical drawing identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_draw_identity
    BEFORE UPDATE OR DELETE
    ON lottery.draws
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_draw_identity();

CREATE FUNCTION ingestion.guard_source_observation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'Historical source observations are append-only'
        USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER guard_source_observation
    BEFORE UPDATE OR DELETE
    ON ingestion.draw_source_records
    FOR EACH ROW
    EXECUTE FUNCTION ingestion.guard_source_observation();

-- Prevent ordinary TRUNCATE operations from bypassing
-- the row-level immutability triggers.

CREATE FUNCTION lottery.reject_historical_truncate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'Historical table % cannot be truncated',
        TG_TABLE_NAME
        USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER guard_draw_truncate
    BEFORE TRUNCATE ON lottery.draws
    FOR EACH STATEMENT
    EXECUTE FUNCTION lottery.reject_historical_truncate();

CREATE TRIGGER guard_revision_truncate
    BEFORE TRUNCATE ON lottery.draw_revisions
    FOR EACH STATEMENT
    EXECUTE FUNCTION lottery.reject_historical_truncate();

CREATE TRIGGER guard_number_truncate
    BEFORE TRUNCATE ON lottery.draw_numbers
    FOR EACH STATEMENT
    EXECUTE FUNCTION lottery.reject_historical_truncate();

CREATE TRIGGER guard_observation_truncate
    BEFORE TRUNCATE ON ingestion.draw_source_records
    FOR EACH STATEMENT
    EXECUTE FUNCTION lottery.reject_historical_truncate();

COMMENT ON FUNCTION lottery.guard_draw_identity() IS
    'Preserve immutable historical drawing identities';

COMMENT ON FUNCTION ingestion.guard_source_observation() IS
    'Preserve original provider observations as append-only evidence';


-- P10B.3A.4
-- Candidate only. Not authorized for production.

CREATE FUNCTION lottery.guard_referenced_rule()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM lottery.draw_revisions r
        WHERE r.rule_version_id = OLD.id
          AND r.publication_status = 'published'
    ) THEN
        IF TG_OP = 'DELETE' THEN
            RETURN OLD;
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION
            'Published historical rule cannot be deleted'
            USING ERRCODE = '23514';
    END IF;

    IF (
        to_jsonb(NEW)
        - 'effective_until'
        - 'effective_period'
    ) IS DISTINCT FROM (
        to_jsonb(OLD)
        - 'effective_until'
        - 'effective_period'
    ) THEN
        RAISE EXCEPTION
            'Published historical rule definition is immutable'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.draw_revisions r
        JOIN lottery.draws d ON d.id = r.draw_id
        WHERE r.rule_version_id = OLD.id
          AND r.publication_status = 'published'
          AND (
              d.draw_date < NEW.effective_from
              OR (
                  NEW.effective_until IS NOT NULL
                  AND d.draw_date >= NEW.effective_until
              )
          )
    ) THEN
        RAISE EXCEPTION
            'Rule date change excludes published historical drawing'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_referenced_rule
    BEFORE UPDATE OR DELETE
    ON lottery.game_rule_versions
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_referenced_rule();


CREATE FUNCTION lottery.guard_referenced_rule_child()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    rule_ids bigint[];
    target_rule bigint;
BEGIN
    IF TG_OP = 'INSERT' THEN
        rule_ids := ARRAY[NEW.rule_version_id];
    ELSIF TG_OP = 'DELETE' THEN
        rule_ids := ARRAY[OLD.rule_version_id];
    ELSE
        IF NEW IS NOT DISTINCT FROM OLD THEN
            RETURN NEW;
        END IF;

        rule_ids := ARRAY[
            OLD.rule_version_id,
            NEW.rule_version_id
        ];
    END IF;

    FOREACH target_rule IN ARRAY rule_ids
    LOOP
        IF EXISTS (
            SELECT 1
            FROM lottery.draw_revisions r
            WHERE r.rule_version_id = target_rule
              AND r.publication_status = 'published'
        ) THEN
            RAISE EXCEPTION
                'Published historical rule catalog is immutable: %',
                TG_TABLE_NAME
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_referenced_number_pool
    BEFORE INSERT OR UPDATE OR DELETE
    ON lottery.number_pools
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_referenced_rule_child();

CREATE TRIGGER guard_referenced_draw_session
    BEFORE INSERT OR UPDATE OR DELETE
    ON lottery.draw_sessions
    FOR EACH ROW
    EXECUTE FUNCTION lottery.guard_referenced_rule_child();

COMMENT ON FUNCTION lottery.guard_referenced_rule() IS
    'Protect rule definitions referenced by published historical results';

COMMENT ON FUNCTION lottery.guard_referenced_rule_child() IS
    'Protect published rule number pools and drawing sessions';


-- P10B.3A.5B
-- Conservative historical-write synchronization.
-- Candidate only. Not authorized for production.

CREATE FUNCTION lottery.lock_historical_write()
RETURNS void
LANGUAGE plpgsql
VOLATILE
AS $$
BEGIN
    -- READ COMMITTED is required for fresh validation
    -- snapshots after waiting for another writer.
    IF current_setting('transaction_isolation')
       <> 'read committed'
    THEN
        RAISE EXCEPTION
            'Historical writes require READ COMMITTED isolation'
            USING ERRCODE = '25000';
    END IF;

    PERFORM pg_advisory_xact_lock(1279543120, 10);
END;
$$;


CREATE FUNCTION lottery.synchronize_historical_statement()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
AS $$
BEGIN
    PERFORM lottery.lock_historical_write();
    RETURN NULL;
END;
$$;


-- Acquire the shared lock before individual rows
-- are modified by normal DML statements.

CREATE TRIGGER synchronize_draws
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.draws
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_draw_revisions
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.draw_revisions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_draw_numbers
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.draw_numbers
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_game_rule_versions
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.game_rule_versions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_number_pools
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.number_pools
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_draw_sessions
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.draw_sessions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();


CREATE FUNCTION lottery.guard_publication_order()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
AS $$
DECLARE
    historical_date date;
    historical_period text;
    configured_period daterange;
    configured_session text;
BEGIN
    IF OLD.publication_status = 'draft'
       AND NEW.publication_status = 'published'
    THEN
        PERFORM lottery.lock_historical_write();

        IF EXISTS (
            SELECT 1
            FROM lottery.draw_revisions r
            WHERE r.draw_id = NEW.draw_id
              AND r.publication_status = 'published'
              AND r.revision_number > NEW.revision_number
        ) THEN
            RAISE EXCEPTION
                'Stale historical revision cannot be published'
                USING ERRCODE = '23514';
        END IF;

        IF NEW.rule_version_id IS NOT NULL THEN

            SELECT d.draw_date, d.draw_period
            INTO STRICT historical_date, historical_period
            FROM lottery.draws d
            WHERE d.id = NEW.draw_id;

            SELECT rv.effective_period
            INTO STRICT configured_period
            FROM lottery.game_rule_versions rv
            WHERE rv.id = NEW.rule_version_id
              AND rv.game_id = NEW.game_id;

            IF NOT (
                historical_date <@ configured_period
            ) THEN
                RAISE EXCEPTION
                    'Historical drawing outside effective rule dates'
                    USING ERRCODE = '23514';
            END IF;

            IF NEW.draw_session_id IS NOT NULL THEN

                SELECT ds.code
                INTO STRICT configured_session
                FROM lottery.draw_sessions ds
                WHERE ds.id = NEW.draw_session_id
                  AND ds.rule_version_id =
                      NEW.rule_version_id;

                IF configured_session IS DISTINCT FROM
                   historical_period
                THEN
                    RAISE EXCEPTION
                        'Historical drawing session mismatch'
                        USING ERRCODE = '23514';
                END IF;

            END IF;

        END IF;

    END IF;

    RETURN NEW;
END;
$$;


CREATE TRIGGER a_guard_publication_order
BEFORE UPDATE
ON lottery.draw_revisions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_publication_order();

COMMENT ON FUNCTION lottery.lock_historical_write() IS
    'Serialize historical and catalog writes within a database';

COMMENT ON FUNCTION lottery.guard_publication_order() IS
    'Reject stale publication and revalidate historical rule identity';


CREATE OR REPLACE FUNCTION lottery.publish_draw_revision(target_revision bigint)
 RETURNS bigint
 LANGUAGE plpgsql
AS $function$
DECLARE
    target_draw BIGINT;
    current_status TEXT;
BEGIN
    PERFORM lottery.lock_historical_write();
    SELECT draw_id
      INTO STRICT target_draw
      FROM lottery.draw_revisions
     WHERE id = target_revision;

    -- Serialize publication attempts for the same draw.

    PERFORM id
       FROM lottery.draws
      WHERE id = target_draw
        FOR UPDATE;

    SELECT publication_status
      INTO STRICT current_status
      FROM lottery.draw_revisions
     WHERE id = target_revision
       AND draw_id = target_draw
       FOR UPDATE;

    IF current_status = 'published' THEN
        RETURN target_revision;
    END IF;

    UPDATE lottery.draw_revisions
       SET publication_status = 'published'
     WHERE id = target_revision;

    RETURN target_revision;
END;
$function$;


-- LotteryDash canonical result fingerprint v1.
-- Candidate implementation; not production authorized.

CREATE FUNCTION lottery.checksum_frame(value text)
RETURNS bytea
LANGUAGE sql
IMMUTABLE
STRICT
AS $$
    SELECT
        int4send(octet_length(convert_to(value, 'UTF8')))
        || convert_to(value, 'UTF8');
$$;


CREATE FUNCTION lottery.canonical_result_v1(document jsonb)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
STRICT
AS $$
DECLARE
    output bytea;
    pool_row jsonb;
    number_row jsonb;
    pool_code text;
    pool_role text;
    bonus_state text;
    field_name text;
    drawing_date text;
    has_main boolean := false;
    has_bonus boolean := false;
    seen_codes text[] := ARRAY[]::text[];
BEGIN
    IF jsonb_typeof(document) <> 'object' THEN
        RAISE EXCEPTION 'Result object required'
            USING ERRCODE = '23514';
    END IF;

    FOREACH field_name IN ARRAY ARRAY[
        'jurisdiction',
        'game',
        'draw_date',
        'draw_period',
        'bonus_state'
    ]
    LOOP
        IF jsonb_typeof(document -> field_name)
               IS DISTINCT FROM 'string'
           OR btrim(document ->> field_name) = ''
        THEN
            RAISE EXCEPTION 'Invalid field: %', field_name
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    drawing_date := document ->> 'draw_date';

    IF drawing_date !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'
       OR to_char(drawing_date::date, 'YYYY-MM-DD')
            <> drawing_date
    THEN
        RAISE EXCEPTION 'Noncanonical date'
            USING ERRCODE = '23514';
    END IF;

    bonus_state := document ->> 'bonus_state';

    IF bonus_state NOT IN (
        'unknown', 'not_applicable', 'present'
    ) THEN
        RAISE EXCEPTION 'Invalid bonus state'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_typeof(document -> 'pools')
           IS DISTINCT FROM 'array'
    THEN
        RAISE EXCEPTION 'Number pool array required'
            USING ERRCODE = '23514';
    END IF;

    IF jsonb_array_length(document -> 'pools') = 0 THEN
        RAISE EXCEPTION 'Number pools required'
            USING ERRCODE = '23514';
    END IF;

    output :=
        lottery.checksum_frame('lotterydash-result-v1')
        || lottery.checksum_frame(document ->> 'jurisdiction')
        || lottery.checksum_frame(document ->> 'game')
        || lottery.checksum_frame(drawing_date)
        || lottery.checksum_frame(document ->> 'draw_period')
        || lottery.checksum_frame(bonus_state)
        || lottery.checksum_frame(
            jsonb_array_length(document -> 'pools')::text
        );

    FOR pool_row IN
        SELECT value
        FROM jsonb_array_elements(document -> 'pools')
        ORDER BY convert_to(value ->> 'code', 'UTF8')
    LOOP
        IF jsonb_typeof(pool_row) <> 'object'
           OR jsonb_typeof(pool_row -> 'code')
                IS DISTINCT FROM 'string'
           OR btrim(pool_row ->> 'code') = ''
        THEN
            RAISE EXCEPTION 'Invalid pool object or code'
                USING ERRCODE = '23514';
        END IF;

        pool_code := pool_row ->> 'code';
        pool_role := pool_row ->> 'role';

        IF pool_code = ANY(seen_codes) THEN
            RAISE EXCEPTION 'Duplicate pool code'
                USING ERRCODE = '23514';
        END IF;

        seen_codes := array_append(seen_codes, pool_code);

        IF pool_role IS NULL
           OR pool_role NOT IN ('main', 'bonus')
        THEN
            RAISE EXCEPTION 'Invalid pool role'
                USING ERRCODE = '23514';
        END IF;

        has_main := has_main OR pool_role = 'main';
        has_bonus := has_bonus OR pool_role = 'bonus';

        IF jsonb_typeof(pool_row -> 'values')
               IS DISTINCT FROM 'array'
        THEN
            RAISE EXCEPTION 'Number array required'
                USING ERRCODE = '23514';
        END IF;

        IF jsonb_array_length(pool_row -> 'values') = 0 THEN
            RAISE EXCEPTION 'Empty number pool'
                USING ERRCODE = '23514';
        END IF;

        output := output
            || lottery.checksum_frame(pool_code)
            || lottery.checksum_frame(pool_role)
            || lottery.checksum_frame(
                jsonb_array_length(pool_row -> 'values')::text
            );

        FOR number_row IN
            SELECT value
            FROM jsonb_array_elements(pool_row -> 'values')
                 WITH ORDINALITY AS n(value, position)
            ORDER BY position
        LOOP
            IF jsonb_typeof(number_row) <> 'number'
               OR number_row::text !~ '^(0|[1-9][0-9]*)$'
            THEN
                RAISE EXCEPTION 'Integer values required'
                    USING ERRCODE = '23514';
            END IF;

            IF number_row::numeric > 32767 THEN
                RAISE EXCEPTION 'Number outside storage range'
                    USING ERRCODE = '23514';
            END IF;

            output := output
                || lottery.checksum_frame(number_row::text);
        END LOOP;
    END LOOP;

    IF NOT has_main THEN
        RAISE EXCEPTION 'Main pool required'
            USING ERRCODE = '23514';
    END IF;

    IF has_bonus IS DISTINCT FROM (bonus_state = 'present') THEN
        RAISE EXCEPTION 'Inconsistent bonus state'
            USING ERRCODE = '23514';
    END IF;

    RETURN output;
END;
$$;


CREATE FUNCTION lottery.result_checksum_v1(document jsonb)
RETURNS text
LANGUAGE sql
IMMUTABLE
STRICT
AS $$
    SELECT encode(
        sha256(lottery.canonical_result_v1(document)),
        'hex'
    );
$$;


CREATE FUNCTION ingestion.artifact_checksum_v1(raw bytea)
RETURNS text
LANGUAGE sql
IMMUTABLE
STRICT
AS $$
    SELECT encode(sha256(raw), 'hex');
$$;


-- LotteryDash relational result checksum contract.
-- Candidate implementation, not production authorized.

CREATE FUNCTION lottery.result_document_v1(
    target_revision bigint
)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
STRICT
AS $$
DECLARE
    identity_row record;
    pools_document jsonb;
    canonical_bonus_state text;
BEGIN
    SELECT
        j.code AS jurisdiction_code,
        g.code AS game_code,
        d.draw_date,
        d.draw_period,
        r.bonus_status
    INTO identity_row
    FROM lottery.draw_revisions r
    JOIN lottery.draws d
      ON d.id = r.draw_id
     AND d.game_id = r.game_id
    JOIN lottery.games g
      ON g.id = d.game_id
    JOIN lottery.jurisdictions j
      ON j.id = g.jurisdiction_id
    WHERE r.id = target_revision;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'Historical revision does not exist: %',
            target_revision
            USING ERRCODE = '23503';
    END IF;

    canonical_bonus_state :=
        CASE identity_row.bonus_status
            WHEN 'unknown' THEN 'unknown'
            WHEN 'not_applicable' THEN 'not_applicable'
            WHEN 'official' THEN 'present'
            WHEN 'reconciled' THEN 'present'
            ELSE NULL
        END;

    IF canonical_bonus_state IS NULL THEN
        RAISE EXCEPTION 'Invalid historical bonus state'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.draw_numbers
        WHERE revision_id = target_revision
        GROUP BY pool_code
        HAVING count(DISTINCT number_role) <> 1
            OR min(position) <> 1
            OR max(position) <> count(*)
    ) THEN
        RAISE EXCEPTION
            'Invalid historical pool role or positions'
            USING ERRCODE = '23514';
    END IF;

    SELECT COALESCE(
        jsonb_agg(
            jsonb_build_object(
                'code', p.pool_code,
                'role', p.number_role,
                'values', p.number_values
            )
            ORDER BY convert_to(p.pool_code, 'UTF8')
        ),
        '[]'::jsonb
    )
    INTO pools_document
    FROM (
        SELECT
            pool_code,
            min(number_role) AS number_role,
            jsonb_agg(
                number_value ORDER BY position
            ) AS number_values
        FROM lottery.draw_numbers
        WHERE revision_id = target_revision
        GROUP BY pool_code
    ) p;

    RETURN jsonb_build_object(
        'jurisdiction', identity_row.jurisdiction_code,
        'game', identity_row.game_code,
        'draw_date',
            to_char(identity_row.draw_date, 'YYYY-MM-DD'),
        'draw_period', identity_row.draw_period,
        'bonus_state', canonical_bonus_state,
        'pools', pools_document
    );
END;
$$;


CREATE FUNCTION lottery.derived_result_checksum_v1(
    target_revision bigint
)
RETURNS text
LANGUAGE sql
STABLE
STRICT
AS $$
    SELECT lottery.result_checksum_v1(
        lottery.result_document_v1(target_revision)
    );
$$;


COMMENT ON FUNCTION lottery.result_document_v1(bigint)
IS 'Reconstructs canonical historical result content from relational rows.';

COMMENT ON FUNCTION lottery.derived_result_checksum_v1(bigint)
IS 'Computes a result fingerprint independently of the stored checksum.';


-- LotteryDash publication checksum enforcement.
-- Candidate only; production deployment not authorized.

CREATE FUNCTION lottery.guard_publication_checksum()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
AS $$
DECLARE
    expected_checksum text;
BEGIN
    IF OLD.publication_status = 'draft'
       AND NEW.publication_status = 'published'
    THEN
        PERFORM lottery.lock_historical_write();

        expected_checksum :=
            lottery.derived_result_checksum_v1(OLD.id);

        IF NEW.result_checksum::text
           IS DISTINCT FROM expected_checksum
        THEN
            RAISE EXCEPTION
                'Historical result checksum mismatch for revision %',
                OLD.id
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER z_guard_publication_checksum
BEFORE UPDATE ON lottery.draw_revisions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_publication_checksum();


-- Serialize catalog identity changes with historical writes.

CREATE TRIGGER synchronize_historical_games
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.games
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER synchronize_historical_jurisdictions
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.jurisdictions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();


CREATE FUNCTION lottery.guard_historical_game_identity()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.code IS NOT DISTINCT FROM OLD.code
           AND NEW.jurisdiction_id
               IS NOT DISTINCT FROM OLD.jurisdiction_id
           AND NEW.id IS NOT DISTINCT FROM OLD.id
        THEN
            RETURN NEW;
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.draws
        WHERE game_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Historical game identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_historical_game_identity
BEFORE UPDATE OR DELETE ON lottery.games
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_historical_game_identity();


CREATE FUNCTION lottery.guard_historical_jurisdiction_identity()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.code IS NOT DISTINCT FROM OLD.code
           AND NEW.id IS NOT DISTINCT FROM OLD.id
        THEN
            RETURN NEW;
        END IF;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.games g
        JOIN lottery.draws d
          ON d.game_id = g.id
        WHERE g.jurisdiction_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Historical jurisdiction identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_historical_jurisdiction_identity
BEFORE UPDATE OR DELETE ON lottery.jurisdictions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_historical_jurisdiction_identity();


CREATE TRIGGER reject_historical_game_truncate
BEFORE TRUNCATE ON lottery.games
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.reject_historical_truncate();

CREATE TRIGGER reject_historical_jurisdiction_truncate
BEFORE TRUNCATE ON lottery.jurisdictions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.reject_historical_truncate();


COMMENT ON FUNCTION lottery.guard_publication_checksum()
IS 'Rejects publication when the supplied fingerprint differs from relational result content.';

COMMENT ON FUNCTION lottery.guard_historical_game_identity()
IS 'Protects game identity once referenced by a historical drawing.';

COMMENT ON FUNCTION lottery.guard_historical_jurisdiction_identity()
IS 'Protects jurisdiction identity once referenced by a historical drawing.';


-- Source observation checksum contract:
-- lotterydash-source-payload-pgjsonb-v1
--
-- SHA-256 of a domain-separated UTF-8 serialization
-- of a PostgreSQL JSONB object.
--
-- Raw artifact hashes remain SHA-256 of original bytes.
-- Historical result fingerprints remain independent.
--
-- PostgreSQL JSONB serialization is authoritative.
-- Compatibility must be retested on major PG upgrades.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM ingestion.draw_source_records
    ) THEN
        RAISE EXCEPTION
            'Source checksum migration requires empty observation inventory';
    END IF;
END;
$$;

CREATE FUNCTION ingestion.canonical_source_payload_v1(
    source_payload jsonb
)
RETURNS bytea
LANGUAGE plpgsql
IMMUTABLE
AS $$
BEGIN
    IF source_payload IS NULL
       OR jsonb_typeof(source_payload) <> 'object'
    THEN
        RAISE EXCEPTION
            'Source payload must be a JSON object'
            USING ERRCODE = '23514';
    END IF;

    RETURN convert_to(
        'lotterydash-source-payload-pgjsonb-v1'
        || chr(10)
        || source_payload::text,
        'UTF8'
    );
END;
$$;

CREATE FUNCTION ingestion.source_payload_checksum_v1(
    source_payload jsonb
)
RETURNS text
LANGUAGE sql
IMMUTABLE
AS $$
    SELECT encode(
        sha256(
            ingestion.canonical_source_payload_v1(
                source_payload
            )
        ),
        'hex'
    );
$$;

CREATE FUNCTION ingestion.guard_source_payload_checksum()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    expected_checksum text;
BEGIN
    expected_checksum :=
        ingestion.source_payload_checksum_v1(
            NEW.payload
        );

    IF NEW.payload_checksum::text
       IS DISTINCT FROM expected_checksum
    THEN
        RAISE EXCEPTION
            'Source payload checksum mismatch'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_source_payload_checksum
BEFORE INSERT
ON ingestion.draw_source_records
FOR EACH ROW
EXECUTE FUNCTION
    ingestion.guard_source_payload_checksum();

COMMENT ON FUNCTION
    ingestion.canonical_source_payload_v1(jsonb)
IS
    'Version 1 PostgreSQL JSONB source observation byte contract';

COMMENT ON FUNCTION
    ingestion.source_payload_checksum_v1(jsonb)
IS
    'SHA-256 of canonical source observation bytes';

COMMENT ON TRIGGER
    guard_source_payload_checksum
ON ingestion.draw_source_records
IS
    'Rejects source observations with incorrect payload fingerprints';



-- P10B.3A.6B.4B
-- Source provenance protection.
-- Reuse the historical transaction-lock policy.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM ingestion.draw_source_records
    ) THEN
        RAISE EXCEPTION
            'Candidate extension requires empty source inventory';
    END IF;

    IF to_regprocedure(
        'lottery.lock_historical_write()'
    ) IS NULL THEN
        RAISE EXCEPTION
            'Accepted historical write lock is missing';
    END IF;
END;
$$;

-- Serialize provenance writes with historical writes.

CREATE TRIGGER a_synchronize_data_sources
BEFORE INSERT OR UPDATE OR DELETE
ON ingestion.data_sources
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER a_synchronize_game_data_sources
BEFORE INSERT OR UPDATE OR DELETE
ON ingestion.game_data_sources
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER a_synchronize_import_batches
BEFORE INSERT OR UPDATE OR DELETE
ON ingestion.import_batches
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER a_synchronize_source_observations
BEFORE INSERT OR UPDATE OR DELETE
ON ingestion.draw_source_records
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();


-- Preserve the identity of providers that have
-- recorded historical observations.

CREATE FUNCTION ingestion.guard_observed_provider()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM lottery.lock_historical_write();

    IF (
        NEW.code IS DISTINCT FROM OLD.code
        OR NEW.source_type IS DISTINCT FROM OLD.source_type
    )
    AND EXISTS (
        SELECT 1
        FROM ingestion.game_data_sources m
        JOIN ingestion.draw_source_records s
          ON s.game_data_source_id = m.id
        WHERE m.source_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Observed provider identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_observed_provider
BEFORE UPDATE
ON ingestion.data_sources
FOR EACH ROW
EXECUTE FUNCTION ingestion.guard_observed_provider();


-- Preserve external provider/game identity.
-- Existing foreign keys continue to protect game_id.

CREATE FUNCTION ingestion.guard_observed_mapping()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM lottery.lock_historical_write();

    IF (
        NEW.source_id IS DISTINCT FROM OLD.source_id
        OR NEW.external_game_code
            IS DISTINCT FROM OLD.external_game_code
    )
    AND EXISTS (
        SELECT 1
        FROM ingestion.draw_source_records s
        WHERE s.game_data_source_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Observed provider mapping identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_observed_mapping
BEFORE UPDATE
ON ingestion.game_data_sources
FOR EACH ROW
EXECUTE FUNCTION ingestion.guard_observed_mapping();


-- Freeze artifact identity and requested date range
-- after the first source observation.
-- Status, completion timestamp and metadata remain
-- available to the import lifecycle.

CREATE FUNCTION ingestion.guard_observed_batch()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM lottery.lock_historical_write();

    IF (
        NEW.artifact_sha256
            IS DISTINCT FROM OLD.artifact_sha256
        OR NEW.requested_from
            IS DISTINCT FROM OLD.requested_from
        OR NEW.requested_until
            IS DISTINCT FROM OLD.requested_until
        OR NEW.created_at
            IS DISTINCT FROM OLD.created_at
    )
    AND EXISTS (
        SELECT 1
        FROM ingestion.draw_source_records s
        WHERE s.batch_id = OLD.id
    ) THEN
        RAISE EXCEPTION
            'Observed import batch provenance is immutable'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_observed_batch
BEFORE UPDATE
ON ingestion.import_batches
FOR EACH ROW
EXECUTE FUNCTION ingestion.guard_observed_batch();


-- A matched observation must identify the revision
-- against which the comparison was made.
-- Actual semantic matching remains a separate contract.

ALTER TABLE ingestion.draw_source_records
ADD CONSTRAINT matched_observation_requires_revision
CHECK (
    comparison_status <> 'matched'
    OR revision_id IS NOT NULL
);


-- Support provenance lookups without scanning the
-- complete historical source observation inventory.

CREATE INDEX draw_source_records_mapping_provenance_idx
ON ingestion.draw_source_records (game_data_source_id);


COMMENT ON FUNCTION ingestion.guard_observed_provider()
IS 'Preserves provider identity after historical observation.';

COMMENT ON FUNCTION ingestion.guard_observed_mapping()
IS 'Preserves provider/game mapping identity after observation.';

COMMENT ON FUNCTION ingestion.guard_observed_batch()
IS 'Preserves artifact and requested-range provenance after observation.';

COMMENT ON CONSTRAINT matched_observation_requires_revision
ON ingestion.draw_source_records
IS 'Structural match requirement; does not prove semantic equality.';



-- P10B.3A.6C.2
-- Historical structural validation catalog.
-- Observed profiles do not establish historical rule dates.

CREATE TABLE lottery.historical_validation_profiles (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    game_id bigint NOT NULL
        REFERENCES lottery.games(id),

    code text NOT NULL
        CHECK (btrim(code) <> ''),

    evidence_level text NOT NULL
        CHECK (evidence_level IN (
            'observed_structure',
            'synthetic_test'
        )),

    evidence_reference text NOT NULL
        CHECK (btrim(evidence_reference) <> ''),

    allows_unknown_bonus boolean NOT NULL DEFAULT false,
    allows_not_applicable_bonus boolean NOT NULL DEFAULT false,
    allows_present_bonus boolean NOT NULL DEFAULT false,

    lifecycle_status text NOT NULL DEFAULT 'draft'
        CHECK (lifecycle_status IN ('draft', 'sealed')),

    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    sealed_at timestamptz,

    CONSTRAINT historical_profile_bonus_policy
        CHECK (
            allows_unknown_bonus
            OR allows_not_applicable_bonus
            OR allows_present_bonus
        ),

    CONSTRAINT historical_profile_lifecycle
        CHECK (
            (lifecycle_status = 'draft' AND sealed_at IS NULL)
            OR
            (lifecycle_status = 'sealed' AND sealed_at IS NOT NULL)
        ),

    UNIQUE (game_id, code),
    UNIQUE (id, game_id)
);

CREATE TABLE lottery.historical_profile_pools (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    profile_id bigint NOT NULL
        REFERENCES lottery.historical_validation_profiles(id),

    code text NOT NULL
        CHECK (btrim(code) <> ''),

    number_role text NOT NULL
        CHECK (number_role IN ('main', 'bonus')),

    minimum_number smallint NOT NULL
        CHECK (minimum_number >= 0),

    maximum_number smallint NOT NULL,

    selection_count smallint NOT NULL
        CHECK (selection_count > 0),

    allow_duplicates boolean NOT NULL,
    order_matters boolean NOT NULL,
    is_required boolean NOT NULL DEFAULT true,

    CHECK (maximum_number >= minimum_number),

    CHECK (
        allow_duplicates
        OR selection_count <=
            maximum_number::integer - minimum_number::integer + 1
    ),

    UNIQUE (profile_id, code)
);

CREATE TABLE lottery.historical_profile_sessions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    profile_id bigint NOT NULL
        REFERENCES lottery.historical_validation_profiles(id),

    code text NOT NULL
        CHECK (btrim(code) <> ''),

    UNIQUE (profile_id, code)
);

COMMENT ON TABLE lottery.historical_validation_profiles IS
    'Versioned structural evidence, distinct from verified historical rules.';

COMMENT ON COLUMN
    lottery.historical_validation_profiles.evidence_reference IS
    'Evidence reference only; does not establish authenticity by itself.';

COMMENT ON COLUMN
    lottery.historical_profile_pools.order_matters IS
    'Semantic ordering policy; does not change canonical result fingerprints.';

-- Validate complete profile definitions before sealing.

CREATE FUNCTION lottery.validate_historical_profile_definition(
    target_profile bigint
)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    profile_row lottery.historical_validation_profiles%ROWTYPE;
BEGIN
    SELECT *
    INTO profile_row
    FROM lottery.historical_validation_profiles
    WHERE id = target_profile;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical profile does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM lottery.historical_profile_sessions
        WHERE profile_id = target_profile
    ) THEN
        RAISE EXCEPTION 'Historical profile requires a session'
            USING ERRCODE = '23514';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM lottery.historical_profile_pools
        WHERE profile_id = target_profile
          AND number_role = 'main'
          AND is_required
    ) THEN
        RAISE EXCEPTION 'Historical profile requires a main pool'
            USING ERRCODE = '23514';
    END IF;

    IF profile_row.allows_present_bonus
       AND NOT EXISTS (
           SELECT 1
           FROM lottery.historical_profile_pools
           WHERE profile_id = target_profile
             AND number_role = 'bonus'
       )
    THEN
        RAISE EXCEPTION 'Present bonus requires a bonus pool'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.historical_profile_pools
        WHERE profile_id = target_profile
          AND number_role = 'bonus'
          AND is_required
    )
    AND (
        profile_row.allows_unknown_bonus
        OR profile_row.allows_not_applicable_bonus
        OR NOT profile_row.allows_present_bonus
    )
    THEN
        RAISE EXCEPTION 'Required bonus conflicts with bonus policy'
            USING ERRCODE = '23514';
    END IF;
END;
$$;

-- Protect profile lifecycle and identity.

CREATE FUNCTION lottery.guard_historical_profile()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.lifecycle_status <> 'draft'
           OR NEW.sealed_at IS NOT NULL
        THEN
            RAISE EXCEPTION 'Historical profiles must begin as drafts'
                USING ERRCODE = '23514';
        END IF;

        RETURN NEW;
    END IF;

    IF OLD.lifecycle_status = 'sealed' THEN
        RAISE EXCEPTION 'Sealed historical profile is immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    IF NEW.id IS DISTINCT FROM OLD.id
       OR NEW.game_id IS DISTINCT FROM OLD.game_id
    THEN
        RAISE EXCEPTION 'Historical profile identity is immutable'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.lifecycle_status = 'sealed' THEN
        IF (
            to_jsonb(NEW) - 'lifecycle_status' - 'sealed_at'
        ) IS DISTINCT FROM (
            to_jsonb(OLD) - 'lifecycle_status' - 'sealed_at'
        )
        THEN
            RAISE EXCEPTION 'Sealing cannot change profile definition'
                USING ERRCODE = '23514';
        END IF;

        PERFORM lottery.validate_historical_profile_definition(OLD.id);

        NEW.sealed_at := clock_timestamp();
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_historical_profile
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_validation_profiles
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_historical_profile();

-- Protect all child definitions once a profile is sealed.

CREATE FUNCTION lottery.guard_historical_profile_child()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    target_profile bigint;
    profile_status text;
BEGIN
    IF TG_OP = 'UPDATE'
       AND NEW.profile_id IS DISTINCT FROM OLD.profile_id
    THEN
        RAISE EXCEPTION 'Profile children cannot change parents'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        target_profile := OLD.profile_id;
    ELSE
        target_profile := NEW.profile_id;
    END IF;

    SELECT lifecycle_status
    INTO profile_status
    FROM lottery.historical_validation_profiles
    WHERE id = target_profile
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical profile does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF profile_status = 'sealed' THEN
        RAISE EXCEPTION 'Sealed historical profile children are immutable'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_historical_profile_pool
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_profile_pools
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_historical_profile_child();

CREATE TRIGGER guard_historical_profile_session
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_profile_sessions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_historical_profile_child();

-- Reuse the accepted historical transaction serialization policy.

CREATE TRIGGER a_synchronize_historical_profiles
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_validation_profiles
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER a_synchronize_historical_profile_pools
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_profile_pools
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

CREATE TRIGGER a_synchronize_historical_profile_sessions
BEFORE INSERT OR UPDATE OR DELETE
ON lottery.historical_profile_sessions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.synchronize_historical_statement();

-- Prevent bypass of row-level lifecycle guards through TRUNCATE.

CREATE FUNCTION lottery.reject_historical_profile_truncate()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Historical profile catalog cannot be truncated'
        USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER reject_historical_profile_truncate
BEFORE TRUNCATE
ON lottery.historical_validation_profiles
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.reject_historical_profile_truncate();

CREATE TRIGGER reject_historical_pool_truncate
BEFORE TRUNCATE
ON lottery.historical_profile_pools
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.reject_historical_profile_truncate();

CREATE TRIGGER reject_historical_session_truncate
BEFORE TRUNCATE
ON lottery.historical_profile_sessions
FOR EACH STATEMENT
EXECUTE FUNCTION lottery.reject_historical_profile_truncate();

-- Idempotent profile sealing API.

CREATE FUNCTION lottery.seal_historical_profile(
    target_profile bigint
)
RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    profile_status text;
BEGIN
    PERFORM lottery.lock_historical_write();

    SELECT lifecycle_status
    INTO profile_status
    FROM lottery.historical_validation_profiles
    WHERE id = target_profile
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical profile does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF profile_status = 'draft' THEN
        UPDATE lottery.historical_validation_profiles
        SET lifecycle_status = 'sealed'
        WHERE id = target_profile;
    END IF;

    RETURN target_profile;
END;
$$;



-- P10B.3A.6C.3
-- Relational structural validation and profile resolution.
-- These functions do not publish results or assign verified rules.

CREATE FUNCTION lottery.validate_revision_against_profile(
    target_revision bigint,
    target_profile bigint
)
RETURNS void
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    profile_row lottery.historical_validation_profiles%ROWTYPE;
    revision_row record;
    pool_row record;
    number_summary record;
    has_bonus boolean;
    canonical_bonus_state text;
BEGIN
    SELECT *
    INTO profile_row
    FROM lottery.historical_validation_profiles
    WHERE id = target_profile;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical profile does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF profile_row.lifecycle_status <> 'sealed' THEN
        RAISE EXCEPTION 'Historical profile must be sealed'
            USING ERRCODE = '23514';
    END IF;

    SELECT
        r.id,
        r.game_id,
        r.bonus_status,
        d.draw_period
    INTO revision_row
    FROM lottery.draw_revisions r
    JOIN lottery.draws d
      ON d.id = r.draw_id
     AND d.game_id = r.game_id
    WHERE r.id = target_revision;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical revision does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF revision_row.game_id <> profile_row.game_id THEN
        RAISE EXCEPTION 'Historical profile game mismatch'
            USING ERRCODE = '23514';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM lottery.historical_profile_sessions
        WHERE profile_id = target_profile
          AND code = revision_row.draw_period
    ) THEN
        RAISE EXCEPTION 'Unsupported historical profile session'
            USING ERRCODE = '23514';
    END IF;

    canonical_bonus_state :=
        CASE revision_row.bonus_status
            WHEN 'unknown' THEN 'unknown'
            WHEN 'not_applicable' THEN 'not_applicable'
            WHEN 'official' THEN 'present'
            WHEN 'reconciled' THEN 'present'
            ELSE NULL
        END;

    IF canonical_bonus_state IS NULL
       OR (
           canonical_bonus_state = 'unknown'
           AND NOT profile_row.allows_unknown_bonus
       )
       OR (
           canonical_bonus_state = 'not_applicable'
           AND NOT profile_row.allows_not_applicable_bonus
       )
       OR (
           canonical_bonus_state = 'present'
           AND NOT profile_row.allows_present_bonus
       )
    THEN
        RAISE EXCEPTION 'Unsupported historical profile bonus state'
            USING ERRCODE = '23514';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM lottery.draw_numbers n
        WHERE n.revision_id = target_revision
          AND NOT EXISTS (
              SELECT 1
              FROM lottery.historical_profile_pools p
              WHERE p.profile_id = target_profile
                AND p.code = n.pool_code
          )
    ) THEN
        RAISE EXCEPTION 'Unknown historical result pool'
            USING ERRCODE = '23514';
    END IF;

    FOR pool_row IN
        SELECT *
        FROM lottery.historical_profile_pools
        WHERE profile_id = target_profile
        ORDER BY code
    LOOP
        SELECT
            count(*) AS actual_count,
            count(DISTINCT number_value) AS distinct_count,
            min(number_value) AS minimum_value,
            max(number_value) AS maximum_value,
            min(position) AS first_position,
            max(position) AS last_position,
            count(DISTINCT position) AS distinct_positions,
            count(*) FILTER (
                WHERE number_role <> pool_row.number_role
            ) AS wrong_roles
        INTO number_summary
        FROM lottery.draw_numbers
        WHERE revision_id = target_revision
          AND pool_code = pool_row.code;

        IF number_summary.actual_count = 0
           AND NOT pool_row.is_required
        THEN
            CONTINUE;
        END IF;

        IF number_summary.actual_count <>
           pool_row.selection_count
        THEN
            RAISE EXCEPTION
                'Historical pool % expected % numbers, received %',
                pool_row.code,
                pool_row.selection_count,
                number_summary.actual_count
                USING ERRCODE = '23514';
        END IF;

        IF number_summary.wrong_roles <> 0 THEN
            RAISE EXCEPTION 'Historical pool role mismatch'
                USING ERRCODE = '23514';
        END IF;

        IF number_summary.minimum_value <
           pool_row.minimum_number
           OR number_summary.maximum_value >
              pool_row.maximum_number
        THEN
            RAISE EXCEPTION 'Number outside historical profile range'
                USING ERRCODE = '23514';
        END IF;

        IF NOT pool_row.allow_duplicates
           AND number_summary.distinct_count <>
               number_summary.actual_count
        THEN
            RAISE EXCEPTION 'Duplicate historical number prohibited'
                USING ERRCODE = '23514';
        END IF;

        IF number_summary.first_position <> 1
           OR number_summary.last_position <>
              number_summary.actual_count
           OR number_summary.distinct_positions <>
              number_summary.actual_count
        THEN
            RAISE EXCEPTION 'Invalid historical pool positions'
                USING ERRCODE = '23514';
        END IF;
    END LOOP;

    SELECT EXISTS (
        SELECT 1
        FROM lottery.draw_numbers
        WHERE revision_id = target_revision
          AND number_role = 'bonus'
    )
    INTO has_bonus;

    IF has_bonus IS DISTINCT FROM (
        canonical_bonus_state = 'present'
    ) THEN
        RAISE EXCEPTION 'Historical bonus presence mismatch'
            USING ERRCODE = '23514';
    END IF;
END;
$$;

CREATE FUNCTION lottery.compatible_historical_profiles(
    target_revision bigint
)
RETURNS SETOF bigint
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    target_game bigint;
    candidate_id bigint;
BEGIN
    SELECT game_id
    INTO target_game
    FROM lottery.draw_revisions
    WHERE id = target_revision;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical revision does not exist'
            USING ERRCODE = '23503';
    END IF;

    FOR candidate_id IN
        SELECT id
        FROM lottery.historical_validation_profiles
        WHERE game_id = target_game
          AND lifecycle_status = 'sealed'
          AND evidence_level = 'observed_structure'
        ORDER BY id
    LOOP
        BEGIN
            PERFORM lottery.validate_revision_against_profile(
                target_revision,
                candidate_id
            );

            RETURN NEXT candidate_id;

        EXCEPTION
            WHEN check_violation THEN
                -- An incompatible profile is not a match.
                NULL;
        END;
    END LOOP;
END;
$$;

CREATE FUNCTION lottery.resolve_historical_profile(
    target_revision bigint
)
RETURNS bigint
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    matches bigint[];
BEGIN
    SELECT array_agg(profile_id ORDER BY profile_id)
    INTO matches
    FROM lottery.compatible_historical_profiles(
        target_revision
    ) AS candidate(profile_id);

    IF COALESCE(cardinality(matches), 0) = 0 THEN
        RAISE EXCEPTION 'No compatible historical profile'
            USING ERRCODE = '23514';
    END IF;

    IF cardinality(matches) <> 1 THEN
        RAISE EXCEPTION 'Ambiguous historical profile'
            USING ERRCODE = '23514';
    END IF;

    RETURN matches[1];
END;
$$;

COMMENT ON FUNCTION lottery.validate_revision_against_profile(
    bigint, bigint
) IS
    'Structural validation only; does not establish verified historical rules.';

COMMENT ON FUNCTION lottery.resolve_historical_profile(bigint) IS
    'Resolve one compatible sealed observed profile; exclude synthetic profiles.';



-- P10B.3A.6C.4A
-- Bind historical structural evidence to published revisions.
-- Structural validation is not a verified historical rule claim.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM lottery.draw_revisions
    ) THEN
        RAISE EXCEPTION
            'Profile binding migration requires empty revision inventory';
    END IF;
END;
$$;

ALTER TABLE lottery.draw_revisions
    ADD COLUMN historical_profile_id bigint;

ALTER TABLE lottery.draw_revisions
    ADD CONSTRAINT draw_revision_historical_profile_fk
    FOREIGN KEY (historical_profile_id, game_id)
    REFERENCES lottery.historical_validation_profiles(id, game_id);

ALTER TABLE lottery.draw_revisions
    ADD CONSTRAINT draw_revision_validation_basis_exclusive
    CHECK (
        historical_profile_id IS NULL
        OR (
            rule_version_id IS NULL
            AND draw_session_id IS NULL
        )
    );

CREATE INDEX draw_revisions_historical_profile_idx
    ON lottery.draw_revisions(historical_profile_id)
    WHERE historical_profile_id IS NOT NULL;

COMMENT ON COLUMN lottery.draw_revisions.historical_profile_id IS
    'Immutable structural validation basis after publication; not a verified rule assignment.';

-- Drafts may remain incomplete while being assembled.
-- A selected profile must nevertheless be sealed and observed.

CREATE FUNCTION lottery.guard_revision_profile_binding()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    profile_row record;
BEGIN
    IF NEW.historical_profile_id IS NULL THEN
        RETURN NEW;
    END IF;

    SELECT game_id, lifecycle_status, evidence_level
    INTO profile_row
    FROM lottery.historical_validation_profiles
    WHERE id = NEW.historical_profile_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical profile does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF profile_row.game_id <> NEW.game_id THEN
        RAISE EXCEPTION 'Historical profile game mismatch'
            USING ERRCODE = '23514';
    END IF;

    IF profile_row.lifecycle_status <> 'sealed' THEN
        RAISE EXCEPTION 'Historical profile must be sealed'
            USING ERRCODE = '23514';
    END IF;

    IF profile_row.evidence_level <> 'observed_structure' THEN
        RAISE EXCEPTION 'Synthetic profile cannot bind historical revision'
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER b_guard_revision_profile_binding
BEFORE INSERT OR UPDATE
ON lottery.draw_revisions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_revision_profile_binding();

-- Publication requires exactly one defensible validation basis.
-- Existing rule validation and checksum guards remain active.

CREATE FUNCTION lottery.guard_publication_validation_basis()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    resolved_profile bigint;
    rule_verified_at timestamptz;
BEGIN
    IF OLD.publication_status <> 'draft'
       OR NEW.publication_status <> 'published'
    THEN
        RETURN NEW;
    END IF;

    PERFORM lottery.lock_historical_write();

    IF OLD.rule_version_id IS NOT NULL THEN
        IF OLD.historical_profile_id IS NOT NULL THEN
            RAISE EXCEPTION 'Conflicting historical validation bases'
                USING ERRCODE = '23514';
        END IF;

        SELECT verified_at
        INTO rule_verified_at
        FROM lottery.game_rule_versions
        WHERE id = OLD.rule_version_id;

        IF NOT FOUND OR rule_verified_at IS NULL THEN
            RAISE EXCEPTION 'Publication requires a verified rule version'
                USING ERRCODE = '23514';
        END IF;

        IF OLD.draw_session_id IS NULL THEN
            RAISE EXCEPTION 'Rule-based publication requires a session'
                USING ERRCODE = '23514';
        END IF;

        -- Existing publication triggers validate rule content,
        -- effective dates, session identity and checksums.

        RETURN NEW;
    END IF;

    IF OLD.historical_profile_id IS NULL THEN
        RAISE EXCEPTION 'Publication requires a historical validation basis'
            USING ERRCODE = '23514';
    END IF;

    resolved_profile :=
        lottery.resolve_historical_profile(OLD.id);

    IF resolved_profile IS DISTINCT FROM OLD.historical_profile_id THEN
        RAISE EXCEPTION 'Bound historical profile does not match resolved profile'
            USING ERRCODE = '23514';
    END IF;

    PERFORM lottery.validate_revision_against_profile(
        OLD.id,
        OLD.historical_profile_id
    );

    RETURN NEW;
END;
$$;

CREATE TRIGGER c_guard_publication_validation_basis
BEFORE UPDATE
ON lottery.draw_revisions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_publication_validation_basis();

-- Explicit binding API. Resolution and assignment occur
-- under the existing transaction-scoped advisory lock.

CREATE FUNCTION lottery.bind_historical_profile(
    target_revision bigint
)
RETURNS bigint
LANGUAGE plpgsql
AS $$
DECLARE
    revision_row record;
    resolved_profile bigint;
BEGIN
    PERFORM lottery.lock_historical_write();

    SELECT
        publication_status,
        rule_version_id,
        historical_profile_id
    INTO revision_row
    FROM lottery.draw_revisions
    WHERE id = target_revision
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Historical revision does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF revision_row.publication_status = 'published' THEN
        IF revision_row.historical_profile_id IS NULL THEN
            RAISE EXCEPTION 'Published revision uses a different validation basis'
                USING ERRCODE = '23514';
        END IF;

        RETURN revision_row.historical_profile_id;
    END IF;

    IF revision_row.rule_version_id IS NOT NULL THEN
        RAISE EXCEPTION 'Rule-based revision cannot bind an observed profile'
            USING ERRCODE = '23514';
    END IF;

    resolved_profile :=
        lottery.resolve_historical_profile(target_revision);

    IF revision_row.historical_profile_id
       IS DISTINCT FROM resolved_profile
    THEN
        UPDATE lottery.draw_revisions
        SET historical_profile_id = resolved_profile
        WHERE id = target_revision;
    END IF;

    RETURN resolved_profile;
END;
$$;

-- Sealed profiles must retain their game and jurisdiction
-- identities even before the first historical draw exists.

CREATE FUNCTION lottery.guard_sealed_profile_catalog_identity()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_TABLE_NAME = 'games' THEN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.code IS NOT DISTINCT FROM OLD.code
               AND NEW.jurisdiction_id
                   IS NOT DISTINCT FROM OLD.jurisdiction_id
            THEN
                RETURN NEW;
            END IF;
        END IF;

        IF EXISTS (
            SELECT 1
            FROM lottery.historical_validation_profiles p
            WHERE p.game_id = OLD.id
              AND p.lifecycle_status = 'sealed'
        ) THEN
            RAISE EXCEPTION 'Sealed profile game identity is immutable'
                USING ERRCODE = '23514';
        END IF;

    ELSIF TG_TABLE_NAME = 'jurisdictions' THEN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.code IS NOT DISTINCT FROM OLD.code THEN
                RETURN NEW;
            END IF;
        END IF;

        IF EXISTS (
            SELECT 1
            FROM lottery.historical_validation_profiles p
            JOIN lottery.games g ON g.id = p.game_id
            WHERE g.jurisdiction_id = OLD.id
              AND p.lifecycle_status = 'sealed'
        ) THEN
            RAISE EXCEPTION 'Sealed profile jurisdiction identity is immutable'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER guard_sealed_profile_game_identity
BEFORE UPDATE OR DELETE
ON lottery.games
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_sealed_profile_catalog_identity();

CREATE TRIGGER guard_sealed_profile_jurisdiction_identity
BEFORE UPDATE OR DELETE
ON lottery.jurisdictions
FOR EACH ROW
EXECUTE FUNCTION lottery.guard_sealed_profile_catalog_identity();
