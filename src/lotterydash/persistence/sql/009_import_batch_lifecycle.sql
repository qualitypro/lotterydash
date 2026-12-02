-- LotteryDash historical import batch lifecycle enforcement.
--
-- Preserve previously accepted migrations.
-- Enforce the same lifecycle as ImportBatchRepository.
-- Existing batches are validated, never silently rewritten.

SELECT lottery.lock_historical_write();

LOCK TABLE ingestion.import_batches
    IN SHARE ROW EXCLUSIVE MODE;

DO $migration$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM ingestion.import_batches
        WHERE status IS NULL
           OR status NOT IN (
                'pending',
                'running',
                'completed',
                'failed',
                'cancelled'
           )
           OR created_at IS NULL
           OR (
                status IN (
                    'completed',
                    'failed',
                    'cancelled'
                )
           ) IS DISTINCT FROM (
                completed_at IS NOT NULL
           )
           OR completed_at < created_at
    ) THEN
        RAISE EXCEPTION
            'Existing import batches violate lifecycle invariants'
            USING ERRCODE = '23514';
    END IF;
END;
$migration$;

ALTER TABLE ingestion.import_batches
    ADD CONSTRAINT import_batch_completion_integrity_v1
    CHECK (
        (
            status IN (
                'completed',
                'failed',
                'cancelled'
            )
        ) = (
            completed_at IS NOT NULL
        )
        AND (
            completed_at IS NULL
            OR completed_at >= created_at
        )
    );

CREATE FUNCTION ingestion.enforce_import_batch_lifecycle_v1()
RETURNS trigger
LANGUAGE plpgsql
AS $function$
DECLARE
    eligible boolean;
BEGIN
    PERFORM lottery.lock_historical_write();

    IF TG_OP = 'INSERT' THEN

        IF NEW.status IS DISTINCT FROM 'pending'
           OR NEW.completed_at IS NOT NULL
        THEN
            RAISE EXCEPTION
                'New import batches must begin pending'
                USING ERRCODE = '23514';
        END IF;

        SELECT m.is_enabled AND s.is_active
        INTO eligible
        FROM ingestion.game_data_sources m
        JOIN ingestion.data_sources s
          ON s.id = m.source_id
        WHERE m.id = NEW.game_data_source_id
          AND m.game_id = NEW.game_id;

        IF eligible IS DISTINCT FROM TRUE THEN
            RAISE EXCEPTION
                'Import batch requires an eligible game source'
                USING ERRCODE = '23514';
        END IF;

        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN

        IF NEW.id IS DISTINCT FROM OLD.id
           OR NEW.game_data_source_id
                IS DISTINCT FROM OLD.game_data_source_id
           OR NEW.game_id IS DISTINCT FROM OLD.game_id
           OR NEW.requested_from
                IS DISTINCT FROM OLD.requested_from
           OR NEW.requested_until
                IS DISTINCT FROM OLD.requested_until
           OR NEW.artifact_sha256
                IS DISTINCT FROM OLD.artifact_sha256
           OR NEW.metadata::text
                IS DISTINCT FROM OLD.metadata::text
           OR NEW.created_at
                IS DISTINCT FROM OLD.created_at
        THEN
            RAISE EXCEPTION
                'Import batch identity and request are immutable'
                USING ERRCODE = '23514';
        END IF;

        IF NOT COALESCE(
            (
                OLD.status = 'pending'
                AND NEW.status IN (
                    'running',
                    'cancelled'
                )
            )
            OR (
                OLD.status = 'running'
                AND NEW.status IN (
                    'completed',
                    'failed',
                    'cancelled'
                )
            ),
            FALSE
        ) THEN
            RAISE EXCEPTION
                'Invalid import batch transition: % -> %',
                OLD.status,
                NEW.status
                USING ERRCODE = '23514';
        END IF;

        IF NEW.status IN (
            'completed',
            'failed',
            'cancelled'
        ) THEN

            IF NEW.completed_at IS NULL
               OR NEW.completed_at < NEW.created_at
            THEN
                RAISE EXCEPTION
                    'Terminal import batch requires a valid completion timestamp'
                    USING ERRCODE = '23514';
            END IF;

        ELSE

            IF NEW.completed_at IS NOT NULL THEN
                RAISE EXCEPTION
                    'Nonterminal import batch cannot have a completion timestamp'
                    USING ERRCODE = '23514';
            END IF;

        END IF;

        RETURN NEW;
    END IF;

    RAISE EXCEPTION
        'Unsupported import batch lifecycle operation'
        USING ERRCODE = '23514';
END;
$function$;

CREATE TRIGGER import_batch_lifecycle_v1
BEFORE INSERT OR UPDATE
ON ingestion.import_batches
FOR EACH ROW
EXECUTE FUNCTION ingestion.enforce_import_batch_lifecycle_v1();

COMMENT ON FUNCTION
    ingestion.enforce_import_batch_lifecycle_v1()
IS
    'Enforces pending creation, five legal transitions, immutable request data and completion timestamp integrity.';

COMMENT ON TRIGGER
    import_batch_lifecycle_v1
ON ingestion.import_batches
IS
    'Database enforcement of the LotteryDash import batch lifecycle.';
