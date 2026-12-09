# Rulebook: credit ledger

1. `credit_ledger` is append-only (trigger rejects UPDATE/DELETE, grants revoked). Every balance change has one ledger row (`GRANT`, `RESERVE`, `CONSUME`, `RELEASE`, `EXPIRE`) with `ref_type/ref_id`.
2. `tenant_credit_balances`: `balance >= 0`, `reserved_credits >= 0`, `balance >= reserved_credits` are DB CHECKs - the DB, not Python, is the final guard.
3. Reserve: `SELECT ... FOR UPDATE` on the balance row, require `balance - reserved_credits >= amount` and `tenant_quotas` (daily_credit_cap, max_concurrent_campaigns); create `credit_holds` (ACTIVE, hold_version) and bump `campaigns.active_hold_version`.
4. One accepted item = exactly 1 credit, consumed in the same transaction as the delivery row, the industry lock claim, the cursor commit and the zero-PII event. Mid-transaction error rolls back all of them together.
5. REJECTED and DLQ items cost 0 credits but still advance the cursor (no infinite retry, no double charge).
6. Every settlement is fencing-checked: `UPDATE campaigns ... WHERE id = $1 AND fencing_token = $2`; 0 rows = stale worker, abort.
7. Holds end as SETTLED / RELEASED / EXPIRED; `reap_expired_holds()` returns reserved credits of expired ACTIVE holds.
8. Manual credit grants only via audited `grant_manual_credits` (SUPER_ADMIN, writes `admin_audit_log`). Idempotency via `idempotency_keys (tenant_id, scope, key)`.
