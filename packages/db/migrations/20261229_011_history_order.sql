-- A row must follow the last one, and no hash may come twice. So nobody can add a row that blocks the next one.
ALTER TABLE audit_log ADD CONSTRAINT audit_log_hash_key UNIQUE (hash);
CREATE FUNCTION audit_log_follows_the_last_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.hash = repeat('0', 64) OR NEW.prev_hash IS DISTINCT FROM
        coalesce((SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1), repeat('0', 64)) THEN
        RAISE EXCEPTION 'audit_log: a new row must follow the last one';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER audit_log_in_order BEFORE INSERT ON audit_log
    FOR EACH ROW EXECUTE FUNCTION audit_log_follows_the_last_row();
