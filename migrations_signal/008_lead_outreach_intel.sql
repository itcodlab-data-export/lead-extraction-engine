-- 008 (forward, additive, zero-regression): Cold Outreach Intelligence per lead. One nullable JSONB column holding
-- signal_reason_type, pain_or_achievement, matched_terms, evidence_snippet, source_url, outreach_hook (real fields only).
-- No existing column, index, policy or constraint is touched; RLS on contacts already covers the new column.
ALTER TABLE contacts ADD COLUMN IF NOT EXISTS outreach JSONB;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'contacts_outreach_is_object') THEN
    ALTER TABLE contacts ADD CONSTRAINT contacts_outreach_is_object CHECK (outreach IS NULL OR jsonb_typeof(outreach) = 'object');
  END IF;
END $$;
