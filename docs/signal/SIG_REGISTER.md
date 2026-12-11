# SIG REGISTER (SIG-01..40)

Status: PLANNED / BUILT (tests green locally) / HITL (needs live credentials or load test). Evidence = test file in `tests/signal/` (all on real PostgreSQL 16). M1 evidence: test_sig_m1_*.py. M2 evidence: test_sig_m2_*.py. SIG-19 real Google Sheets write and SIG-16 docker egress network need live credentials/deploy (HITL). M4 evidence: test_sig_m4_*.py. Capacity/soak (SIG-06/10/12/13 at production load) not yet load-tested.
Columns: ID | Requirement | Implementation | Enforcement layer | Negative test | Concurrency/failure test | Owner | Status

| ID | Requirement | Implementation | Enforcement | Negative test | Concurrency/failure test | Owner | Status |
|---|---|---|---|---|---|---|---|
| SIG-01 | Tenant + role only from signed JWT; X-Tenant-Id never trusted | api/auth.py | API dependency | spoofed header ignored, bad sig 401 | expired token 401 | M2 | BUILT (M2 tests green) |
| SIG-02 | Checksum-verified migrations, fail closed on tamper | db/migrate.py, schema_migrations | runner | tampered file raises | double apply skips | M1 | BUILT (M1 tests green) |
| SIG-03 | Least-privilege roles (signal_app NOBYPASSRLS, non-owner) | 001 | DB grants | CREATE/UPDATE/DELETE denied | - | M1 | BUILT (M1 tests green) |
| SIG-04 | FORCE RLS, fail-closed tenant context, SET LOCAL only | 001-004, db/session.py | DB RLS + guard | empty ctx 0 rows, A cannot see B | pooled conn reuse 0 leak | M1 | BUILT (M1 tests green) |
| SIG-05 | Pre-flight validator (credits, quotas, recipe, credentials) | api/preflight.py | API | insufficient credits 402/409 | - | M2 | BUILT (M2 tests green) |
| SIG-06 | Weighted per-tenant fair queue + staggered scheduler | runtime/fair_queue.py, scheduler.py | runtime | one tenant cannot starve others | - | M2 | BUILT (M2 tests green) |
| SIG-07 | Meta Lead Ads webhook -> PRIVATE_PAID_AD | crm/meta_webhook.py | API + DB trigger | bad signature 401, vault insert rejected | duplicate leadgen idempotent | M4 | BUILT (M4 tests green; live: META_APP_SECRET, META_VERIFY_TOKEN, META_PAGE_TOKEN = HITL) |
| SIG-08 | Reverse CAPI: SHA-256 only PII fields, event_id dedup | crm/capi.py | worker | fbc/fbp/lead_id/event_id unhashed | duplicate event_id sent once | M4 | BUILT (M4 tests green; live: META_PIXEL_ID, META_CAPI_TOKEN = HITL) |
| SIG-09 | Append-only credit ledger, reserve/settle/release | 002, db/credits.py | DB CHECK + trigger | UPDATE/DELETE ledger denied | 2x100 hold on 100 -> 1 wins | M1 | BUILT (M1 tests green) |
| SIG-10 | Worker leases + watchdog STALE_WORKER -> QUEUED (+1 fencing) | runtime/watchdog.py | runtime + DB | stale token 0 rows | killed worker takeover | M2 | BUILT (M2 tests green) |
| SIG-11 | 100+ signal catalog + strict recipe compiler | ai/catalog.py, ai/recipe.py | compiler | unknown id / over cap rejected | - | M4 | BUILT (M4 tests green) |
| SIG-12 | Transactional outbox -> Redis Streams (XAUTOCLAIM, DLQ) | runtime/outbox.py | runtime | poison msg -> DLQ | Redis outage recovery | M2 | BUILT (M2 tests green) |
| SIG-13 | Adaptive idle-zero-poll (Neon auto-suspend) | runtime/idle_poll.py | runtime | 0 DB queries idle | wake on signal | M2 | BUILT (M2 tests green) |
| SIG-14 | SSE with Last-Event-ID replay + Postgres fallback | api/sse.py | API | - | replay parity | M2 | BUILT (M2 tests green) |
| SIG-15 | Prompt-injection-isolated AI intent judge + golden eval | ai/judge.py | judge sandbox | injection payloads -> NEEDS_REVIEW | golden variance | M4 | BUILT (M4 tests green; live: optional pinned LLM = HITL) |
| SIG-16 | SSRF guard (RFC1918, metadata IP, 100.64/10, mapped v6, rebinding) | security/ssrf.py | app + docker net | negative suite | rebinding pin | M2 | BUILT (M2 tests green) |
| SIG-17 | Source permission registry | security/source_registry.py, source_permissions | runtime | disabled source refused | - | M2 | BUILT (M2 tests green) |
| SIG-18 | Legacy adapters reuse with zero legacy edits | adapters/legacy_sources.py | adapter + guard | legacy diff = fail | source exception isolated | M2 | BUILT (M2 tests green) |
| SIG-19 | Sheets outbox: batched, 429 backoff, idempotent upsert | adapters/sheets_outbox.py | worker | - | 429 retry no duplicates | M2 | BUILT (M2 tests green) |
| SIG-20 | CSV/Excel export (tenant-scoped) | adapters/exporter.py | API | other tenant rows absent | - | M2 | BUILT (M2 tests green) |
| SIG-21 | BYO mail vault (Fernet write-only) + SPF/DKIM/DMARC check | outreach/mail_vault.py | API | secret never readable back | - | M4 | BUILT (M4 tests green; live: SIGNAL_VAULT_KEY = HITL) |
| SIG-22 | 15-state campaign machine + fencing on every write | db/state_machine.py | DB + code | FINALIZING->CANCELLED blocked | stale fencing 0 rows | M1 | BUILT (M1 tests green) |
| SIG-23 | Idempotency keys (tenant, scope, key) | 002, db/idempotency.py | DB unique | replay returns first result | concurrent same key | M1 | BUILT (M1 tests green) |
| SIG-24 | Leads CRM: stage/reaction/rating, Not My Buyer, engaged_at | api/routes_leads.py | API | member cannot erase | - | M2 | BUILT (M2 tests green) |
| SIG-25 | Zero-PII campaign_events (DB CHECK) | 004, db/journal.py | DB CHECK + app | PII insert fails in SQL | - | M1 | BUILT (M1 tests green) |
| SIG-26 | DPDP erasure multi-surface + HMAC tombstones + restore replay | db/retention.py, tools/signal/backup_restore.py | DB tx | missing key fails closed | restore drill replays tombstones | M1/M4 | BUILT (M1 erasure + M4 restore drill green) |
| SIG-27 | Super admin: manual credits, industry lock, quotas, audit | api/routes_admin.py | RBAC + audit log | tenant admin 403 | - | M2 | BUILT (M2 tests green) |
| SIG-28 | WhatsApp Cloud API + wa.me fallback + opt-in + unified Mail/WA DNC | outreach/whatsapp.py, outreach/dnc.py | outreach gate | no opt-in = blocked | STOP propagates both channels | M4 | BUILT (M4 tests green; live: WHATSAPP_TOKEN + Embedded Signup app = HITL) |
| SIG-29 | Cache-first vault (14d, public only) + MX cache (7d) | db/cache_vault.py | DB trigger + TTL | PRIVATE_* rejected | expired entry refetched | M1 | BUILT (M1 tests green) |
| SIG-30 | Read-only developer console API | api/routes_dev.py | RBAC | write verbs absent | - | M2 | BUILT (M2 tests green) |
| SIG-31 | Anti-hoarding daily lock quota + 14d idle release | claim_industry_lead_locks, reap_idle_locks | DB function | quota exceeded rejected | reaper frees idle | M1 | BUILT (M1 tests green) |
| SIG-32 | Cross-industry velocity (max 3/30d, 7d cooling) | cross_industry_velocity | DB function | 4th touch / within 7d rejected | - | M1 | BUILT (M1 tests green) |
| SIG-33 | Won shield 90-180d + per-tenant abuse cap | apply_won_shield | DB function | over cap rejected | - | M1 | BUILT (M1 tests green) |
| SIG-34 | Multi-ID lock (email/phone/profile HMAC) bypass blocked | industry_lead_locks | DB function | phone-only match blocked | concurrent same lead 1 wins | M1 | BUILT (M1 tests green) |
| SIG-35 | B2B company lock for OTHER same-industry tenants only | industry_company_locks | DB function | other tenant blocked | locking tenant 5 DMs ok | M1 | BUILT (M1 tests green) |
| SIG-36 | Contacts not deduped by domain; unique delivery per signal | contacts indexes, campaign_deliveries | DB unique | duplicate delivery rejected | - | M1 | BUILT (M1 tests green) |
| SIG-37 | 30-day same-industry exclusivity | claim_industry_lead_locks | DB function | same industry blocked <30d | concurrent race 1 wins | M1 | BUILT (M1 tests green) |
| SIG-38 | Re-signal: old fingerprint blocked forever, fresh allowed day 31+ | db/settle.py | DB unique + gate | old fp rejected | - | M1 | BUILT (M1 tests green) |
| SIG-39 | 7-gate settle order; blocklist + geo rejections cost 0 | db/settle.py | DB tx | self/competitor/wrong geo 0 credit | mid-tx error rolls back all | M1 | BUILT (M1 tests green) |
| SIG-40 | 3-tier learning anti-poisoning (15% cap, K>=5) | ai/learning.py | nightly job | single tenant capped 15% | K<5 suppressed | M4 | BUILT (M4 tests green) |

UI (Milestone 3) has no SIG ID; it is governed by `DESIGN_SYSTEM.md` + guard rules `ui_*` + Playwright.

_2026-12-10: no SIG change — `signal_platform/requirements.txt` deploy-fix (missing `requests` dep) touched no signal behaviour; see docs/signal/CHANGELOG.md._

_2026-12-10: no new SIG ID — additive feature on top of existing SIG-05/SIG-11/SIG-24: Client/Customer allocation + exact Lead Targeting Spec (ICP) per campaign. Migration `007_clients_icp.sql` (`clients` table, RLS; `campaigns.client_id`/`icp` nullable/defaulted columns, both backward compatible). `api/routes_clients.py` (tenant-scoped CRUD), `api/routes_campaigns.py` (client resolve-or-create, ICP persisted into `campaigns.icp`, `?client=` filter), `api/routes_leads.py` (`?client=` filter + `client` column via `campaign_deliveries`). Tests: `tests/signal/test_sig_m5_client_icp.py` (idempotent double-apply, tenant isolation, ICP persistence, lead filtering). See docs/signal/CHANGELOG.md._

_2026-12-10: no new SIG ID — `runtime/runner.py`, `runtime/icp.py`, `runtime/embed.py` implement the consumer side of SIG-06 (fair queue + scheduler), SIG-10 (lease + watchdog sweep), SIG-12 (outbox publish loop) and SIG-22 (state machine drive) that existed only as library code. Tests: `tests/signal/test_sig_m6_runner.py`. See docs/signal/CHANGELOG.md._
- 2026-12-10 (no new SIG ID): worker fix - legacy source packages added to signal_platform/requirements.txt; run_connector contains registry import errors. See docs/signal/CHANGELOG.md.
- 2026-12-10 (no new SIG ID): `runtime/reaper.py` extends SIG-10 (lease recovery) to lease-less RUNNING runs; `adapters/b2b_*.py` + `security/source_registry.py` (default-on, key-free `b2b_business_discovery`) extend SIG-17/SIG-18, reusing the SIG-16 SSRF-pinned transport. See docs/signal/CHANGELOG.md.
- 2026-12-10 (no new SIG ID): b2b_business_discovery live-run fixes in adapters/b2b_osm.py, b2b_web.py, b2b_discovery.py, b2b_http.py (SIG-18 adapters). See docs/signal/CHANGELOG.md.
- 2026-12-10 (no new SIG ID): b2b adapters diagnostics + Mojeek fallback (SIG-18 adapters). See docs/signal/CHANGELOG.md.

- 2026-12-10 (no new SIG ID): b2b_business_discovery quality upgrade: new adapters/b2b_mail.py (MX/disposable/Cloudflare decode), segment-driven queries, more search engines, expanded SKIP list.

- 2026-12-11 (no new SIG ID): b2b_business_discovery: b2b_geo/b2b_search/b2b_jsonld modules, 180s budget, browser headers, redis startup log.

- 2026-12-11 (no new SIG ID): b2b_business_discovery: b2b_serper / b2b_queries / b2b_intent modules, geo.proof, SERPER_API_KEY env (see docs/signal/CHANGELOG.md).
- 2026-12-11 (no new SIG ID): b2b_filter module (directory/competitor/role-mailbox filters), see docs/signal/CHANGELOG.md.
- 2026-12-11 (no new SIG ID): migration 008 (contacts.outreach), b2b_outreach, runtime/progress and routes_runs modules; see docs/signal/CHANGELOG.md.

_2026-12-12 (no new SIG ID): `b2c_public_intent` connector (new package `signal_platform/connectors/b2c_public_intent/`: profile, lexicon, score, classify, queries, serper, reddit, dates, platforms, guard, outreach, signal) extends SIG-17/SIG-18/SIG-16 for public B2C buyer-intent discovery (Serper freshness-tiered search + Reddit public feeds; anti-broker/portal classifier; outreach intelligence incl. platform/public_handle/freshness). `adapters/legacy_sources.py` now accepts a `profile_url`-only contact (no email/phone ever required for this connector) and carries the connector's own `signal_occurred_at`. `runtime/runner.py`/`adapters/legacy_sources.py` generalised the single `b2b_business_discovery` special-case to `ICP_CONNECTORS = (b2b_business_discovery, b2c_public_intent)`; the B2B contact gate is unchanged. `security/source_registry.py` adds `b2c_public_intent` (needs `SERPER_API_KEY`). `api/routes_leads.py` + `adapters/exporter.py` expose 4 more Outreach Intelligence columns (platform, public_handle, post_date, freshness_badge) alongside the existing 6. `apps/web` Campaign Builder clears required-contact-fields by default for B2C mode; Lead sheet shows platform/handle/freshness and a "Copy Reply Hook" label for public-intent leads. Tests: `tests/signal/test_sig_m12_b2c_public_intent.py` (mocked HTTP, no live internet). See docs/signal/CHANGELOG.md.
- 2026-12-12 (no new SIG ID): `adapters/b2b_identity.py` (identity gate for SIG-17 B2B discovery: buyer segment must describe the company itself; portal/broker, tender, jobs, agency, media, franchise-directory and government intermediaries rejected from their own wording). Wired into `adapters/b2b_intent.judge`. Tests: `tests/signal/test_sig_m13_identity.py`.
- 2026-12-12 (no new SIG ID): b2c_public_intent `lexicon.py` (marketing-hook seller patterns, PUBLISHERS, BUYER_ASK) and `classify.py` (publisher pages need a first-person buyer ask). Tests: `tests/signal/test_sig_m14_b2c_ads.py`.
- 2026-12-12 (no new SIG ID): b2c_public_intent `engines.py` (keyless fallback: when Serper returns nothing - no key, quota spent or API error - the same queries go to public result pages, Bing RSS then DuckDuckGo HTML; only title/snippet/URL kept, result pages never fetched, RSS pubDate ignored). Wired in `__init__._collect` (max 24 queries per round). Tests: `tests/signal/test_sig_m15_b2c_fallback.py`.
- 2026-12-12 (no new SIG ID): paid-search quota failover (`adapters/search_quota.py`, `runtime/search_status.py`, `b2b_http.request_status`): Serper 400 'Not enough credits' / 401 / 402 / 403 / 429 logs SERPER_QUOTA_EXHAUSTED, pauses Serper for 30 min after one probe, records the state for a static badge on /campaigns and /settings (via GET /v1/overview `search.serper`). b2c_public_intent Rs 0 direct feeds: Reddit search JSON (then RSS), Google News India RSS, DuckDuckGo HTML; Bing RSS dropped (ignores the query). Tests: `tests/signal/test_sig_m16_quota_failover_direct_feeds.py`.
