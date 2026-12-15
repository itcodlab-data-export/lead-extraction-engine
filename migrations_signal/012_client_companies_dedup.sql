-- 012 (forward, additive, backfilled): client companies + hard per-company cross-campaign lead dedup (Hardcore Slice 1).
-- client_companies: the business a campaign works FOR (tenant-scoped). Every campaign belongs to exactly one; old campaigns are
-- backfilled from 007 clients (same id) or a per-tenant "General" company, and a BEFORE INSERT trigger fills it for any caller
-- that does not pass one, so nothing written before this file breaks.
-- company_lead_dedup_locks: one row per keyed HMAC (never raw PII) of a lead already delivered to that company: a contact
-- identifier, a canonical public permalink, or a fingerprint (B2B root domain / B2C platform+handle). Partial UNIQUE indexes make
-- Postgres itself refuse the same lead twice for the same company, across waves and campaigns; other companies are separate scopes.
-- campaign_deliveries become unique per company (not per tenant) so a second company of the same tenant may receive the same lead.
-- Every statement is guarded (IF NOT EXISTS / catalog checks / OR REPLACE) so applying this file twice is a no-op.

CREATE TABLE IF NOT EXISTS client_companies (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  industry TEXT CHECK (industry IS NULL OR length(industry) <= 80),
  primary_city TEXT CHECK (primary_city IS NULL OR length(primary_city) <= 80),
  notes TEXT CHECK (notes IS NULL OR length(notes) <= 2000),
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, name)
);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'client_companies' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE client_companies ENABLE ROW LEVEL SECURITY;
    ALTER TABLE client_companies FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON client_companies USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
  END IF;
END $$;
GRANT SELECT, INSERT, UPDATE ON client_companies TO signal_app;

-- campaigns: owning company + the goal / lifecycle columns the multi-wave runner uses (Slice 2).
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS client_company_id UUID;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS target_leads INT NOT NULL DEFAULT 100;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS lifecycle_state TEXT NOT NULL DEFAULT 'RUNNING';
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS next_resume_at TIMESTAMPTZ;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS waves_completed INT NOT NULL DEFAULT 0;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS company_duplicates_blocked INT NOT NULL DEFAULT 0;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_target_leads_chk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_target_leads_chk CHECK (target_leads BETWEEN 10 AND 1000);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_lifecycle_chk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_lifecycle_chk CHECK (lifecycle_state IN
      ('RUNNING', 'WAITING_QUOTA_AUTO_RESUME', 'COMPLETED_GOAL_MET', 'PAUSED', 'EXHAUSTED_NEEDS_BROADER_SCOPE'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_counters_chk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_counters_chk CHECK (waves_completed >= 0 AND company_duplicates_blocked >= 0);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_client_company_fk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_client_company_fk FOREIGN KEY (tenant_id, client_company_id)
      REFERENCES client_companies (tenant_id, id);
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS campaigns_client_company_idx ON campaigns (tenant_id, client_company_id);

-- Backfill (safe to repeat): 007 clients become companies with the same id; any campaign still without one gets "General";
-- old deliveries take their campaign's company. The tables are FORCE RLS, so the owner lifts FORCE only inside this one
-- atomic block to see every tenant's rows, then restores it (a failure rolls the whole block back, FORCE included).
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['clients', 'client_companies', 'campaigns', 'campaign_deliveries'] LOOP
    EXECUTE format('ALTER TABLE %I NO FORCE ROW LEVEL SECURITY', t);
  END LOOP;
  INSERT INTO client_companies (id, tenant_id, name, created_at)
  SELECT cl.id, cl.tenant_id, cl.name, cl.created_at FROM clients cl ON CONFLICT DO NOTHING;
  INSERT INTO client_companies (tenant_id, name)
  SELECT DISTINCT k.tenant_id, 'General' FROM campaigns k
   WHERE k.client_company_id IS NULL AND k.client_id IS NULL ON CONFLICT DO NOTHING;
  UPDATE campaigns k SET client_company_id = COALESCE(
      (SELECT cc.id FROM client_companies cc WHERE cc.tenant_id = k.tenant_id AND cc.id = k.client_id),
      (SELECT cc.id FROM client_companies cc WHERE cc.tenant_id = k.tenant_id AND cc.name = 'General'))
   WHERE k.client_company_id IS NULL;
  UPDATE campaigns SET lifecycle_state = 'PAUSED' WHERE state = 'PAUSED' AND lifecycle_state = 'RUNNING';
  ALTER TABLE campaign_deliveries ADD COLUMN IF NOT EXISTS client_company_id UUID;
  UPDATE campaign_deliveries d SET client_company_id = k.client_company_id FROM campaigns k
   WHERE k.id = d.campaign_id AND d.client_company_id IS NULL;
  FOREACH t IN ARRAY ARRAY['clients', 'client_companies', 'campaigns', 'campaign_deliveries'] LOOP
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;

-- Any insert that names no company (old code paths, tests, SQL tools) lands in its 007 client's company or "General".
CREATE OR REPLACE FUNCTION campaigns_default_client_company() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.client_company_id IS NULL THEN
    IF NEW.client_id IS NOT NULL THEN
      INSERT INTO client_companies (id, tenant_id, name)
      SELECT cl.id, cl.tenant_id, cl.name FROM clients cl WHERE cl.id = NEW.client_id AND cl.tenant_id = NEW.tenant_id
      ON CONFLICT DO NOTHING;
      SELECT cc.id INTO NEW.client_company_id FROM client_companies cc WHERE cc.tenant_id = NEW.tenant_id AND cc.id = NEW.client_id;
    END IF;
    IF NEW.client_company_id IS NULL THEN
      INSERT INTO client_companies (tenant_id, name) VALUES (NEW.tenant_id, 'General') ON CONFLICT DO NOTHING;
      SELECT cc.id INTO NEW.client_company_id FROM client_companies cc WHERE cc.tenant_id = NEW.tenant_id AND cc.name = 'General';
    END IF;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS campaigns_default_client_company ON campaigns;
CREATE TRIGGER campaigns_default_client_company BEFORE INSERT ON campaigns
  FOR EACH ROW EXECUTE FUNCTION campaigns_default_client_company();
ALTER TABLE campaigns ALTER COLUMN client_company_id SET NOT NULL;

-- Deliveries: unique per company, not per tenant (company B may receive what company A received).
CREATE OR REPLACE FUNCTION campaign_deliveries_company() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.client_company_id IS NULL THEN
    SELECT k.client_company_id INTO NEW.client_company_id FROM campaigns k WHERE k.id = NEW.campaign_id AND k.tenant_id = NEW.tenant_id;
  END IF;
  RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS campaign_deliveries_company ON campaign_deliveries;
CREATE TRIGGER campaign_deliveries_company BEFORE INSERT ON campaign_deliveries
  FOR EACH ROW EXECUTE FUNCTION campaign_deliveries_company();
ALTER TABLE campaign_deliveries ALTER COLUMN client_company_id SET NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS campaign_deliveries_company_signal_uq
  ON campaign_deliveries (tenant_id, client_company_id, contact_id, signal_fingerprint);
ALTER TABLE campaign_deliveries DROP CONSTRAINT IF EXISTS campaign_deliveries_tenant_id_contact_id_signal_fingerprint_key;
CREATE INDEX IF NOT EXISTS campaign_deliveries_company_contact_idx ON campaign_deliveries (tenant_id, client_company_id, contact_id);

-- The hard guard: one row per (company, key). Values are keyed HMAC-SHA256 hex digests, never raw identifiers.
CREATE TABLE IF NOT EXISTS company_lead_dedup_locks (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  client_company_id UUID NOT NULL,
  campaign_id UUID,
  dedup_fingerprint TEXT CHECK (dedup_fingerprint ~ '^[0-9a-f]{64}$'),
  canonical_permalink TEXT CHECK (canonical_permalink ~ '^[0-9a-f]{64}$'),
  contact_hmac TEXT CHECK (contact_hmac ~ '^[0-9a-f]{64}$'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(dedup_fingerprint, canonical_permalink, contact_hmac) = 1),
  FOREIGN KEY (tenant_id, client_company_id) REFERENCES client_companies (tenant_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS company_dedup_fingerprint_uq ON company_lead_dedup_locks (client_company_id, dedup_fingerprint)
  WHERE dedup_fingerprint IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS company_dedup_permalink_uq ON company_lead_dedup_locks (client_company_id, canonical_permalink)
  WHERE canonical_permalink IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS company_dedup_contact_uq ON company_lead_dedup_locks (client_company_id, contact_hmac)
  WHERE contact_hmac IS NOT NULL;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'company_lead_dedup_locks' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE company_lead_dedup_locks ENABLE ROW LEVEL SECURITY;
    ALTER TABLE company_lead_dedup_locks FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON company_lead_dedup_locks USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
  END IF;
END $$;
GRANT SELECT, INSERT ON company_lead_dedup_locks TO signal_app;
