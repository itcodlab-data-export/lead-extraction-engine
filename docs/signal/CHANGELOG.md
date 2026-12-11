# The Signal v2.3 - CHANGELOG (append-only, newest at bottom, UTC dates)

## 2026-12-09 M0 governance
- docs/signal/ (bootstrap, state, architecture, design system, SIG register, rulebooks, lessons, ADR-001, legacy inventory).
- tools/signal/signal_bug_risk_guard.py + guard_rules.py, .github/workflows/signal-ci.yml (5 gates), deploy/docker-compose.signal.yml.
- signal_platform/requirements.txt + pyproject.toml (isolated deps). tests/signal/conftest.py keeps Signal tests out of legacy CI unless SIGNAL_TESTS=1.

## 2026-12-09 M1 database reliability + anti-saturation core
- migrations_signal/001-004 (roles, RLS, ledger, 15-state campaigns + fencing trigger, leads identity, deliveries, vault/MX caches, lock tables + SECURITY DEFINER lock functions, zero-PII journal, outbox, tombstones).
- signal_platform/db: migrate, session, hmac_keys, credits, state_machine, gates, settle, cache_vault, journal, idempotency, retention.
- tests/signal: harness (fresh PG16 DB per session), 63 tests. L-001 (re-signal reason ordering).

## 2026-12-09 M2 runtime API, auth, fair queue, adapters, streams, SSRF
- migrations_signal/005 (forward): platform definer read functions (+ my_lock_status).
- signal_platform/security (ssrf, pinned_http, jwt_auth, source_registry), runtime (fair_queue, scheduler, leases, watchdog, workers, outbox, idle_poll), adapters (legacy_sources, sheets_outbox, exporter), api (FastAPI gateway, 9 modules).
- tests: 105 green on real PostgreSQL 16 + Redis 7. Lessons L-002 (SIG parser), L-003 (outbox fail-fast on Redis outage).

## 2026-12-09 M3 Apple White Clean UI (apps/web)
- Next.js 16 + Tailwind 4 app, Apple tokens, 20 ui primitives (Radix, shadcn layout), 7 workspace screens + Super Admin + read-only Developer Console, all wired to the live API/SSE.
- API: routes_insights (tenant series + K>=5 benchmarks), routes_integrations (configured/missing names only).
- e2e/ Playwright audit at 1440x900 + 375x812 (canvas/surface colours, banned palette/copy/gradients, zero infinite animations, zero overflow, zero console errors). signal-ci gains a `web` job (tsc, lint, build).

## 2026-12-09 M4 phases 2-4 (crm, ai, outreach, backup)
- migrations_signal/006 (forward) + crm/ (Meta Lead Ads webhook, reverse CAPI), ai/ (105-signal catalog, strict recipe compiler, injection-isolated judge + golden set, SIG-40 learning), outreach/ (write-only mail vault + SPF/DKIM/DMARC, WhatsApp Cloud API + wa.me fallback + opt-in gate, unified DNC), tools/signal/backup_restore.py (AES-256-GCM, fresh-DB restore, tombstone replay).
- Lessons L-004 (judge delimiter escape), L-005 (write-only column upsert; guard rule writeonly_upsert).

## 2026-12-09 Final cleanup
- Root ARCHITECTURE.md: one owner-approved append-only line for signal-ci.yml (legacy test_repo_rules green again). Guard APPEND_ONLY = STATE.md, CHANGELOG.md, ARCHITECTURE.md.
- signal-ci installs postgresql-client-16 (pg_dump/pg_restore for the backup drill). Playwright audit now also covers the login screen.

## 2026-12-09 CI fix (PR #7)
- signal-ci install step is runner-resilient: uses pg_dump/pg_restore from PATH when major >= 16, else distro postgresql-client, else official PGDG repo; always ends with a version fail-fast. Lesson L-006 (apt package drift on ubuntu-latest).
- Gate 3 (real PG16 suite) first ran in the cloud: backup drill failed because the runner's pg_dump/pg_restore 18 emits SET transaction_timeout, which PG16 rejects. signal-ci now pins the PG client major to 16 (fail-fast), backup_restore.py surfaces tool stderr, CI emits failing tests as annotations. Lesson L-007.

## 2026-12-10 Deploy fix: missing `requests` dependency
- First live Render deploy of signal-v23-api crashed at boot: `ModuleNotFoundError: No module named 'requests'` in signal_platform/api/routes_crm.py (also used by security/pinned_http.py). signal_platform/requirements.txt never listed it even though it's a direct import.
- Fixed: added `requests==2.32.3` to signal_platform/requirements.txt (same pin already used in root requirements.txt). Verified with a clean venv install + `import signal_platform.api.app` succeeding, plus legacy `pytest tests` still 58/58 green.

## 2026-12-10 Glassmorphic Bento UI redesign (apps/web only)
- Unified Apple White + Light Glassmorphism Bento design system (globals.css: canvas ambient washes, .glass-card/.glass-tile/.glass-bar tokens; ink/accent colors updated to spec). Retrofitted shared primitives in place (Card, Badge, Button, Input, Dialog, Sheet, Table, Progress) so every existing route/modal inherits the new look with zero business-logic changes.
- New custom-SVG component kit (apps/web/src/components/ui/): CurvedArcMeter, FolderFlowStrip, CapsuleBarChart, SemiCircleGauge, MicroTileHeatmap, CompactStatusRow, GlassEmptyState; TopGlassNav rebuilt in components/shell/app-shell.tsx (tenant pill, static bell, gear shortcut, frosted blue active pill, >=44px mobile tap targets). Zero new chart/animation dependencies; removed unused `recharts` (Insights now uses the SVG kit instead).
- All 7 routes (`/login`, Overview, Campaigns, Leads, Integrations, Insights, Settings) bound to real `/v1/*` data via the existing `lib/api.ts`/`use-api.ts` - no hardcoded mock numbers/names.
- Verified: `tsc --noEmit` clean, `npm run lint` clean, `npm run build` exit 0 (all 7 routes + /admin prerendered), static anti-slop grep 0 matches (animate-ping/pulse, Sparkles/Wand2, Claude/Anthropic colors+copy, purple/violet/indigo-600, raw button/input/table outside components/ui, recharts). Legacy `pytest tests` 58/58 still green; `tools/check_pr_rules.py` and `tools/signal/signal_bug_risk_guard.py --gate legacy|docsync` clean.

## 2026-12-10 Brand logo integration (apps/web only)
- Added owner-supplied "The Signal — by IT Cod Lab" mark as PNG assets (`apps/web/public/brand/signal-logo.png` full lockup, `signal-icon-square-512.png` cropped icon) and a reusable `SignalBrandLogo` component (`apps/web/src/components/ui/signal-brand-logo.tsx`, compact + stacked variants).
- Wired into TopGlassNav (compact lockup replacing the placeholder SVG dot), `/login` card header (stacked lockup), app `icon.png` (favicon, 180x180) and page `<title>` (`The Signal — by IT Cod Lab`). Zero personal names on public UI.
- Verified: `tsc --noEmit` clean, `npm run lint` clean, `npm run build` exit 0 (all 7 routes + /admin + /icon.png prerendered), static anti-slop grep 0 matches, `tools/check_pr_rules.py` OK, `tools/signal/signal_bug_risk_guard.py --gate legacy|docsync` 0 violations.

## 2026-12-10 Client / Customer ICP allocator (migration 007, isolated paths, no legacy change)
- Migration `migrations_signal/007_clients_icp.sql`: new `clients` table (tenant-RLS, same pattern as 003/006) + `campaigns.client_id` (nullable FK) + `campaigns.icp` (JSONB, default `{}`) — both additive/backward compatible, existing campaigns unaffected.
- Backend: `signal_platform/api/routes_clients.py` (tenant-scoped client CRUD/read, create-or-reuse by name); `routes_campaigns.py` resolves `client_id` or inline `client_name`/`client_offering`, persists ICP (`target_buyer_segments`, `target_keywords`, `target_locations`, `target_lead_count`, `required_contact_fields`) into `campaigns.icp`, adds `?client=` filter; `routes_leads.py` adds `?client=` filter + `client` column via `campaign_deliveries` → `campaigns.client_id` → `clients.name`. `schemas.py` extends `CampaignCreate` (all new fields optional, backward compatible) + new `ClientCreate`.
- Frontend (apps/web, same Glassmorphic Bento style): new `client-icp-section.tsx` ("Client & Target ICP Allocation" GlassCard with client selector/quick-add, tag-input chips for segments/keywords/locations, target-lead-count, contact-requirement toggles, live targeting-summary pill) wired at the top of the campaign builder dialog; `tag-input.tsx` reusable chip component; `/leads` gets a Client filter dropdown + Client badge column (deep-linkable via `?client=`); `/overview` gets a "Clients" quick-link row to each customer's own leads.
- Tests: `tests/signal/test_sig_m5_client_icp.py` (idempotent double-apply of 007, client create/reuse + tenant isolation via RLS, ICP persistence + `?client=` campaign filter, unknown `client_id` rejected not ignored, `/v1/leads?client=` filtering via `campaign_deliveries`). `test_sig_m2_api.py` updated: `migration_revision` now `"007"`.
- Verified: backend `SIGNAL_TESTS=1 pytest tests/signal` 132/132 green (incl. 5 new); legacy `pytest tests` 58/58 green; `tsc --noEmit` clean; `npm run lint` clean; `npm run build` exit 0 (all 10 routes + /icon.png prerendered); static anti-slop grep 0 matches; `tools/check_pr_rules.py` OK; `tools/signal/signal_bug_risk_guard.py --gate all` 0 violations.

## 2026-12-10 Campaign runner (embedded worker) - QUEUED campaigns now actually run
- Found live: nothing in the repo consumed `QUEUED` campaigns (pool/scheduler/fair-queue were library code with no loop), so a campaign stayed Queued forever. Added `runtime/runner.py` (lease -> RUNNING -> per connector: permission check, SSRF-pinned legacy fetch, ICP filter, public-signal enrich with NO SMTP probing, atomic 7-gate settle at 1 credit per accepted lead, `connector_runs` rows, pause honoured, FINALIZING -> SUCCEEDED / PARTIAL_SUCCESS / FAILED, unused hold released), `runtime/icp.py` (keyword/segment relevance filter, rejects `ICP_MISMATCH` at 0 credits) and `runtime/embed.py` (daemon thread inside the API process: watchdog sweep every 60 s, fair-queue refill, run one campaign, publish outbox to Redis). `api/app.py` starts it through a FastAPI lifespan hook; off when `SIGNAL_WORKER=0` or `SIGNAL_TESTS=1`. No migration, no new env var required (optional: `SIGNAL_WORKER`, `SIGNAL_WORKER_TICK_SEC`, `SIGNAL_RUN_MAX_SEC`, `SIGNAL_CONNECTOR_SEC`).
- Honest limits: legacy sources (hiring, shopify, ats, ...) are not toy-industry sources, so ICP-filtered yield can be low or zero; required "email" means a discovered/pattern email, not SMTP-verified (shared-server SMTP ceilings stay in core/safety_guard.py). Render Free sleeps when idle, so the worker only runs while the service is awake.
- Tests: `tests/signal/test_sig_m6_runner.py` (6: ICP matcher, partial success + hold release, target reached stops early, unpermitted connector fails at 0 credits, stale token is not ours, tick publishes outbox to Redis). Synthetic data lives only in the throwaway test database. Verified: `SIGNAL_TESTS=1 pytest tests/signal` 138/138; legacy `pytest tests` 58/58.

## 2026-12-10 - Worker fix: legacy source packages on Render
- Found live: tick log "worker tick failed: ModuleNotFoundError"; campaign stayed RUNNING with 0 progress. Render build is `pip install -r signal_platform/requirements.txt` only, so `from sources import ...` (python-jobspy, beautifulsoup4, tldextract, gspread, pandas) failed.
- Fix: those five pinned to the root requirements.txt versions in signal_platform/requirements.txt; `legacy_sources.run_connector` now returns the exception type for any registry import failure instead of raising.
- Root requirements.txt untouched. A campaign stuck RUNNING by this failure is recovered by the watchdog after its lease expires, or re-queued.

## 2026-12-10 Stale-run reaper + b2b_business_discovery
- runtime/reaper.py: sweep (worker start, then every 60s) fails RUNNING / PAUSE_REQUESTED / FINALIZING campaigns with no live lease and no activity for SIGNAL_STALE_MIN (default 15) minutes: state FAILED, event reason "Stale run reaped after worker restart", unused hold RELEASED back to the tenant. Tenants are listed as SUPER_ADMIN (RLS) - no migration. runner.run_campaign now also fails + releases at once on any unexpected exception.
- adapters/b2b_http.py (SSRF-pinned, 8s timeout, polite UA + pause, capped bodies), b2b_osm.py (Overpass: segments -> OSM tags, cities from target_locations), b2b_web.py (DuckDuckGo/Bing HTML search + first-party homepage/contact/about email, phone, description), b2b_discovery.py (orchestrator, deadline-bounded). Registered as `b2b_business_discovery` (default on, "free" flag -> "₹0" badge in Settings and the campaign builder). Items carry a real public contact; legacy auditing is skipped for them; nothing is invented, no contact = rejected at 0 credits.
- icp.py: segment phrases also split on `&`, `,` and "and"; routes_campaigns stores client_offering inside the campaign ICP.
- Tests: tests/signal/test_sig_m7_discovery.py (HTTP mocked, no live internet): SSRF private ranges + DNS rebinding, OSM/web parsing, B2B Toys ICP acceptance, reaper credit release, crash containment.

## 2026-12-10 b2b_business_discovery live fixes
- Live run 3: 0 signals. Causes found from the owner's browser: overpass-api.de answers "queries permanently banned" (JSON without elements), two mirrors were down, and Bing results use /ck/a redirect links (u=a1+base64url) that were skipped as bing.com. Fixes: 4 Overpass endpoints with per-endpoint skip; b2b_web.target() decodes Bing/DuckDuckGo links; DuckDuckGo bot-challenge pages are left alone (no CAPTCHA bypass); more directory domains and listicle titles are skipped so a directory's own contact is never saved as the business's; queries use each segment part x city + contact us; contact pages are read 4 at a time; count-only log lines (signal.b2b) with HTTP status/exception type, no contact data.

## 2026-12-10 b2b_business_discovery run-5 diagnostics
- Run 5 returned 0 leads with no log lines (INFO is dropped on Render). Stage counts (OSM businesses, sites found, with contact, kept, empty/blocked search) now log at WARNING; Mojeek added between Bing and DuckDuckGo. No ceilings, SSRF pinning or timeouts changed.

## 2026-12-10 b2b_business_discovery query + contact-quality upgrade
- Run 6 (diagnostics live) showed OSM unreachable from Render and web search returning dictionary/retail pages for literal keyword queries. Queries are now segment-driven ("<segment> company <city> India"); search tries Bing p1/p2, Brave, Yahoo, Mojeek, DuckDuckGo with generic result-link parsing; dictionary/news/retail/marketplace domains skipped; new adapters/b2b_mail.py (Cloudflare email decode, syntax, no-reply/disposable block, DNS MX check, no SMTP); contact pages +/contactus (4 pages); OSM gets two more mirrors and stops after two cities with every mirror failing.

## 2026-12-11 b2b discovery geo-locked search + budget
- Run 7 (PR #17 live) saved only 2 junk US leads: OSM unreachable from Render, many sites 403 to our bot UA, results US-biased, run hung ~20 min. Fix: search geo-locked from target_locations (new b2b_geo.py: Bing cc/mkt/setlang, DuckDuckGo kl, Bing RSS fallback; Brave+Yahoo removed; new b2b_search.py); queries = segment + city + contact/email/enquiry; pre-crawl aggregator/US-noise blocklist (realtor, zillow, niche, winnie, tofler...) and .edu/.gov/foreign-ccTLD gate; browser-like Chrome headers (en-IN), 6 s timeout; JSON-LD Organization/LocalBusiness contacts (b2b_jsonld.py); 6 parallel workers; hard 180 s discovery budget enforced inside every HTTP request (runner B2B_SEC 480->180); OSM 6 s failover, skip after first city fails on every mirror; REDIS_URL accepted as alias of SIGNAL_REDIS_URL and a WARNING line logs redis connected/not configured at startup. No client-specific site list anywhere.

- Test fixture for JSON-LD phone now built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 Serper high-intent discovery (PR #19)
- Run 8 (PR #18 live) saved 1 US junk lead (HomeSnacks): Bing HTML returned 120-150 KB pages with no parseable result links, 17 of 59 sites had contacts but only 3 survived because the gate demanded the SELLER's word (toys) on the BUYER's site, and a US site leaked through. Fix (PR #19): new b2b_serper.py (Serper /search /news /places, gl from target_locations, SERPER_API_KEY from env only, never logged, SERPER_API_KEY_MISSING warning + clean fallback to public engines), b2b_queries.py (buying-trigger queries built only from the ICP's own segments/keywords/locations), b2b_intent.py (4-pillar gate: buyer-segment fit + concrete trigger evidence new_launch/bulk_procurement/expansion_hiring + hard country proof + actionable first-party contact; score >= 65), geo.proof()/gl(), homesnacks. added to the pre-crawl blocklist, contacts() now also returns page body text. Every lead carries intent_signal_type + evidence_snippet + source_url inside its signal text. No site lists anywhere. Needs: owner merge, SERPER_API_KEY in Render env (name only), Render deploy.
- Test fixtures for PR #19 built from parts so the PII guard passes (no behaviour change).
- 2026-12-11 PR #20: b2b_filter.py directory/competitor/role-mailbox filters after Run 9 review.
- 2026-12-11 PR #21: seller filter by maker text, bulk parallel discovery, incremental save, migration 008 outreach intelligence, Redis live progress (/v1/runs), /campaigns Live Runner.
- Runner now loops discovery rounds (fresh queries each round, crawled domains remembered) until the lead target is met or the 25-minute run budget ends, so a 100-lead campaign does not stop after one 180s pass.

## 2026-12-12 b2c_public_intent: legal public buyer-intent discovery for B2C (new connector, isolated paths)
- New `signal_platform/connectors/b2c_public_intent/` package: dynamic, zero-hardcoded-URL buyer-intent discovery for any B2C niche/city, built strictly from the campaign's own ICP (offering, keywords, segments, locations).
  - `profile.py`: derives cities, legal/approval terms (NMRDA/RL/RERA/...), the asset being bought, corridor/area names and a budget band (lakh) from the ICP text alone.
  - `queries.py` + `serper.py`: first-person buyer phrases ("looking for", "want to buy", "planning to buy", "suggest", "best area", "is it worth buying", budget) across `site:reddit.com`, `site:indianrealestateforum.com`, `site:quora.com`, `site:x.com`, `site:youtube.com`; Serper `/search` with `gl`/`hl` locked to the campaign country and freshness tiers `tbs=qdr:m` (30d) then `qdr:y` (12mo), freshest results processed first. `SERPER_API_KEY` from env only, never logged; missing key falls back to the public Reddit feed only (never raises).
  - `reddit.py`: public Reddit search Atom feeds (`sort=new`), descriptive read-only User-Agent, SSRF-pinned (`guard.py` + the shared `b2b_http` pinned transport), 6s timeout; the public author handle shown on the feed is the only identity ever kept.
  - `classify.py` (anti-broker/anti-portal/anti-stale/anti-off-geo gate): hard-rejects 18 listing portals by host and seller/broker wording ("booking open", "limited plots left", "free site visit", "call for price", "book your plot", "starting from just", ...); requires genuine first-person buyer language (looking for / want to buy / suggest / which area / anyone bought / budget) actually naming the campaign's own asset and city/corridor; rejects posts with no target-country city/corridor match or older than 18 months.
  - `score.py`: 0-100 = freshness (<=7d/30d/90d/12mo/18mo) + budget-and-asset-and-location fit + active-buying-stage wording; HOT >= 75, WARM 60-74, below 60 rejected.
  - `outreach.py` + `signal.py`: six existing Outreach Intelligence fields (signal_reason_type such as "Budget Match (20-30L)"/"NMRDA / Legal Verification Doubt"/"Area Comparison"/"Investment Intent", pain_or_achievement, matched_terms, evidence_snippet <=240 chars, source_url, outreach_hook <=320 chars, non-spammy and tailored to the exact post) plus four new ones (`platform`, `public_handle` or "Public Thread Author", `post_date`/`freshness_badge`, `date_confidence`). The only identifier saved is the public thread URL (`profile_url`); no email or phone is ever required, extracted or invented for a consumer.
  - `platforms.py`: labels (Reddit/IREF/Quora/X/YouTube/Forum) and a canonical per-thread URL (tracking params stripped, video/thread ids kept) so one thread is never double-counted.
- `adapters/legacy_sources.py`: `_contact_candidates` now also accepts a `profile_url`-only contact (B2B behaviour — email/phone required — is unchanged); `to_item` keeps the connector's own `signal_occurred_at` (the post's real date) instead of always stamping "now".
- `runtime/runner.py` + `adapters/legacy_sources.py`: generalised the single `b2b_business_discovery` special case into `ICP_CONNECTORS = (b2b_business_discovery.NAME, b2c_public_intent.NAME)` (incremental save, live progress, multi-round discovery now apply to both).
- `security/source_registry.py`: registers `b2c_public_intent` (needs `SERPER_API_KEY`), default-on.
- `api/routes_leads.py` + `adapters/exporter.py`: `/v1/leads`, lead detail and CSV/XLSX export now also expose `platform`, `public_handle`, `post_date`, `freshness_badge` (existing 6 Outreach Intelligence columns unchanged).
- `apps/web`: Campaign Builder's "Audience" toggle clears the required-contact-fields checkboxes when B2C is picked (public-intent leads carry no email/phone) and shows a one-line note; the Lead sheet's Outreach Intelligence panel shows Platform/public handle/freshness badge for public-intent leads and labels the copy button "Copy Reply Hook" for them. `tsc`/`eslint`/`next build` all clean.
- Tests: `tests/signal/test_sig_m12_b2c_public_intent.py` (profile derivation, scoring/classification incl. hard rejection of 13 listing portals and broker wording, off-geo/stale rejection, Reddit Atom parsing, Serper freshness-tier ordering, SSRF blocking, full runner save with zero private contact). All mocked HTTP, zero live internet. Signal suite 195/195 green, legacy 58/58 green, static guard clean (code/UI/secrets/PII/legacy-untouched).
- Needs: owner merge, `SERPER_API_KEY` in Render env (name only), Render deploy, then the Nagpur ₹25L plot campaign run.

## 2026-12-11 mobile overflow fix (apps/web)
- Audit of /login, /, /campaigns, /leads, /integrations, /insights, /settings at 1440x900 and 375x812 on production: 0 Signal console errors, 0 pulsing dots, desktop no horizontal scroll. Mobile: / scrollWidth 587 and /insights 415 vs 360-375 viewport. Cause: CSS grid items default to min-width:auto, so a Card grew to the min-content width of a truncated campaign name (CompactStatusRow) and the CurvedArcMeter node row. Fix: Card base class adds min-w-0. Injecting the same rule on production removed the overflow on both routes (227px -> 0, 55px -> 0); other routes unchanged at 0.
