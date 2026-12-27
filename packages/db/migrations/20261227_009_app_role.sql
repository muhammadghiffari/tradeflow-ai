-- The api and the worker sign in as tradeflow_app, which owns nothing. Migrations run as the owner.
DO $$
BEGIN
    CREATE ROLE tradeflow_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;  -- a role belongs to the whole server, so another database may have made it
END $$;

GRANT USAGE ON SCHEMA public TO tradeflow_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO tradeflow_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO tradeflow_app;
GRANT DELETE ON sessions TO tradeflow_app;
REVOKE INSERT, UPDATE ON schema_migrations FROM tradeflow_app;
REVOKE UPDATE ON audit_log FROM tradeflow_app;

-- for later tables; on a new database that includes the LangGraph checkpoints, which are made after these files
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO tradeflow_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO tradeflow_app;

-- The owner is stopped as well. That is against mistakes: an owner can still remove the trigger.
CREATE FUNCTION audit_log_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only: % refused', TG_OP;
END $$;
CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();
