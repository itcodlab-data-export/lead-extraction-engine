# The Signal v2.3 - ARCHITECTURE (7 layers)

Multi-tenant Universal Intent + CRM + Outreach + 3-Tier Learning OS, built beside the legacy extraction engine (see `memory/ADR-001-cloud-side-by-side-v23.md`).

## Layer 1 - Data (PostgreSQL 16, `migrations_signal/`, `signal_platform/db/`)
- `001_roles_tenants_rls.sql`: roles, industries, tenants, tenant_quotas, users, source_permissions, tenant_blocklist, admin_audit_log, dev_incidents, RLS.
- `002_credit_ledger.sql`: credit_ledger (append-only), tenant_credit_balances, credit_holds, idempotency_keys.
- `003_campaigns_states_leads.sql`: campaigns (15 states, fencing), connector_runs, source_items, cursor_checkpoints, worker_leases, dlq_items, companies, contacts, campaign_deliveries, consent_records, global_suppression, master_public_vault (14d), domain_mx_cache (7d), lock tables + SECURITY DEFINER lock functions.
- Velocity rule detail: `rulebooks/anti_saturation.md` item 3. SQL migrations are DDL and may exceed the 150-line Python file rule.
- `005_runtime_platform_views.sql` (forward): definer read functions list_expired_leases, list_queued_campaigns, connector_health_24h, schema_revision, my_lock_status.
- `004_event_journal_outbox_retention.sql`: campaign_events (zero-PII CHECK), event_outbox, erasure_tombstones.
- Python: `migrate.py` (checksum runner), `session.py` (SET LOCAL tx), `credits.py`, `settle.py` (7-gate atomic settlement), `state_machine.py`, `cache_vault.py`, `journal.py`, `retention.py`, `hmac_keys.py`.
- Neon Free contract: 100 CU-hrs/month, 1 GB storage, compute auto-suspends after 5 idle minutes. Idle-zero-poll: 0 queries while idle so compute suspends; one reconcile per 60 min.

## Layer 2 - Runtime (`signal_platform/runtime/`)
Consumer loop (2026-12-10): `embed.py` (daemon thread started by the API lifespan) -> `scheduler.refill` -> `runner.run_campaign` (lease, connectors, `icp.py` relevance filter, atomic settle, finalize) -> `outbox.Publisher`.
Weighted per-tenant fair queue (round-robin), 3-5 min staggered scheduler, stateless 2-pool workers (Fast HTTP/API pool, Heavy Browser pool), worker leases + watchdog (`STALE_WORKER -> QUEUED`, fencing_token+1), transactional outbox -> Redis Streams (XAUTOCLAIM pending recovery, DLQ), adaptive idle-zero-poll.
Initial capacity targets (NOT load/soak tested yet): Fast pool 8-12 workers, Heavy browser pool 2-3, 150 MB RAM per browser worker, browser recycle every 25 pages.

## Layer 3 - Security (`signal_platform/security/`)
JWT verification + RBAC (SUPER_ADMIN, TENANT_ADMIN, MEMBER); tenant only from the signed token. SSRF guard (RFC1918, loopback, link-local/169.254.169.254, 100.64.0.0/10, IPv4-mapped IPv6, DNS rebinding pinning). Source permission registry. Docker egress-drop network template (`deploy/docker-compose.signal.yml`).

## Layer 4 - Adapters (`signal_platform/adapters/`)
Read-only wrappers over legacy sources/enrichment (`memory/LEGACY_INVENTORY.md`), Sheets outbox (batched, 429 backoff, idempotent upsert), CSV/Excel exporter.

## Layer 5 - API (`signal_platform/api/`)
Run: `SIGNAL_APP_DSN=... JWT_SECRET=... SIGNAL_REDIS_URL=... uvicorn signal_platform.api.app:create_app --factory`. Modules: deps, schemas, preflight, routes_core, routes_campaigns, routes_clients, routes_stream (SSE), routes_leads, routes_data (exports+blocklist), routes_admin, routes_dev.
FastAPI: overview/credits, campaigns (+SSE with Last-Event-ID replay, Postgres fallback), client/ICP allocation (migration `007_clients_icp.sql`: `clients` table + `campaigns.client_id`/`icp` columns, tenant-RLS, additive/nullable), leads CRM (+client filter via campaign_deliveries), exports, blocklist, super admin, read-only developer console.

## Layer 6 - Product modules
Migration `006_crm_ai_outreach.sql`: meta_pages, meta_lead_events, capi_events (unique event_id), signal_catalog, ai_judgements, learning_benchmarks (DB CHECK k>=5, influence<=0.15), mail_vault (ciphertext column not readable by signal_app), whatsapp_accounts, dnc_entries; definer functions tenant_for_meta_page, learning_tenant_stats.
Modules: crm/meta_webhook.py, crm/capi.py, api/routes_crm.py, ai/catalog.py (+catalog.json, 105 signals), ai/recipe.py, ai/judge.py (+golden.json), ai/learning.py, outreach/mail_vault.py, outreach/whatsapp.py, outreach/dnc.py, tools/signal/backup_restore.py.
`crm/` (Meta Lead Ads webhook, reverse CAPI), `ai/` (signal catalog, recipe compiler, isolated intent judge, 3-tier learning SIG-40), `outreach/` (BYO mail vault, WhatsApp Cloud API, unified DNC).

## Layer 7 - Experience + Ops
`apps/web` = Next.js 16 App Router + Tailwind 4 + Radix primitives in shadcn layout (`src/components/ui/`), TanStack Table 8, Recharts, typed `src/lib/api.ts` (fetch-based SSE with Last-Event-ID). Screens: Overview, Campaigns (+builder, live drawer), Leads CRM (+frosted-overlay detail sheet), Integrations, Insights, Settings & Blocklist, Admin (workspaces, connector radar, read-only developer console). QA: `memory/UI_QA_RUNBOOK.md`.
`apps/web/` (Next.js App Router, Apple White Clean, `DESIGN_SYSTEM.md`), `tools/signal/backup_restore.py` (AES-256-GCM backup, fresh-DB restore, tombstone replay), `.github/workflows/signal-ci.yml` (5 gates).

## Release vs data recovery (kept separate)
- Application rollback: redeploy the previous release artifact; no DB change.
- Database: forward-fix migrations only. Disaster: verified restore into a fresh DB from an encrypted backup, then `replay_erasure_tombstones()` so erased people stay erased.

## India DPDP timeline (Digital Personal Data Protection Rules, 2025)
- 2025-11-13: Rules notified; Data Protection Board provisions in force.
- 2026-11-13: specified provisions (consent manager registration) in force.
- 2027-05-13: main Data Fiduciary obligations (Sections 3-17) and Section 33 penalties in force.
Erasure (`retention.erase_contact_pii`) and consent records are built now.

- adapters/b2b_serper.py, b2b_queries.py, b2b_intent.py added (2026-12-11): Serper intent discovery + 4-pillar quality gate.
- adapters/b2b_filter.py added (2026-12-11): directory, competitor and role-mailbox filters.
- adapters/b2b_outreach.py, runtime/progress.py, api/routes_runs.py added (2026-12-11): outreach intelligence + Redis live run progress.
- connectors/b2c_buyer/ added (2026-12-15, Slice 2 part one): high-intent B2C buyer engine used by b2c_public_intent through a narrow interface. hindi.py (Devanagari -> Hinglish gloss), signals.py + intent.py (buyer signals, hard rejects, 0-100 intent score, qualification reasons), payload.py (rich lead payload), yt_threads.py (YouTube replies, &lc= permalinks), reddit_tree.py (nested Reddit replies, deeper search pages), forum_threads.py (Discourse / JSON-LD QAPage / XenForo replies), miners.py (runs the extra sources per burst).
