SELECT lottery.lock_historical_write();
LOCK TABLE ingestion.draw_source_records IN SHARE ROW EXCLUSIVE MODE;
CREATE FUNCTION ingestion.require_running_observation_batch_v1()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch_status text;
BEGIN
    PERFORM lottery.lock_historical_write();
    SELECT status INTO batch_status FROM ingestion.import_batches
    WHERE id = NEW.batch_id FOR UPDATE;
    IF NOT FOUND OR batch_status IS DISTINCT FROM 'running' THEN
        RAISE EXCEPTION 'New observations require a running import batch'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER source_observation_running_batch_v1
BEFORE INSERT ON ingestion.draw_source_records
FOR EACH ROW EXECUTE FUNCTION ingestion.require_running_observation_batch_v1();
