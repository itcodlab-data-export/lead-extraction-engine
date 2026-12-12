-- 011 (forward, additive, zero-regression): QA auditor + learning loop (Slice S3).
-- contacts: qa_status (passed / review / scrap), a short fixed qa_reason code and qa_checked_at (NULL = not audited yet).
-- qa_learned_patterns: per tenant, what the auditor or a person marked as junk (a company domain, a public handle that keeps posting
-- seller ads, or a short phrase the person typed). hit_count counts how often it was seen; a pattern goes auto_active at 2 hits or at
-- once when a person marks a lead "Scrap"; auto_active patterns are skipped by discovery and rejected at settlement.
-- Every statement is guarded (IF NOT EXISTS / catalog checks) so applying the file twice is a no-op.
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS qa_status TEXT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS qa_reason TEXT;
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS qa_checked_at TIMESTAMPTZ;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_qa_status_chk') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_qa_status_chk CHECK (qa_status IS NULL OR qa_status IN ('passed', 'review', 'scrap'));
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_qa_reason_chk') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_qa_reason_chk CHECK (qa_reason IS NULL OR qa_reason ~ '^[a-z_:]{1,40}$');
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS contacts_qa_unchecked_idx ON contacts (tenant_id, created_at) WHERE qa_checked_at IS NULL;

CREATE TABLE IF NOT EXISTS qa_learned_patterns (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  kind TEXT NOT NULL CHECK (kind IN ('domain', 'handle', 'phrase')),
  pattern TEXT NOT NULL CHECK (length(pattern) BETWEEN 3 AND 80 AND pattern = lower(pattern)),
  hit_count INT NOT NULL DEFAULT 1 CHECK (hit_count >= 1),
  status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate', 'auto_active', 'disabled')),
  source TEXT NOT NULL DEFAULT 'auditor' CHECK (source IN ('auditor', 'manual')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, kind, pattern)
);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'qa_learned_patterns' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE qa_learned_patterns ENABLE ROW LEVEL SECURITY;
    ALTER TABLE qa_learned_patterns FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON qa_learned_patterns USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
  END IF;
END $$;
GRANT SELECT, INSERT, UPDATE ON qa_learned_patterns TO signal_app;
