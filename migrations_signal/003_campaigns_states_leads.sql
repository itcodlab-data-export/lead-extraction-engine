-- 003: campaigns (15 states + fencing), connector runs, items, cursors, leases, DLQ, leads identity, deliveries,
-- consent, suppression, caches, anti-saturation locks (SIG-31..39) and their SECURITY DEFINER functions.
CREATE TABLE campaign_states (state TEXT PRIMARY KEY, terminal BOOLEAN NOT NULL);
INSERT INTO campaign_states VALUES ('CREATED',false),('VALIDATING',false),('RESERVED',false),('QUEUED',false),('RUNNING',false),
 ('PAUSE_REQUESTED',false),('PAUSED',false),('FINALIZING',false),('SUCCEEDED',true),('PARTIAL_SUCCESS',true),('FAILED',true),
 ('STALE_WORKER',false),('BLOCKED_SOURCE',false),('CANCELLED',true),('NEEDS_REVIEW',false);
CREATE TABLE campaign_state_transitions (from_state TEXT REFERENCES campaign_states, to_state TEXT REFERENCES campaign_states,
  PRIMARY KEY (from_state, to_state));
INSERT INTO campaign_state_transitions VALUES
 ('CREATED','VALIDATING'),('CREATED','CANCELLED'),
 ('VALIDATING','RESERVED'),('VALIDATING','FAILED'),('VALIDATING','NEEDS_REVIEW'),('VALIDATING','CANCELLED'),
 ('RESERVED','QUEUED'),('RESERVED','CANCELLED'),('RESERVED','FAILED'),
 ('QUEUED','RUNNING'),('QUEUED','PAUSED'),('QUEUED','CANCELLED'),('QUEUED','FAILED'),
 ('RUNNING','PAUSE_REQUESTED'),('RUNNING','FINALIZING'),('RUNNING','STALE_WORKER'),('RUNNING','BLOCKED_SOURCE'),('RUNNING','FAILED'),
 ('PAUSE_REQUESTED','PAUSED'),('PAUSE_REQUESTED','FINALIZING'),('PAUSE_REQUESTED','STALE_WORKER'),('PAUSE_REQUESTED','FAILED'),
 ('PAUSED','VALIDATING'),('PAUSED','CANCELLED'),
 ('STALE_WORKER','QUEUED'),('STALE_WORKER','FAILED'),('STALE_WORKER','NEEDS_REVIEW'),
 ('BLOCKED_SOURCE','RUNNING'),('BLOCKED_SOURCE','FINALIZING'),('BLOCKED_SOURCE','PARTIAL_SUCCESS'),('BLOCKED_SOURCE','FAILED'),
 ('FINALIZING','SUCCEEDED'),('FINALIZING','PARTIAL_SUCCESS'),('FINALIZING','FAILED'),('FINALIZING','NEEDS_REVIEW'),
 ('NEEDS_REVIEW','VALIDATING'),('NEEDS_REVIEW','QUEUED'),('NEEDS_REVIEW','CANCELLED'),('NEEDS_REVIEW','FAILED');

CREATE TABLE campaigns (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  industry_id SMALLINT NOT NULL REFERENCES industries(id),
  state TEXT NOT NULL DEFAULT 'CREATED' REFERENCES campaign_states(state),
  fencing_token BIGINT NOT NULL DEFAULT 0,
  active_hold_version INT,
  exclusivity_days INT NOT NULL DEFAULT 30 CHECK (exclusivity_days >= 30),
  b2b_company_lock_days INT NOT NULL DEFAULT 14 CHECK (b2b_company_lock_days >= 0),
  campaign_mode TEXT NOT NULL DEFAULT 'B2B' CHECK (campaign_mode IN ('B2B','B2C')),
  allow_resignal BOOLEAN NOT NULL DEFAULT true,
  max_signal_age_days INT NOT NULL DEFAULT 30 CHECK (max_signal_age_days BETWEEN 1 AND 365),
  country_code TEXT CHECK (country_code ~ '^[A-Z]{2}$'),
  state_slug TEXT, city_slug TEXT,
  recipe JSONB NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(recipe) = 'object'),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id)
);
CREATE FUNCTION campaigns_check_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.state IS DISTINCT FROM OLD.state AND NOT EXISTS (
     SELECT 1 FROM campaign_state_transitions WHERE from_state = OLD.state AND to_state = NEW.state) THEN
    RAISE EXCEPTION 'illegal campaign transition % -> %', OLD.state, NEW.state USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.fencing_token < OLD.fencing_token THEN RAISE EXCEPTION 'fencing token may not decrease'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER campaigns_transition BEFORE UPDATE ON campaigns FOR EACH ROW EXECUTE FUNCTION campaigns_check_transition();
ALTER TABLE credit_holds ADD FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id);

CREATE TABLE connector_runs (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, campaign_id UUID NOT NULL,
  connector_name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','RUNNING','RATE_LIMITED','BLOCKED_SOURCE','DONE','FAILED')),
  error_code TEXT, started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id));
CREATE TABLE source_items (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, campaign_id UUID NOT NULL,
  connector_name TEXT NOT NULL, source_item_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'DISCOVERED' CHECK (status IN ('DISCOVERED','PROCESSING','ACCEPTED','REJECTED','DLQ')),
  reason_code TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, campaign_id, connector_name, source_item_id),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id));
CREATE TABLE cursor_checkpoints (
  tenant_id UUID NOT NULL, campaign_id UUID NOT NULL, connector_name TEXT NOT NULL, cursor TEXT NOT NULL,
  items_done BIGINT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, campaign_id, connector_name), FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id));
CREATE TABLE worker_leases (
  tenant_id UUID NOT NULL, campaign_id UUID NOT NULL, worker_id TEXT NOT NULL, pool TEXT NOT NULL CHECK (pool IN ('FAST','HEAVY')),
  fencing_token BIGINT NOT NULL, lease_expires_at TIMESTAMPTZ NOT NULL, heartbeat_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, campaign_id), FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id));
CREATE TABLE dlq_items (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, campaign_id UUID NOT NULL,
  connector_name TEXT NOT NULL, source_item_id TEXT NOT NULL, contact_id UUID, error_code TEXT NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id));

CREATE TABLE companies (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants(id),
  root_domain TEXT NOT NULL CHECK (root_domain = lower(root_domain)), name TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, root_domain), UNIQUE (tenant_id, id));
CREATE TABLE contacts (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY, tenant_id UUID NOT NULL REFERENCES tenants(id), company_id UUID,
  full_name TEXT, role_title TEXT, email_norm TEXT, phone_e164 TEXT CHECK (phone_e164 ~ '^\+[1-9][0-9]{7,14}$'), profile_url TEXT,
  origin_class TEXT NOT NULL CHECK (origin_class IN ('PUBLIC_SIGNAL','PRIVATE_PAID_AD','PRIVATE_UPLOAD','PRIVATE_CRM')),
  crm_stage TEXT NOT NULL DEFAULT 'New' CHECK (crm_stage IN ('New','Contacted','Qualified','Won','Lost')),
  reaction_tag TEXT, rating_stars SMALLINT CHECK (rating_stars BETWEEN 1 AND 5), not_my_buyer BOOLEAN NOT NULL DEFAULT false,
  contacted_at TIMESTAMPTZ, engaged_at TIMESTAMPTZ, industry_id SMALLINT REFERENCES industries(id),
  country_code TEXT, state_slug TEXT, city_slug TEXT, is_erased BOOLEAN NOT NULL DEFAULT false,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id), FOREIGN KEY (tenant_id, company_id) REFERENCES companies (tenant_id, id));
CREATE UNIQUE INDEX contacts_email_uq ON contacts (tenant_id, email_norm) WHERE email_norm IS NOT NULL AND NOT is_erased;
CREATE UNIQUE INDEX contacts_phone_uq ON contacts (tenant_id, phone_e164) WHERE phone_e164 IS NOT NULL AND NOT is_erased;
CREATE UNIQUE INDEX contacts_profile_uq ON contacts (tenant_id, profile_url) WHERE profile_url IS NOT NULL AND NOT is_erased;
CREATE TABLE campaign_deliveries (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, campaign_id UUID NOT NULL, contact_id UUID NOT NULL,
  signal_fingerprint TEXT NOT NULL, signal_occurred_at TIMESTAMPTZ NOT NULL, delivered_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, contact_id, signal_fingerprint),
  FOREIGN KEY (tenant_id, campaign_id) REFERENCES campaigns (tenant_id, id),
  FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id));
CREATE TABLE consent_records (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, contact_id UUID NOT NULL,
  channel TEXT NOT NULL CHECK (channel IN ('EMAIL','WHATSAPP','PHONE')), status TEXT NOT NULL CHECK (status IN ('OPT_IN','OPT_OUT')),
  source TEXT NOT NULL, recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id));

-- Platform-level (no tenant rows, zero PII: identifiers are keyed HMACs)
CREATE TABLE global_suppression (id_hmac TEXT PRIMARY KEY CHECK (id_hmac ~ '^[0-9a-f]{64}$'), reason TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE master_public_vault (
  id_hmac TEXT PRIMARY KEY CHECK (id_hmac ~ '^[0-9a-f]{64}$'), origin_class TEXT NOT NULL, payload JSONB NOT NULL,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '14 days');
CREATE FUNCTION vault_reject_private() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.origin_class <> 'PUBLIC_SIGNAL' THEN
    RAISE EXCEPTION 'master_public_vault accepts PUBLIC_SIGNAL only (got %)', NEW.origin_class USING ERRCODE = 'check_violation';
  END IF; RETURN NEW;
END $$;
CREATE TRIGGER vault_public_only BEFORE INSERT OR UPDATE ON master_public_vault FOR EACH ROW EXECUTE FUNCTION vault_reject_private();
CREATE TABLE domain_mx_cache (
  domain TEXT PRIMARY KEY CHECK (domain = lower(domain)), has_mx BOOLEAN NOT NULL, mx_provider TEXT, spf BOOLEAN, dmarc BOOLEAN,
  fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '7 days');

DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['campaigns','connector_runs','source_items','cursor_checkpoints','worker_leases','dlq_items',
                           'companies','contacts','campaign_deliveries','consent_records'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$, t);
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO signal_app', t);
  END LOOP;
END $$;
GRANT DELETE ON worker_leases TO signal_app;
GRANT SELECT ON campaign_states, campaign_state_transitions TO signal_app;
GRANT SELECT, INSERT ON global_suppression TO signal_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON master_public_vault, domain_mx_cache TO signal_app;
GRANT SELECT ON contacts, campaigns, campaign_deliveries TO signal_lock_mgr;

-- ===== Anti-saturation locks (SIG-31..39). Platform tables, zero PII (HMACs only). Owned by signal_lock_mgr. =====
CREATE TABLE industry_lead_locks (
  industry_id SMALLINT NOT NULL REFERENCES industries(id), id_hmac TEXT NOT NULL CHECK (id_hmac ~ '^[0-9a-f]{64}$'),
  lock_group UUID NOT NULL, locked_by_tenant_id UUID NOT NULL, locked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  locked_until TIMESTAMPTZ NOT NULL, idle_release_at TIMESTAMPTZ NOT NULL, engaged_at TIMESTAMPTZ, won_shield_until TIMESTAMPTZ,
  released_at TIMESTAMPTZ, PRIMARY KEY (industry_id, id_hmac));
CREATE INDEX industry_lead_locks_tenant_day ON industry_lead_locks (locked_by_tenant_id, locked_at);
CREATE TABLE industry_company_locks (
  industry_id SMALLINT NOT NULL REFERENCES industries(id), company_domain_hmac TEXT NOT NULL CHECK (company_domain_hmac ~ '^[0-9a-f]{64}$'),
  locked_by_tenant_id UUID NOT NULL, locked_at TIMESTAMPTZ NOT NULL DEFAULT now(), locked_until TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (industry_id, company_domain_hmac));
CREATE TABLE cross_industry_velocity (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, id_hmac TEXT NOT NULL, industry_id SMALLINT NOT NULL, tenant_id UUID NOT NULL,
  touched_at TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE INDEX cross_industry_velocity_hmac ON cross_industry_velocity (id_hmac, touched_at);
CREATE TABLE won_shield_events (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant_id UUID NOT NULL, industry_id SMALLINT NOT NULL,
  applied_at TIMESTAMPTZ NOT NULL DEFAULT now());
GRANT CREATE ON SCHEMA public TO signal_lock_mgr;   -- needed only while ownership is transferred; revoked below
ALTER TABLE industry_lead_locks OWNER TO signal_lock_mgr;
ALTER TABLE industry_company_locks OWNER TO signal_lock_mgr;
ALTER TABLE cross_industry_velocity OWNER TO signal_lock_mgr;
ALTER TABLE won_shield_events OWNER TO signal_lock_mgr;
REVOKE ALL ON industry_lead_locks, industry_company_locks, cross_industry_velocity, won_shield_events FROM PUBLIC, signal_app;

CREATE FUNCTION signal_assert_tenant(p_tenant_id UUID) RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
  IF p_tenant_id IS NULL OR p_tenant_id IS DISTINCT FROM NULLIF(current_setting('app.current_tenant_id', true), '')::uuid THEN
    RAISE EXCEPTION 'tenant context mismatch' USING ERRCODE = 'insufficient_privilege';
  END IF;
END $$;

-- SIG-32: touches 1-2 (distinct tenant+industry) in 30d are free, the 3rd needs a 7-day cooling gap, the 4th is refused.
CREATE FUNCTION check_cross_industry_velocity(p_tenant_id UUID, p_industry_id SMALLINT, p_id_hmacs TEXT[]) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE v_touches INT; v_last TIMESTAMPTZ;
BEGIN
  PERFORM signal_assert_tenant(p_tenant_id);
  IF EXISTS (SELECT 1 FROM industry_lead_locks WHERE industry_id = p_industry_id AND id_hmac = ANY(p_id_hmacs)
             AND locked_by_tenant_id = p_tenant_id AND released_at IS NULL AND locked_until > now()) THEN RETURN 'OK'; END IF;
  SELECT count(DISTINCT (tenant_id, industry_id)), max(touched_at) INTO v_touches, v_last FROM cross_industry_velocity
   WHERE id_hmac = ANY(p_id_hmacs) AND touched_at > now() - interval '30 days' AND NOT (tenant_id = p_tenant_id AND industry_id = p_industry_id);
  IF v_touches >= 3 THEN RETURN 'VELOCITY_CAP'; END IF;
  IF v_touches = 2 AND v_last > now() - interval '7 days' THEN RETURN 'COOLING'; END IF;
  RETURN 'OK';
END $$;

CREATE FUNCTION claim_industry_lead_locks(p_tenant_id UUID, p_industry_id SMALLINT, p_id_hmacs TEXT[], p_company_domain_hmac TEXT,
  p_campaign_mode TEXT, p_exclusivity_days INT, p_company_lock_days INT) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE v_ids TEXT[]; h TEXT; v_other INT; v_mine INT; v_quota INT; v_used INT; v_group UUID; v_vel TEXT;
BEGIN
  PERFORM signal_assert_tenant(p_tenant_id);
  IF p_exclusivity_days < 30 THEN RAISE EXCEPTION 'exclusivity_days must be >= 30'; END IF;
  SELECT array_agg(DISTINCT x ORDER BY x) INTO v_ids FROM unnest(p_id_hmacs) x WHERE x IS NOT NULL;
  IF v_ids IS NULL THEN RETURN 'NO_IDENTIFIER'; END IF;
  FOREACH h IN ARRAY v_ids LOOP  -- deterministic order => no deadlocks between concurrent claims
    PERFORM pg_advisory_xact_lock(hashtextextended('ill:' || p_industry_id || ':' || h, 0));
  END LOOP;
  IF p_campaign_mode = 'B2B' AND p_company_domain_hmac IS NOT NULL THEN
    PERFORM pg_advisory_xact_lock(hashtextextended('icl:' || p_industry_id || ':' || p_company_domain_hmac, 0));
  END IF;
  PERFORM 1 FROM industry_lead_locks WHERE industry_id = p_industry_id AND id_hmac = ANY(v_ids) ORDER BY id_hmac FOR UPDATE;
  SELECT count(*) FILTER (WHERE locked_by_tenant_id <> p_tenant_id), count(*) FILTER (WHERE locked_by_tenant_id = p_tenant_id)
    INTO v_other, v_mine FROM industry_lead_locks
   WHERE industry_id = p_industry_id AND id_hmac = ANY(v_ids) AND released_at IS NULL AND locked_until > now();
  IF v_other > 0 THEN RETURN 'INDUSTRY_LOCKED'; END IF;                                     -- SIG-34/37
  IF p_campaign_mode = 'B2B' AND p_company_domain_hmac IS NOT NULL AND EXISTS (SELECT 1 FROM industry_company_locks
     WHERE industry_id = p_industry_id AND company_domain_hmac = p_company_domain_hmac
       AND locked_by_tenant_id <> p_tenant_id AND locked_until > now()) THEN RETURN 'COMPANY_LOCKED'; END IF;  -- SIG-35
  IF v_mine = 0 THEN
    v_vel := check_cross_industry_velocity(p_tenant_id, p_industry_id, v_ids);
    IF v_vel <> 'OK' THEN RETURN v_vel; END IF;                                                -- SIG-32
    SELECT daily_lock_quota INTO v_quota FROM tenant_quotas WHERE tenant_id = p_tenant_id;
    SELECT count(DISTINCT lock_group) INTO v_used FROM industry_lead_locks
     WHERE locked_by_tenant_id = p_tenant_id AND locked_at >= date_trunc('day', now(), 'UTC');
    IF v_used >= COALESCE(v_quota, 0) THEN RETURN 'LOCK_QUOTA'; END IF;                       -- SIG-31
    v_group := gen_random_uuid();
    INSERT INTO cross_industry_velocity (id_hmac, industry_id, tenant_id) SELECT x, p_industry_id, p_tenant_id FROM unnest(v_ids) x;
  ELSE
    SELECT lock_group INTO v_group FROM industry_lead_locks WHERE industry_id = p_industry_id AND id_hmac = ANY(v_ids)
       AND locked_by_tenant_id = p_tenant_id AND released_at IS NULL AND locked_until > now() LIMIT 1;
  END IF;
  INSERT INTO industry_lead_locks (industry_id, id_hmac, lock_group, locked_by_tenant_id, locked_at, locked_until, idle_release_at)
  SELECT p_industry_id, x, v_group, p_tenant_id, now(), now() + make_interval(days => p_exclusivity_days), now() + interval '14 days'
    FROM unnest(v_ids) x
  ON CONFLICT (industry_id, id_hmac) DO UPDATE SET lock_group = EXCLUDED.lock_group, locked_by_tenant_id = EXCLUDED.locked_by_tenant_id,
     locked_at = EXCLUDED.locked_at, locked_until = EXCLUDED.locked_until, idle_release_at = EXCLUDED.idle_release_at,
     engaged_at = NULL, won_shield_until = NULL, released_at = NULL
   WHERE industry_lead_locks.released_at IS NOT NULL OR industry_lead_locks.locked_until <= now();
  IF p_campaign_mode = 'B2B' AND p_company_domain_hmac IS NOT NULL THEN
    INSERT INTO industry_company_locks (industry_id, company_domain_hmac, locked_by_tenant_id, locked_until)
    VALUES (p_industry_id, p_company_domain_hmac, p_tenant_id, now() + make_interval(days => p_company_lock_days))
    ON CONFLICT (industry_id, company_domain_hmac) DO UPDATE SET locked_by_tenant_id = EXCLUDED.locked_by_tenant_id,
       locked_at = now(), locked_until = GREATEST(industry_company_locks.locked_until, EXCLUDED.locked_until)
     WHERE industry_company_locks.locked_by_tenant_id = p_tenant_id OR industry_company_locks.locked_until <= now();
  END IF;
  RETURN 'OK';
END $$;

CREATE FUNCTION reap_idle_locks() RETURNS INT LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE n INT;
BEGIN
  UPDATE industry_lead_locks SET released_at = now()
   WHERE released_at IS NULL AND engaged_at IS NULL AND won_shield_until IS NULL AND idle_release_at <= now();
  GET DIAGNOSTICS n = ROW_COUNT; RETURN n;
END $$;

CREATE FUNCTION mark_leads_engaged(p_tenant_id UUID, p_industry_id SMALLINT, p_id_hmacs TEXT[]) RETURNS INT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE n INT;
BEGIN
  PERFORM signal_assert_tenant(p_tenant_id);
  UPDATE industry_lead_locks SET engaged_at = COALESCE(engaged_at, now())
   WHERE industry_id = p_industry_id AND id_hmac = ANY(p_id_hmacs) AND locked_by_tenant_id = p_tenant_id AND released_at IS NULL;
  GET DIAGNOSTICS n = ROW_COUNT; RETURN n;
END $$;

CREATE FUNCTION apply_won_shield(p_tenant_id UUID, p_industry_id SMALLINT, p_identifiers TEXT[], p_shield_days INT) RETURNS TEXT
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE v_cap INT; v_used INT;
BEGIN
  PERFORM signal_assert_tenant(p_tenant_id);
  IF p_shield_days NOT BETWEEN 90 AND 180 THEN RAISE EXCEPTION 'shield days must be 90-180' USING ERRCODE = 'check_violation'; END IF;
  SELECT max_won_shields_per_30d INTO v_cap FROM tenant_quotas WHERE tenant_id = p_tenant_id;
  SELECT count(*) INTO v_used FROM won_shield_events WHERE tenant_id = p_tenant_id AND applied_at > now() - interval '30 days';
  IF v_used >= COALESCE(v_cap, 0) THEN RETURN 'SHIELD_CAP'; END IF;
  UPDATE industry_lead_locks SET won_shield_until = now() + make_interval(days => p_shield_days),
         locked_until = GREATEST(locked_until, now() + make_interval(days => p_shield_days)), engaged_at = COALESCE(engaged_at, now())
   WHERE industry_id = p_industry_id AND id_hmac = ANY(p_identifiers) AND locked_by_tenant_id = p_tenant_id
     AND released_at IS NULL AND locked_until > now();
  IF NOT FOUND THEN RETURN 'NOT_LOCK_OWNER'; END IF;
  INSERT INTO won_shield_events (tenant_id, industry_id) VALUES (p_tenant_id, p_industry_id);
  RETURN 'OK';
END $$;

ALTER FUNCTION check_cross_industry_velocity(UUID, SMALLINT, TEXT[]) OWNER TO signal_lock_mgr;
ALTER FUNCTION claim_industry_lead_locks(UUID, SMALLINT, TEXT[], TEXT, TEXT, INT, INT) OWNER TO signal_lock_mgr;
ALTER FUNCTION reap_idle_locks() OWNER TO signal_lock_mgr;
ALTER FUNCTION mark_leads_engaged(UUID, SMALLINT, TEXT[]) OWNER TO signal_lock_mgr;
ALTER FUNCTION apply_won_shield(UUID, SMALLINT, TEXT[], INT) OWNER TO signal_lock_mgr;
REVOKE ALL ON FUNCTION check_cross_industry_velocity(UUID, SMALLINT, TEXT[]), claim_industry_lead_locks(UUID, SMALLINT, TEXT[], TEXT, TEXT, INT, INT),
  reap_idle_locks(), mark_leads_engaged(UUID, SMALLINT, TEXT[]), apply_won_shield(UUID, SMALLINT, TEXT[], INT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION check_cross_industry_velocity(UUID, SMALLINT, TEXT[]), claim_industry_lead_locks(UUID, SMALLINT, TEXT[], TEXT, TEXT, INT, INT),
  reap_idle_locks(), mark_leads_engaged(UUID, SMALLINT, TEXT[]), apply_won_shield(UUID, SMALLINT, TEXT[], INT) TO signal_app;
REVOKE CREATE ON SCHEMA public FROM signal_lock_mgr;
