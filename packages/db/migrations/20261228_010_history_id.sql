-- The database gives a history row its number. With a chosen, very high one, a row would stay the last one for ever,
-- and nothing could be written after it.
REVOKE INSERT ON audit_log FROM tradeflow_app;
GRANT INSERT (company_id, batch_id, user_id, actor, action, before, after, at, prev_hash, hash) ON audit_log TO tradeflow_app;
