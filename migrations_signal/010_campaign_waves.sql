-- 010 (forward, additive, zero-regression): multi-wave campaign checkpoints (Slice W1).
-- One row per campaign: which wave / connector / burst the run reached, the per-connector discovery cursor (domains or thread
-- keys already judged, so a resumed run never re-crawls them), provider health counters, accepted count, drop reasons and why
-- the run stopped. A worker restart (watchdog requeue) reads this row and continues from the same wave instead of starting over.
-- Every statement is guarded (IF NOT EXISTS / catalog checks) so applying the file twice is a no-op.
CREATE TABLE IF NOT EXISTS campaign_wave_checkpoints (
  tenant_id UUID NOT NULL,
  campaign_id UUID NOT NULL,
  current_wave SMALLINT NOT NULL DEFAULT 1 CHECK (current_wave BETWEEN 1 AND 4),
  total_waves SMALLINT NOT NULL DEFAULT 4 CHECK (total_waves BETWEEN 1 AND 4),
  cursor_state JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(cursor_state) = 'object'),
  provider_state JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(provider_state) = 'object'),
  accepted_count INT NOT NULL DEFAULT 0 CHECK (accepted_count >= 0),
  drop_reasons JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(drop_reasons) = 'object'),
  stop_reason TEXT CHECK (stop_reason IS NULL OR stop_reason IN ('target_reached', 'supply_exhausted', 'budget_cap')),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, campaign_id),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id)
);
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'campaign_wave_checkpoints' AND policyname = 'tenant_isolation') THEN
    ALTER TABLE campaign_wave_checkpoints ENABLE ROW LEVEL SECURITY;
    ALTER TABLE campaign_wave_checkpoints FORCE ROW LEVEL SECURITY;
    EXECUTE $p$CREATE POLICY tenant_isolation ON campaign_wave_checkpoints USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$;
  END IF;
END $$;
GRANT SELECT, INSERT, UPDATE ON campaign_wave_checkpoints TO signal_app;
