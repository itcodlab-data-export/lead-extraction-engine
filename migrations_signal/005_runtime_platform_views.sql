-- 005 (forward): platform-level read functions for the runtime (watchdog, fair queue, admin health, dev console).
-- They run as signal_lock_mgr (SECURITY DEFINER, pinned search_path) and return only ids/counters - never PII.
ALTER POLICY tenant_isolation ON campaigns
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');
ALTER POLICY tenant_isolation ON worker_leases
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');
ALTER POLICY tenant_isolation ON connector_runs
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');
GRANT SELECT ON worker_leases, connector_runs TO signal_lock_mgr;
GRANT SELECT ON schema_migrations TO signal_lock_mgr;

CREATE FUNCTION list_expired_leases(p_limit INT) RETURNS TABLE (tenant_id UUID, campaign_id UUID, fencing_token BIGINT, state TEXT)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT l.tenant_id, l.campaign_id, c.fencing_token, c.state FROM worker_leases l JOIN campaigns c ON c.id = l.campaign_id
   WHERE l.lease_expires_at < now() AND c.state IN ('RUNNING','PAUSE_REQUESTED') ORDER BY l.lease_expires_at LIMIT LEAST(p_limit, 500)
$$;
CREATE FUNCTION list_queued_campaigns(p_limit INT) RETURNS TABLE (tenant_id UUID, campaign_id UUID, fencing_token BIGINT)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT c.tenant_id, c.id, c.fencing_token FROM campaigns c WHERE c.state = 'QUEUED' ORDER BY c.updated_at LIMIT LEAST(p_limit, 1000)
$$;
CREATE FUNCTION connector_health_24h() RETURNS TABLE (connector_name TEXT, runs BIGINT, done BIGINT, failed BIGINT, blocked BIGINT, rate_limited BIGINT)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT r.connector_name, count(*), count(*) FILTER (WHERE r.status = 'DONE'), count(*) FILTER (WHERE r.status = 'FAILED'),
         count(*) FILTER (WHERE r.status = 'BLOCKED_SOURCE'), count(*) FILTER (WHERE r.status = 'RATE_LIMITED')
    FROM connector_runs r WHERE r.created_at > now() - interval '24 hours' GROUP BY r.connector_name ORDER BY 1
$$;
CREATE FUNCTION schema_revision() RETURNS TEXT
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$ SELECT max(version) FROM schema_migrations $$;

GRANT CREATE ON SCHEMA public TO signal_lock_mgr;   -- ownership transfer only; revoked below
ALTER FUNCTION list_expired_leases(INT) OWNER TO signal_lock_mgr;
ALTER FUNCTION list_queued_campaigns(INT) OWNER TO signal_lock_mgr;
ALTER FUNCTION connector_health_24h() OWNER TO signal_lock_mgr;
ALTER FUNCTION schema_revision() OWNER TO signal_lock_mgr;
REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;
REVOKE ALL ON FUNCTION list_expired_leases(INT), list_queued_campaigns(INT), connector_health_24h(), schema_revision() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION list_expired_leases(INT), list_queued_campaigns(INT), connector_health_24h(), schema_revision() TO signal_app;

-- Lock status for the CRM detail sheet (countdowns). Caller's own locks only; returns timestamps, never identifiers.
CREATE FUNCTION my_lock_status(p_tenant_id UUID, p_industry_id SMALLINT, p_id_hmacs TEXT[])
RETURNS TABLE (locked_until TIMESTAMPTZ, idle_release_at TIMESTAMPTZ, won_shield_until TIMESTAMPTZ, engaged_at TIMESTAMPTZ)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
BEGIN
  PERFORM signal_assert_tenant(p_tenant_id);
  RETURN QUERY SELECT max(l.locked_until), min(l.idle_release_at), max(l.won_shield_until), min(l.engaged_at) FROM industry_lead_locks l
   WHERE l.industry_id = p_industry_id AND l.id_hmac = ANY(p_id_hmacs) AND l.locked_by_tenant_id = p_tenant_id
     AND l.released_at IS NULL AND l.locked_until > now();
END $$;
GRANT CREATE ON SCHEMA public TO signal_lock_mgr;
ALTER FUNCTION my_lock_status(UUID, SMALLINT, TEXT[]) OWNER TO signal_lock_mgr;
REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;
REVOKE ALL ON FUNCTION my_lock_status(UUID, SMALLINT, TEXT[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION my_lock_status(UUID, SMALLINT, TEXT[]) TO signal_app;
