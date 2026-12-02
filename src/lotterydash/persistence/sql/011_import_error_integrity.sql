SELECT lottery.lock_historical_write();
LOCK TABLE ingestion.import_errors IN SHARE ROW EXCLUSIVE MODE;
CREATE FUNCTION ingestion.enforce_import_error_integrity_v1() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE batch_status text;
BEGIN
  PERFORM lottery.lock_historical_write();
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Import diagnostics are append-only' USING ERRCODE='23514';
  END IF;
  SELECT status INTO batch_status FROM ingestion.import_batches WHERE id=NEW.batch_id FOR UPDATE;
  IF NOT FOUND OR batch_status NOT IN ('pending','running') THEN
    RAISE EXCEPTION 'Import batch does not accept diagnostics' USING ERRCODE='23514';
  END IF;
  IF NEW.error_code !~ '[^[:space:]]' OR NEW.message !~ '[^[:space:]]' OR (NEW.external_draw_id IS NOT NULL AND NEW.external_draw_id !~ '[^[:space:]]') THEN
    RAISE EXCEPTION 'Blank diagnostic field' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER import_error_integrity_v1 BEFORE INSERT OR UPDATE OR DELETE ON ingestion.import_errors FOR EACH ROW EXECUTE FUNCTION ingestion.enforce_import_error_integrity_v1();
CREATE TRIGGER import_error_no_truncate_v1 BEFORE TRUNCATE ON ingestion.import_errors FOR EACH STATEMENT EXECUTE FUNCTION ingestion.enforce_import_error_integrity_v1();
