-- 001: roles, tenants, quotas, users, permissions, blocklist, audit, incidents + fail-closed RLS (standard PostgreSQL 16).
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'signal_app') THEN
    CREATE ROLE signal_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'signal_lock_mgr') THEN
    CREATE ROLE signal_lock_mgr NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
  END IF;
END $$;
GRANT signal_lock_mgr TO CURRENT_USER;  -- migrator may hand object ownership to the lock manager
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM signal_app;
GRANT USAGE ON SCHEMA public TO signal_app, signal_lock_mgr;

CREATE FUNCTION signal_reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'append-only table %: % not allowed', TG_TABLE_NAME, TG_OP USING ERRCODE = 'insufficient_privilege'; END $$;

CREATE TABLE industries (
  id SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9_]+$'),
  name TEXT NOT NULL
);
INSERT INTO industries (slug, name) VALUES
 ('real_estate','Real Estate'), ('toy_manufacturing','Toy Manufacturing'), ('hospitality','Hospitality'),
 ('shopify_d2c','Shopify D2C'), ('saas_b2b','SaaS B2B'), ('healthcare','Healthcare'), ('education','Education'),
 ('home_services','Home Services'), ('finance','Finance'), ('agency_marketing','Agency & Marketing'), ('other','Other');

CREATE TABLE tenants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  primary_industry_id SMALLINT NOT NULL REFERENCES industries(id),
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE tenant_quotas (
  tenant_id UUID PRIMARY KEY REFERENCES tenants(id),
  max_concurrent_campaigns INT NOT NULL DEFAULT 3 CHECK (max_concurrent_campaigns >= 0),
  max_browser_slots INT NOT NULL DEFAULT 2 CHECK (max_browser_slots >= 0),
  daily_credit_cap BIGINT NOT NULL DEFAULT 1000 CHECK (daily_credit_cap >= 0),
  daily_lock_quota INT NOT NULL DEFAULT 500 CHECK (daily_lock_quota >= 0),
  max_won_shields_per_30d INT NOT NULL DEFAULT 10 CHECK (max_won_shields_per_30d >= 0),
  tier TEXT NOT NULL DEFAULT 'FREE' CHECK (tier IN ('FREE','STARTER','PRO','ENTERPRISE'))
);
CREATE TABLE users (
  id UUID NOT NULL DEFAULT gen_random_uuid(),
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  login TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('SUPER_ADMIN','TENANT_ADMIN','MEMBER')),
  password_hash TEXT,
  auth_subject TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (id), UNIQUE (tenant_id, id), UNIQUE (tenant_id, login),
  CHECK (password_hash IS NOT NULL OR auth_subject IS NOT NULL)
);
CREATE TABLE source_permissions (
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  connector_name TEXT NOT NULL CHECK (connector_name ~ '^[a-z0-9_]+$'),
  enabled BOOLEAN NOT NULL DEFAULT false,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, connector_name)
);
CREATE TABLE tenant_blocklist (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  category TEXT NOT NULL CHECK (category IN ('SELF_DOMAIN','STAFF','CLIENT','COMPETITOR')),
  match_type TEXT NOT NULL CHECK (match_type IN ('DOMAIN','EMAIL_HMAC','PHONE_HMAC')),
  value TEXT NOT NULL CHECK (length(value) BETWEEN 1 AND 255),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, match_type, value)
);
CREATE TABLE admin_audit_log (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID REFERENCES tenants(id),
  actor_user_id UUID,
  action TEXT NOT NULL,
  detail JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(detail) = 'object' AND octet_length(detail::text) <= 2048),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TRIGGER admin_audit_log_append_only BEFORE UPDATE OR DELETE ON admin_audit_log
  FOR EACH ROW EXECUTE FUNCTION signal_reject_mutation();
CREATE TABLE dev_incidents (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  severity TEXT NOT NULL CHECK (severity IN ('INFO','WARN','ERROR','CRITICAL')),
  code TEXT NOT NULL,
  message TEXT NOT NULL CHECK (length(message) <= 500),
  sig_ids TEXT[] NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  resolved_at TIMESTAMPTZ
);

-- RLS: fail closed. Empty / unset tenant context => NULL => no rows.
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY; ALTER TABLE tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_read ON tenants FOR SELECT USING (
  id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
  OR current_setting('app.actor_role', true) = 'SUPER_ADMIN');
CREATE POLICY tenant_admin_insert ON tenants FOR INSERT WITH CHECK (
  current_setting('app.actor_role', true) = 'SUPER_ADMIN' AND id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
CREATE POLICY tenant_admin_update ON tenants FOR UPDATE USING (current_setting('app.actor_role', true) = 'SUPER_ADMIN')
  WITH CHECK (current_setting('app.actor_role', true) = 'SUPER_ADMIN');

ALTER TABLE tenant_quotas ENABLE ROW LEVEL SECURITY; ALTER TABLE tenant_quotas FORCE ROW LEVEL SECURITY;
CREATE POLICY quota_read ON tenant_quotas FOR SELECT USING (
  tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
  OR current_setting('app.actor_role', true) = 'SUPER_ADMIN');
CREATE POLICY quota_admin_write ON tenant_quotas FOR ALL
  USING (current_setting('app.actor_role', true) = 'SUPER_ADMIN' AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
  WITH CHECK (current_setting('app.actor_role', true) = 'SUPER_ADMIN' AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);

DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['users','source_permissions','tenant_blocklist','admin_audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$, t);
  END LOOP;
END $$;

GRANT SELECT ON industries TO signal_app, signal_lock_mgr;
GRANT SELECT, INSERT, UPDATE ON tenants TO signal_app;
GRANT SELECT, INSERT, UPDATE ON tenant_quotas TO signal_app;
GRANT SELECT ON tenant_quotas TO signal_lock_mgr;
GRANT SELECT, INSERT, UPDATE, DELETE ON users, source_permissions, tenant_blocklist TO signal_app;
GRANT SELECT, INSERT ON admin_audit_log TO signal_app;
GRANT SELECT, INSERT, UPDATE ON dev_incidents TO signal_app;
