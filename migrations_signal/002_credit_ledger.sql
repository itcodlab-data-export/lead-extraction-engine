-- 002: append-only credit ledger, balances (DB-checked), holds, idempotency keys.
CREATE TABLE tenant_credit_balances (
  tenant_id UUID PRIMARY KEY REFERENCES tenants(id),
  balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0),
  reserved_credits BIGINT NOT NULL DEFAULT 0 CHECK (reserved_credits >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CHECK (balance >= reserved_credits)
);
CREATE TABLE credit_ledger (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  entry_type TEXT NOT NULL CHECK (entry_type IN ('GRANT','RESERVE','CONSUME','RELEASE','EXPIRE')),
  amount BIGINT NOT NULL CHECK (amount >= 0),
  balance_after BIGINT NOT NULL CHECK (balance_after >= 0),
  reserved_after BIGINT NOT NULL CHECK (reserved_after >= 0),
  ref_type TEXT NOT NULL,
  ref_id TEXT NOT NULL,
  actor_user_id UUID,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX credit_ledger_tenant_time ON credit_ledger (tenant_id, created_at);
CREATE TRIGGER credit_ledger_append_only BEFORE UPDATE OR DELETE ON credit_ledger
  FOR EACH ROW EXECUTE FUNCTION signal_reject_mutation();
CREATE TRIGGER credit_ledger_no_truncate BEFORE TRUNCATE ON credit_ledger
  FOR EACH STATEMENT EXECUTE FUNCTION signal_reject_mutation();

CREATE TABLE credit_holds (
  id UUID NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY,
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  campaign_id UUID NOT NULL,
  hold_version INT NOT NULL CHECK (hold_version >= 1),
  reserved_amount BIGINT NOT NULL CHECK (reserved_amount > 0),
  consumed_amount BIGINT NOT NULL DEFAULT 0 CHECK (consumed_amount >= 0),
  expires_at TIMESTAMPTZ NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SETTLED','RELEASED','EXPIRED')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  closed_at TIMESTAMPTZ,
  UNIQUE (tenant_id, id), UNIQUE (tenant_id, campaign_id, hold_version),
  CHECK (consumed_amount <= reserved_amount)
);
CREATE INDEX credit_holds_active ON credit_holds (expires_at) WHERE status = 'ACTIVE';

CREATE TABLE idempotency_keys (
  tenant_id UUID NOT NULL REFERENCES tenants(id),
  scope TEXT NOT NULL,
  key TEXT NOT NULL CHECK (length(key) BETWEEN 8 AND 200),
  response JSONB NOT NULL DEFAULT '{}',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, scope, key)
);

DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['tenant_credit_balances','credit_ledger','credit_holds','idempotency_keys'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
                    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)$p$, t);
  END LOOP;
END $$;

GRANT SELECT, INSERT, UPDATE ON tenant_credit_balances TO signal_app;
GRANT SELECT, INSERT ON credit_ledger TO signal_app;            -- no UPDATE/DELETE: append-only (SIG-09)
GRANT SELECT, INSERT, UPDATE ON credit_holds TO signal_app;
GRANT SELECT, INSERT ON idempotency_keys TO signal_app;
