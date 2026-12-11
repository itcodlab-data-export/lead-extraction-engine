-- 009 (forward, additive, zero-regression): lead quality + domain suppression (Slice 2).
-- contacts: email verification status, 3-part score (ICP fit / intent freshness / contactability), total + tier, last_seen_at
-- (set when a later run finds the same lead again and refreshes its evidence instead of creating a duplicate row).
-- suppressed_domains: one row per tenant + domain marked junk; discovery skips it and settlement rejects it.
-- Every statement is guarded (IF NOT EXISTS / catalog checks) so applying the file twice is a no-op. RLS on contacts already
-- covers the new columns; the new table gets the same tenant_isolation policy shape as every other tenant table.
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS email_verification_status TEXT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS icp_fit_score SMALLINT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS intent_freshness_score SMALLINT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS contactability_score SMALLINT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS lead_score SMALLINT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS lead_tier TEXT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_email_verification_status_chk') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_email_verification_status_chk CHECK (email_verification_status IS NULL OR
      email_verification_status IN ('mx_verified', 'phone_only', 'unverified', 'invalid_mx_dropped', 'public_thread'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_scores_range_chk') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_scores_range_chk CHECK (
      (icp_fit_score IS NULL OR icp_fit_score BETWEEN 0 AND 100) AND (intent_freshness_score IS NULL OR intent_freshness_score BETWEEN 0 AND 100) AND
      (contactability_score IS NULL OR contactability_score BETWEEN 0 AND 100) AND (lead_score IS NULL OR lead_score BETWEEN 0 AND 100));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_lead_tier_chk') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_lead_tier_chk CHECK (lead_tier IS NULL OR lead_tier IN ('HOT', 'WARM'));
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS suppressed_domains (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  domain TEXT NOT NULL CHECK (domain ~ '^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$' AND position('.' in domain) > 0),
  reason TEXT NOT NULL DEFAULT 'junk' CHECK (length(reason) BETWEEN 1 AND 120),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, domain)
);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'suppressed_domains' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE suppressed_domains ENABLE ROW LEVEL SECURITY;
    ALTER TABLE suppressed_domains FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON suppressed_domains USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
  END IF;
END $$;
GRANT SELECT, INSERT, UPDATE, DELETE ON suppressed_domains TO signal_app;   -- UPDATE: idempotent POST (ON CONFLICT ... DO UPDATE reason)
