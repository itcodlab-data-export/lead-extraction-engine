-- 013 (forward, additive): continuous goal loop for campaigns (Hardcore Slice 2).
-- A goal-loop campaign keeps running wave cycles until its net-new verified leads reach target_leads. Between cycles it rests in
-- state PAUSED with lifecycle_state RUNNING (next wave due at next_resume_at) or WAITING_QUOTA_AUTO_RESUME (next free quota reset);
-- the worker's sweep requeues it when next_resume_at has passed. idle_waves counts cycles in a row that found nothing new; after
-- three the campaign rests as EXHAUSTED_NEEDS_BROADER_SCOPE until someone runs the next wave by hand or widens the brief.
-- list_due_goal_campaigns runs as signal_lock_mgr (SECURITY DEFINER, pinned search_path) and returns ids/counters only, never PII.
-- Every statement is guarded (IF NOT EXISTS / catalog checks) so applying this file twice is a no-op.

ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS goal_loop BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE campaigns ADD COLUMN IF NOT EXISTS idle_waves INT NOT NULL DEFAULT 0;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'campaigns_idle_waves_chk') THEN
    ALTER TABLE campaigns ADD CONSTRAINT campaigns_idle_waves_chk CHECK (idle_waves >= 0);
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS campaigns_goal_due_idx ON campaigns (next_resume_at)
  WHERE state = 'PAUSED' AND goal_loop AND lifecycle_state IN ('RUNNING', 'WAITING_QUOTA_AUTO_RESUME');

DO $$
BEGIN
  IF to_regprocedure('list_due_goal_campaigns(integer)') IS NULL THEN
    EXECUTE $f$CREATE FUNCTION list_due_goal_campaigns(p_limit INT) RETURNS TABLE (tenant_id UUID, campaign_id UUID, fencing_token BIGINT)
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $b$
      SELECT c.tenant_id, c.id, c.fencing_token FROM campaigns c
       WHERE c.state = 'PAUSED' AND c.goal_loop AND c.lifecycle_state IN ('RUNNING', 'WAITING_QUOTA_AUTO_RESUME')
         AND c.next_resume_at IS NOT NULL AND c.next_resume_at <= now()
       ORDER BY c.next_resume_at LIMIT LEAST(p_limit, 200)
    $b$
    $f$;
    GRANT CREATE ON SCHEMA public TO signal_lock_mgr;   -- ownership transfer only; revoked below
    ALTER FUNCTION list_due_goal_campaigns(INT) OWNER TO signal_lock_mgr;
    REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;
    REVOKE ALL ON FUNCTION list_due_goal_campaigns(INT) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION list_due_goal_campaigns(INT) TO signal_app;
  END IF;
END $$;
