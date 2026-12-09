-- 006 (forward): Phase 2-4 - Meta Lead Ads + CAPI, signal catalog + AI judgements + learning, mail vault, WhatsApp, unified DNC.
CREATE TABLE meta_pages (page_id TEXT PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE meta_lead_events (
  tenant_id UUID NOT NULL REFERENCES tenants(id), leadgen_id TEXT NOT NULL, page_id TEXT NOT NULL, form_id TEXT,
  contact_id UUID, received_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (tenant_id, leadgen_id));
CREATE TABLE capi_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants(id), contact_id UUID NOT NULL,
  event_name TEXT NOT NULL, event_id TEXT NOT NULL, payload JSONB NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','SENT','FAILED')), attempts INT NOT NULL DEFAULT 0,
  receipt JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ, UNIQUE (tenant_id, event_id));

CREATE TABLE signal_catalog (
  id TEXT PRIMARY KEY CHECK (id ~ '^[a-z0-9_]+\.[a-z0-9_]+$'), category TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL,
  params_schema JSONB NOT NULL DEFAULT '{}', version INT NOT NULL DEFAULT 1, updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE ai_judgements (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants(id), item_ref TEXT NOT NULL,
  model_version TEXT NOT NULL, prompt_version TEXT NOT NULL, verdict TEXT NOT NULL CHECK (verdict IN ('ACCEPT','REJECT','NEEDS_REVIEW')),
  score NUMERIC(4,3) CHECK (score BETWEEN 0 AND 1), flags TEXT[] NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE learning_benchmarks (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, industry_id SMALLINT NOT NULL REFERENCES industries(id), metric TEXT NOT NULL,
  value NUMERIC(6,5) NOT NULL CHECK (value BETWEEN 0 AND 1), k_tenants INT NOT NULL CHECK (k_tenants >= 5),
  max_tenant_influence NUMERIC(4,3) NOT NULL CHECK (max_tenant_influence <= 0.15), computed_at TIMESTAMPTZ NOT NULL DEFAULT now());

CREATE TABLE mail_vault (
  tenant_id UUID PRIMARY KEY REFERENCES tenants(id), smtp_host TEXT NOT NULL, smtp_port INT NOT NULL CHECK (smtp_port IN (25, 465, 587, 2525)),
  username TEXT NOT NULL, secret_ciphertext BYTEA NOT NULL, from_domain TEXT NOT NULL, dns_check JSONB NOT NULL DEFAULT '{}',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE whatsapp_accounts (
  tenant_id UUID PRIMARY KEY REFERENCES tenants(id), phone_number_id TEXT NOT NULL, waba_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'CONNECTED' CHECK (status IN ('CONNECTED','DISCONNECTED')), connected_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE dnc_entries (
  tenant_id UUID NOT NULL REFERENCES tenants(id), id_hmac TEXT NOT NULL CHECK (id_hmac ~ '^[0-9a-f]{64}$'),
  channel TEXT NOT NULL CHECK (channel IN ('EMAIL','WHATSAPP','ALL')), reason TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id_hmac));

DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['meta_lead_events','capi_events','ai_judgements','mail_vault','whatsapp_accounts','dnc_entries'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$, t);
  END LOOP;
END $$;
-- Learning reads only counters across tenants, through definer functions below.
ALTER POLICY tenant_isolation ON contacts
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');
ALTER POLICY tenant_isolation ON campaign_deliveries
  USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid OR current_user = 'signal_lock_mgr');

CREATE FUNCTION tenant_for_meta_page(p_page_id TEXT) RETURNS UUID
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$ SELECT tenant_id FROM meta_pages WHERE page_id = p_page_id $$;
CREATE FUNCTION learning_tenant_stats(p_days INT) RETURNS TABLE (tenant_id UUID, industry_id SMALLINT, delivered BIGINT, contacted BIGINT, won BIGINT)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT c.tenant_id, c.industry_id, count(DISTINCT d.contact_id),
         count(DISTINCT c.id) FILTER (WHERE c.crm_stage IN ('Contacted','Qualified','Won')),
         count(DISTINCT c.id) FILTER (WHERE c.crm_stage = 'Won')
    FROM campaign_deliveries d JOIN contacts c ON c.id = d.contact_id
   WHERE d.delivered_at > now() - make_interval(days => p_days) AND c.industry_id IS NOT NULL AND NOT c.is_erased
   GROUP BY c.tenant_id, c.industry_id
$$;
GRANT SELECT ON meta_pages TO signal_lock_mgr;
GRANT CREATE ON SCHEMA public TO signal_lock_mgr;   -- ownership transfer only; revoked below
ALTER FUNCTION tenant_for_meta_page(TEXT) OWNER TO signal_lock_mgr;
ALTER FUNCTION learning_tenant_stats(INT) OWNER TO signal_lock_mgr;
REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;
REVOKE ALL ON FUNCTION tenant_for_meta_page(TEXT), learning_tenant_stats(INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tenant_for_meta_page(TEXT), learning_tenant_stats(INT) TO signal_app;

GRANT SELECT, INSERT ON meta_pages TO signal_app;
GRANT SELECT, INSERT ON meta_lead_events TO signal_app;
GRANT SELECT, INSERT, UPDATE ON capi_events TO signal_app;
GRANT SELECT, INSERT, UPDATE ON signal_catalog TO signal_app;
GRANT SELECT, INSERT ON ai_judgements TO signal_app;
GRANT SELECT, INSERT, DELETE ON learning_benchmarks TO signal_app;
-- Write-only secret: the runtime role can write the ciphertext but can never read it back (column privileges).
GRANT INSERT, UPDATE ON mail_vault TO signal_app;
GRANT SELECT (tenant_id, smtp_host, smtp_port, username, from_domain, dns_check, updated_at) ON mail_vault TO signal_app;
GRANT SELECT, INSERT, UPDATE ON whatsapp_accounts TO signal_app;
GRANT SELECT, INSERT ON dnc_entries TO signal_app;
