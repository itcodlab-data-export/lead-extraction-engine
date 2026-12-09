# Rulebook: security and RLS

1. Roles: `signal_migrator` owns schema + runs migrations; `signal_app` is the runtime role (LOGIN, NOBYPASSRLS, NOSUPERUSER, not owner of any table); `signal_lock_mgr` (NOLOGIN) owns the anti-saturation lock tables and their SECURITY DEFINER functions.
2. `signal_app` never gets CREATE on schema public, never writes `schema_migrations`, never UPDATE/DELETE on append-only tables (`credit_ledger`, `admin_audit_log`, `campaign_events`, `erasure_tombstones`), and has zero direct privileges on lock tables.
3. Every tenant-scoped table: `ENABLE` + `FORCE ROW LEVEL SECURITY`, policy `tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`. Empty context = 0 rows (fail closed).
4. Tenant context is set ONLY with `SET LOCAL` / `set_config(..., true)` inside an explicit transaction (`signal_platform/db/session.py`). Session-level SET is banned (pooled connections would leak the tenant). Guard rule `session_set_tenant`.
5. API derives `tenant_id` and role ONLY from a verified signed JWT. Client headers like X-Tenant-Id are never read. Guard rule `tenant_header_trust`.
6. Composite `(tenant_id, id)` foreign keys so a row can never point at another tenant's row.
7. SECURITY DEFINER functions: `SET search_path = pg_catalog, public`, verify `p_tenant_id` equals the transaction tenant context, explicit `EXECUTE` grant to `signal_app` only (REVOKE from PUBLIC).
8. Standard PostgreSQL 16 only: no `CREATE EXTENSION`, no vendor (Neon) functions. Guard rule `vendor_sql`.
9. Secrets come from env at runtime (never repo, never logs). Missing HMAC key = fail closed (raise), never a default.
10. Outbound fetches go through `signal_platform/security/ssrf.py` (blocks RFC1918, loopback, link-local incl. 169.254.169.254, 100.64.0.0/10, IPv4-mapped IPv6, DNS rebinding via resolve-then-pin).
