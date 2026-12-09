-- 004: zero-PII event journal (DB-enforced), transactional outbox, erasure tombstones.
CREATE TABLE campaign_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  campaign_id UUID,
  event_type TEXT NOT NULL CHECK (event_type ~ '^[a-z0-9_.]{1,64}$'),
  metadata_json JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT events_meta_object CHECK (jsonb_typeof(metadata_json) = 'object'),
  CONSTRAINT events_meta_size CHECK (octet_length(metadata_json::text) <= 2048),
  CONSTRAINT events_meta_no_pii_keys CHECK (NOT (metadata_json ?| ARRAY['email','phone','full_name','first_name','last_name',
    'name','address','mobile','whatsapp','email_norm','phone_e164','profile_url'])),
  CONSTRAINT events_meta_no_email_values CHECK (metadata_json::text !~* '[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}'),
  CONSTRAINT events_meta_no_phone_values CHECK (metadata_json::text !~ '\+[1-9][0-9]{9,14}'),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id)
);
CREATE INDEX campaign_events_stream ON campaign_events (tenant_id, campaign_id, id);
CREATE TRIGGER campaign_events_append_only BEFORE UPDATE OR DELETE ON campaign_events
  FOR EACH ROW EXECUTE FUNCTION signal_reject_mutation();

CREATE TABLE event_outbox (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  topic TEXT NOT NULL CHECK (topic ~ '^[a-z0-9_.]{1,64}$'),
  payload JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(payload) = 'object'),
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','PUBLISHED','DEAD')),
  attempts INT NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  published_at TIMESTAMPTZ
);
CREATE INDEX event_outbox_pending ON event_outbox (id) WHERE status = 'PENDING';

CREATE TABLE erasure_tombstones (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  hmac_digest TEXT NOT NULL CHECK (hmac_digest ~ '^[0-9a-f]{64}$'),
  key_version INT NOT NULL CHECK (key_version >= 1),
  entity_type TEXT NOT NULL CHECK (entity_type IN ('EMAIL','PHONE','PROFILE','CONTACT')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, hmac_digest, key_version)
);
CREATE TRIGGER erasure_tombstones_append_only BEFORE UPDATE OR DELETE ON erasure_tombstones
  FOR EACH ROW EXECUTE FUNCTION signal_reject_mutation();

ALTER TABLE campaign_events ENABLE ROW LEVEL SECURITY; ALTER TABLE campaign_events FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON campaign_events USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
ALTER TABLE erasure_tombstones ENABLE ROW LEVEL SECURITY; ALTER TABLE erasure_tombstones FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON erasure_tombstones USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
-- Outbox: tenants see their own rows; the platform publisher works only through the definer functions below.
ALTER TABLE event_outbox ENABLE ROW LEVEL SECURITY; ALTER TABLE event_outbox FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON event_outbox
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr')
  WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');

CREATE FUNCTION outbox_fetch_pending(p_limit INT) RETURNS TABLE (id BIGINT, tenant_id UUID, topic TEXT, payload JSONB)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT o.id, o.tenant_id, o.topic, o.payload FROM event_outbox o WHERE o.status = 'PENDING' ORDER BY o.id LIMIT LEAST(p_limit, 500)
$$;
CREATE FUNCTION outbox_mark(p_ids BIGINT[], p_status TEXT) RETURNS INT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE n INT;
BEGIN
  IF p_status NOT IN ('PUBLISHED','DEAD','RETRY') THEN RAISE EXCEPTION 'bad outbox status'; END IF;
  IF p_status = 'RETRY' THEN
    UPDATE event_outbox SET attempts = attempts + 1, status = CASE WHEN attempts + 1 >= 10 THEN 'DEAD' ELSE 'PENDING' END
     WHERE id = ANY(p_ids) AND status = 'PENDING';
  ELSE
    UPDATE event_outbox SET status = p_status, published_at = now() WHERE id = ANY(p_ids) AND status = 'PENDING';
  END IF;
  GET DIAGNOSTICS n = ROW_COUNT; RETURN n;
END $$;
GRANT CREATE ON SCHEMA public TO signal_lock_mgr;   -- ownership transfer only; revoked below
ALTER TABLE event_outbox OWNER TO signal_lock_mgr;
ALTER FUNCTION outbox_fetch_pending(INT) OWNER TO signal_lock_mgr;
ALTER FUNCTION outbox_mark(BIGINT[], TEXT) OWNER TO signal_lock_mgr;
REVOKE ALL ON FUNCTION outbox_fetch_pending(INT), outbox_mark(BIGINT[], TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION outbox_fetch_pending(INT), outbox_mark(BIGINT[], TEXT) TO signal_app;
REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;

GRANT SELECT, INSERT ON campaign_events TO signal_app;                     -- append-only, zero PII (SIG-25)
GRANT SELECT, INSERT, UPDATE ON event_outbox TO signal_app;
GRANT SELECT, INSERT ON erasure_tombstones TO signal_app;                  -- append-only (SIG-26)
