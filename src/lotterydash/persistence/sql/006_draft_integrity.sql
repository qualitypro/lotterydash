-- LotteryDash P09C.5B
-- Independent draft concurrency and integrity.
-- Existing drafts require explicit reconciliation.

LOCK TABLE workspace.drafts IN ACCESS EXCLUSIVE MODE;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM workspace.drafts
    ) THEN
        RAISE EXCEPTION
            'Existing drafts require explicit migration reconciliation';
    END IF;
END
$$;

ALTER TABLE workspace.drafts
    ALTER COLUMN base_revision SET NOT NULL,
    ADD COLUMN base_lock_version BIGINT NOT NULL,
    ADD COLUMN lock_version BIGINT NOT NULL DEFAULT 1,
    ADD COLUMN document_checksum CHAR(64) NOT NULL,

    ADD CONSTRAINT drafts_base_revision_positive
        CHECK (base_revision > 0),

    ADD CONSTRAINT drafts_base_lock_nonnegative
        CHECK (base_lock_version >= 0),

    ADD CONSTRAINT drafts_lock_positive
        CHECK (lock_version > 0),

    ADD CONSTRAINT drafts_checksum_format
        CHECK (document_checksum ~ '^[0-9a-f]{64}$'),

    ADD CONSTRAINT drafts_key_valid
        CHECK (
            draft_key = btrim(draft_key)
            AND char_length(draft_key) BETWEEN 1 AND 120
        );

CREATE FUNCTION workspace.validate_draft_write()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    head RECORD;
BEGIN
    SELECT status, current_revision, lock_version
      INTO head
      FROM workspace.projects
     WHERE id = NEW.project_id
       FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Draft project does not exist'
            USING ERRCODE = '23503';
    END IF;

    IF head.status <> 'active' THEN
        RAISE EXCEPTION 'Archived project rejects draft writes'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.base_revision IS DISTINCT FROM head.current_revision
       OR NEW.base_lock_version IS DISTINCT FROM head.lock_version
    THEN
        RAISE EXCEPTION 'Draft base does not match project head'
            USING ERRCODE = '23514';
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NEW.lock_version <> 1 THEN
            RAISE EXCEPTION 'Initial draft lock must equal one'
                USING ERRCODE = '23514';
        END IF;
    ELSE
        IF NEW.id IS DISTINCT FROM OLD.id
           OR NEW.project_id IS DISTINCT FROM OLD.project_id
           OR NEW.draft_key IS DISTINCT FROM OLD.draft_key
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
        THEN
            RAISE EXCEPTION 'Draft identity is immutable'
                USING ERRCODE = '23514';
        END IF;

        IF NEW.base_revision IS DISTINCT FROM OLD.base_revision
           OR NEW.base_lock_version IS DISTINCT FROM OLD.base_lock_version
        THEN
            RAISE EXCEPTION 'Draft base is immutable; recover separately'
                USING ERRCODE = '23514';
        END IF;

        IF NEW.lock_version <> OLD.lock_version + 1 THEN
            RAISE EXCEPTION 'Draft lock must advance by one'
                USING ERRCODE = '23514';
        END IF;
    END IF;

    RETURN NEW;
END
$$;

CREATE TRIGGER drafts_validate_write
BEFORE INSERT OR UPDATE ON workspace.drafts
FOR EACH ROW
EXECUTE FUNCTION workspace.validate_draft_write();
