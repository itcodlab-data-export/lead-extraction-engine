-- 007 (forward, additive, zero-regression): Client / Customer allocation + exact Lead Targeting Spec (ICP) per campaign.
-- Backward compatible: every new column is nullable or has a safe default; no existing column, index or constraint is
-- touched. Tenant-isolated via the same RLS pattern as 003/006. Runner (SIG-02) guarantees single-apply by checksum,
-- so IF NOT EXISTS below is an extra belt-and-suspenders guard, not the primary safety mechanism.

CREATE TABLE IF NOT EXISTS clients (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  offering TEXT CHECK (offering IS NULL OR length(offering) <= 500),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  UNIQUE (tenant_id, name)
);

ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS client_id UUID;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS icp JSONB NOT NULL DEFAULT '{}'::jsonb;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_client_fk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_client_fk FOREIGN KEY (tenant_id, client_id) REFERENCES clients (tenant_id, id);
  END IF;
END $$;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_icp_is_object') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_icp_is_object CHECK (jsonb_typeof(icp) = 'object');
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS campaigns_client_idx ON campaigns (tenant_id, client_id) WHERE client_id IS NOT NULL;

-- RLS on the new table, same shape as every other tenant table (003/006).
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'clients' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE clients ENABLE ROW LEVEL SECURITY;
    ALTER TABLE clients FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON clients USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
    GRANT SELECT, INSERT, UPDATE ON clients TO signal_app;
  END IF;
END $$;
