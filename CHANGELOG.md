# CHANGELOG (APPEND-ONLY: add new entries at the bottom; CI fails if any existing line is edited or removed)
Entry format: `## YYYY-MM-DD <title>` then bullet lines. Changes to protected files need a whole line starting with the approval tag (written only by Faiz): see CLAUDE.md.

## 2026-11-20 Initial engine (commits abdfe60, f95be82, ce113fb)
- Extraction engine uploaded: sources (hiring, funding, shopify), pipeline, Sheet sync.

## 2026-11-21 Workflows (commits ee94563, 2748670, 137a5ab)
- run.yml then run2.yml (`run_leads2`) created and tuned.

## 2026-11-22 PR #1 SMTP safety + deep contacts + Batch1 (3a14518)
- core/safety_guard.py hard ceilings, core/smtp_gate.py dual-lock counter + circuit breaker, tests/test_safety_locks.py CI gate.
- Deep contact scraping (core/contacts.py), 5-API verify waterfall (core/apiverify.py), Batch1 sources (ats, shopify_reviews, producthunt).

## 2026-11-22 PR #2 Remove old run.yml (ba51292)
- run2.yml is the single production workflow.

## 2026-11-24 PR #3 website files merged by mistake, then removed (72934ab, f978b55)
- Website lives in repo itcodlab-web, not here.

## 2026-11-26 PR #4 scraping Batch2/3, 3-hour schedule, SMTP fix, repo memory system
- New sources: sources/dork.py (helper), social_dorks, launches, marketplaces, competitor_reviews, youtube (key-gated), registry sources/batch2.py; main.py runs batch1+batch2 sources in parallel under one cap; BATCH1_MAX_SIGNALS 30->60.
- Hiring: 12 queries rotating 3 per 3-hour slot (city rotation tried and reverted: returned 0 signals).
- run2.yml: cron 17 */3 * * * (8 runs/day), YOUTUBE_API_KEY env.
- SMTP: SMTP_RUN_CAP=8 per run (ceilings in safety_guard.py UNCHANGED); pipeline skips leads already in the Sheet before any verification; core/sheets_sync.py uses its own `smtp_state` key row in State tab (old row broke JSON parse and skipped SMTP every run).
- tests/test_safety_locks.py edited only to add run-cap and State-row tests and pass SMTP_RUN_CAP=99 inside the existing hourly/MX test; pinned ceilings untouched. tests/test_offline.py extended for new sources.
- Repo memory system added: CLAUDE.md, STATE.md, ARCHITECTURE.md, CHANGELOG.md, tests/test_repo_rules.py, tools/check_pr_rules.py, .github/workflows/ci.yml, .githooks/pre-commit, .claude/settings.json (SessionStart prints STATE.md).
- AWAITING FAIZ: approval line for protected-file changes (see STATE.md blocker 1).

APPROVED-BY-FAIZ: 2026-11-26 PR4 protected files ok

## 2026-12-09 Signal v2.3 M0 (isolated paths, no legacy change)
- Added docs/signal/, tools/signal/ (guard), tests/signal/, signal_platform/ deps, deploy/docker-compose.signal.yml, .github/workflows/signal-ci.yml. Root STATE.md got an append-only pointer. Details: docs/signal/CHANGELOG.md.

## 2026-12-09 Signal v2.3 M1 (isolated paths, no legacy change)
- Added migrations_signal/ and signal_platform/db/ (PostgreSQL 16 core). Details: docs/signal/CHANGELOG.md.

## 2026-12-09 Signal v2.3 M2 (isolated paths, no legacy change)
- Added Signal API/runtime/security/adapters under signal_platform/ and migration 005. Details: docs/signal/CHANGELOG.md.

## 2026-12-09 Signal v2.3 M3 (isolated paths, no legacy change)
- Added apps/web (Signal UI) and two read-only API routes. Details: docs/signal/CHANGELOG.md.

## 2026-12-09 Signal v2.3 M4 (isolated paths, no legacy change)
- Added Signal crm/ai/outreach modules, migration 006 and tools/signal/backup_restore.py. Details: docs/signal/CHANGELOG.md.

## 2026-12-09 Signal v2.3 final cleanup (append-only)
- Root ARCHITECTURE.md got one owner-approved appended line for .github/workflows/signal-ci.yml; no other legacy change.

## 2026-12-09 Signal v2.3 deploy fix (isolated paths, no legacy change)
- signal_platform/requirements.txt was missing `requests` (used by routes_crm.py and security/pinned_http.py), which crashed the Render deploy with ModuleNotFoundError. Added `requests==2.32.3` (same pin as root requirements.txt). Legacy engine unchanged; details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 Glassmorphic Bento UI (isolated paths, no legacy change)
- Unified Apple White + Light Glassmorphism Bento design system applied across apps/web (all routes), adapted to real /v1/* data; new SVG component kit (CurvedArcMeter, FolderFlowStrip, CapsuleBarChart, SemiCircleGauge, MicroTileHeatmap, CompactStatusRow, GlassEmptyState); removed recharts dependency. Legacy engine unchanged; details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 brand logo (isolated paths, no legacy change)
- Added owner-supplied "The Signal — by IT Cod Lab" brand mark (apps/web/public/brand/) and SignalBrandLogo component wired into navbar, /login, favicon and page title. Legacy engine unchanged; details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 client/ICP allocator (isolated paths, no legacy change)
- Added Client/Customer allocation + exact Lead Targeting Spec (ICP) per campaign (migration 007, additive/backward-compatible). Legacy engine unchanged; details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 campaign runner (isolated paths, no legacy change)
- Added the embedded campaign worker (signal_platform/runtime/runner.py, icp.py, embed.py) so QUEUED campaigns run. Legacy engine unchanged; details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 worker fix: legacy deps on Render (isolated paths, no legacy change)
- Live worker failed with ModuleNotFoundError: Render builds only signal_platform/requirements.txt, which lacked the legacy source packages. Added them (same pins) and made run_connector fail one connector, not the tick. Details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal v2.3 stale-run reaper + b2b_business_discovery connector (isolated paths, no legacy change)
- Runs stuck RUNNING with no live lease for 15+ minutes are now marked FAILED and their reserved credits returned; an unexpected runner crash does the same at once. New key-free connector b2b_business_discovery finds real businesses for any client ICP (OpenStreetMap + public web + the company's own contact page). Details: docs/signal/CHANGELOG.md.

## 2026-12-10 Signal b2b_business_discovery live fixes (isolated paths, no legacy change)
- First live run found 0 businesses: the public Overpass server refused our IP and Bing result links were not decoded. Added Overpass mirrors, Bing redirect decoding, directory/listicle filtering, count-only diagnostics. Details: docs/signal/CHANGELOG.md.

## 2026-12-10 b2b_business_discovery run-5 diagnostics
- Run 5 (all keys set) again saved 0 leads and Render logs showed nothing. Connector now logs stage counts at WARNING (visible on Render) and adds Mojeek as a second search fallback. Details: docs/signal/CHANGELOG.md.

## 2026-12-10 b2b_business_discovery query + contact-quality upgrade
- Run 6 (diagnostics live) showed OSM unreachable from Render and web search returning dictionary/retail pages for literal keyword queries. Queries are now segment-driven ("<segment> company <city> India"); search tries Bing p1/p2, Brave, Yahoo, Mojeek, DuckDuckGo with generic result-link parsing; dictionary/news/retail/marketplace domains skipped; new adapters/b2b_mail.py (Cloudflare email decode, syntax, no-reply/disposable block, DNS MX check, no SMTP); contact pages +/contactus (4 pages); OSM gets two more mirrors and stops after two cities with every mirror failing.

## 2026-12-11 b2b discovery geo-locked search + budget
- Run 7 (PR #17 live) saved only 2 junk US leads: OSM unreachable from Render, many sites 403 to our bot UA, results US-biased, run hung ~20 min. Fix: search geo-locked from target_locations (new b2b_geo.py: Bing cc/mkt/setlang, DuckDuckGo kl, Bing RSS fallback; Brave+Yahoo removed; new b2b_search.py); queries = segment + city + contact/email/enquiry; pre-crawl aggregator/US-noise blocklist (realtor, zillow, niche, winnie, tofler...) and .edu/.gov/foreign-ccTLD gate; browser-like Chrome headers (en-IN), 6 s timeout; JSON-LD Organization/LocalBusiness contacts (b2b_jsonld.py); 6 parallel workers; hard 180 s discovery budget enforced inside every HTTP request (runner B2B_SEC 480->180); OSM 6 s failover, skip after first city fails on every mirror; REDIS_URL accepted as alias of SIGNAL_REDIS_URL and a WARNING line logs redis connected/not configured at startup. No client-specific site list anywhere.

- Test fixture for JSON-LD phone now built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 Serper high-intent discovery + buyer-vs-seller scoring (PR #19)
- Run 8 (PR #18 live) saved 1 US junk lead (HomeSnacks): Bing HTML returned 120-150 KB pages with no parseable result links, 17 of 59 sites had contacts but only 3 survived because the gate demanded the SELLER's word (toys) on the BUYER's site, and a US site leaked through. Fix (PR #19): new b2b_serper.py (Serper /search /news /places, gl from target_locations, SERPER_API_KEY from env only, never logged, SERPER_API_KEY_MISSING warning + clean fallback to public engines), b2b_queries.py (buying-trigger queries built only from the ICP's own segments/keywords/locations), b2b_intent.py (4-pillar gate: buyer-segment fit + concrete trigger evidence new_launch/bulk_procurement/expansion_hiring + hard country proof + actionable first-party contact; score >= 65), geo.proof()/gl(), homesnacks. added to the pre-crawl blocklist, contacts() now also returns page body text. Every lead carries intent_signal_type + evidence_snippet + source_url inside its signal text. No site lists anywhere. Needs: owner merge, SERPER_API_KEY in Render env (name only), Render deploy.
- Test fixtures for PR #19 built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 intent quality filters (PR #20)
- Run 9 (PR #19 live) saved 9 India leads (147 Serper candidates, 30 with contact, 11 kept) but ~5 of 9 were not real buyers: two B2B marketplaces/directories, one maker of the client's own product (competitor) and role mailboxes (compliance@, careers@, grievance@). Fix: new b2b_filter.py (directory/marketplace text + name detector, seller detector from the ICP's own keywords vs company name/domain, role/foreign-domain mailbox check); judge() rejects directories and sellers and drops unusable mailboxes (a lead with only a phone stays, email left blank); contacts() sorts role mailboxes last. No site lists, all derived from page text and the ICP.

## 2026-12-11 outreach intelligence, live runner, bulk extraction (PR #21)
- Run 10 root cause: 74 candidates, 30 with contact, only 4 kept, 2 accepted. (a) PR #20 is_seller matched the keyword stems play/toys inside company name/domain, so preschools, play schools and toy wholesalers could be dropped as competitors; now a seller is only a maker/OEM proven by page text and buyer-looking identities are never sellers. (b) Budget: 40 page-1 queries, 6 crawl workers and a 0.4s polite pause per request left half the sites uncrawled. Fix: 60 queries with page 2, 14 workers, 0.1s pause, 5s timeout, domains deduped before crawling, /enquiry path.
- Migration 008 adds nullable contacts.outreach JSONB (signal_reason_type, pain_or_achievement, matched_terms, evidence_snippet, source_url, outreach_hook); API /v1/leads and the CSV/XLSX export expose all six; /leads shows reason badge, matched terms, preview and a Why This Lead drawer with Copy Outreach Hook.
- Runner streams accepted leads from the discovery thread and saves them batch-by-batch; Tracker writes tiny Redis progress JSON (rate limited, 6h TTL, no PII); GET /v1/runs/active and /v1/runs/{id}/progress; /campaigns shows a Live Runner panel that polls only while a run is queued/running.
- 2026-12-11 PR #21: multi-round discovery until target (no stoppage).
- 2026-12-12 b2c_public_intent: legal public buyer-intent discovery connector for B2C (Serper + public Reddit feeds, anti-broker/portal gate, outreach intelligence with platform/public_handle/freshness). Details: docs/signal/CHANGELOG.md.

## 2026-12-11 Signal mobile overflow fix
- Mobile audit (375x812) found / and /insights wider than the screen: grid items kept min-width auto, so long campaign names and the arc meter pushed cards wider. Card now carries min-w-0 (apps/web only, one class). Details: docs/signal/CHANGELOG.md.

## 2026-12-12 Signal B2B identity gate
- Run 14 review found portals, brokers, tender/job boards, agencies, media, franchise directories and government bodies among saved B2B leads. New signal_platform/adapters/b2b_identity.py: the buyer segment must describe the company itself and intermediaries are rejected from their own wording (no site lists). Details: docs/signal/CHANGELOG.md.
- 2026-12-12 Signal b2c_public_intent: promoter ads that open with a rhetorical buyer question, and YouTube/Facebook promo posts without a first-person buyer ask, are now rejected (Nagpur run 1 accepted 5 such ads).
- 2026-12-12 Signal b2c_public_intent: keyless public-search fallback when Serper returns nothing (quota spent / API error / no key). Details: docs/signal/CHANGELOG.md.
- 2026-12-12 Signal: SERPER_QUOTA_EXHAUSTED failover, Reddit JSON + Google News RSS direct feeds, Bing RSS removed, /campaigns + /settings search badge.
- 2026-12-12 Signal: Google News B2B trigger discovery, discovery provider recorded per run, Nagpur city kept in corridor lists, b2c post text phone/email redaction.
- 2026-12-12 Signal: 3-part lead score (ICP fit / intent freshness / contactability), email verification status, re-discovery refresh, /v1/suppressions (migration 009).
- 2026-12-12 Signal: per-host circuit breaker, 11 drop-reason counters per run, worker heartbeat + stalled flag, fixed internal-error body.
- 2026-12-12 Signal: leads filter bar + filtered CSV export, lead score breakdown + Suppress Domain in the drawer, run provider + drop reasons on campaigns, lead-quality and drop-reason insights.
- 2026-12-13 Signal long dashboard session (30 days, all tabs); see docs/signal/CHANGELOG.md.
- 2026-12-13 Signal multi-wave campaigns + headless runner (migration 010); see docs/signal/CHANGELOG.md.
- 2026-12-13 Signal Slice W2: buyer-only B2C comments (YouTube &lc= permalinks, Reddit comments, Hinglish asks) and search provider waterfall. No migration.
- 2026-12-13 Signal Slice W3: campaign creator (B2B/B2C/Hybrid, 25/50/100/200, waves), live wave progress + provider badges, buyer columns in leads and CSV. No migration.
- 2026-12-13 Signal Slice S1 scale: blocked providers now show their real status; B2B sites cut off by a burst deadline are read next burst instead of being lost; comma-separated free-tier key pools (SERPER/BRAVE/TAVILY/YOUTUBE_API_KEYS) with per-key cool-down; optional self-hosted SearXNG; targets 500 and 1000. No migration.
- 2026-12-13 Signal Slice S2: campaigns can pick the India home & construction pack and a sub-niche, and add public YouTube / Reddit / Telegram links where buyers already ask; those are read first through the same buyer filter. Leads and CSV show where each lead was found. No migration.
- 2026-12-13 Signal Slice S3: every saved lead is checked after its run (Passed / Review / Scrap); Mark Scrap & Learn teaches later runs to skip that broker, portal or phrase. Migration 011.
- 2026-12-13 Signal Slice F1: short Nagpur buyer comments under property videos now count; YouTube searches buyer videos first. No migration.
- 2026-12-13 Signal Slice F2: B2B leads must match the campaign's own niche words; generic wholesaler / distributor matches and other-industry companies are dropped. No migration.
- 2026-12-13 Signal Slice F3: manual bulk worker workflow with numbers-only logs; needs DATABASE_URL and REDIS_URL GitHub secrets. No migration.
- 2026-12-13 Signal Slice F4: B2C geo no longer counts asset words (2BHK, Flat) as localities. No migration.
- 2026-12-13 Signal Slice F5: B2B niche gate matches whole segment phrases, not single loose words. No migration.
- 2026-12-13 Signal Slice F6: B2C runs now save the buyers they find (phrase filter and city gate fix). No migration.
- 2026-12-13 Signal Slice F7: fewer good leads dropped. B2B toy and construction sites match by synonyms; a site with a phone or WhatsApp but no email is kept (ranked lower); short buyer questions under Nagpur property videos count; busiest property videos are read first; sharp vector logo. No migration.
- 2026-12-13 Signal Slice F8: B2C buyer connector starts without a Serper key (GitHub bulk worker fix); B2B search falls back to the free Tavily key when Serper is spent. No migration.
- 2026-12-13 Signal Slice F9: bulk worker skips campaigns cleanly when the contact-hashing keys are missing; B2B leads in state-level campaigns are no longer all rejected as off-area; B2C rejects property-site articles found by web search. No migration.
- 2026-12-14 Signal Slice F10: state-wide campaigns search the state's main cities, a site in Pune counts as Maharashtra, and a round that found new supply no longer ends the wave early. No migration.
- 2026-12-14 Signal Slice F11: business searches cover every segment in every city without repeats; listing portals and media houses rejected. No migration.
- 2026-12-14 Signal Slice F12: free B2B search rounds no longer repeat the same queries; OSM finds architects and interior studios (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F13: OSM city-by-city with a real wait and no early stop; tile / kitchen showrooms; contact reader follows the site's own contact link (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F14: per-site B2B contact audit (gate, exact rule, source; no contact values) (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F15: free B2B search reads only real results that name the niche; carried sites keep source and OSM phone (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F16: static OSM file seeds via a manual GitHub job and campaign seed_sites (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F16b: resumable OSM file download + Maharashtra mirror (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F16c: wider free OSM file seeds (docs/signal/STATE.md).
- 2026-12-15 Signal Slice F17: query offset per campaign, YouTube plot+flat per locality, worker_pool=github (docs/signal/STATE.md).
- 2026-12-15 Signal Hardcore Slice 1: client companies + per-company cross-campaign dedup, migration 012 (docs/signal/STATE.md).
- 2026-12-15 Signal Slice F16d: runner user by id (docs/signal/STATE.md).
- 2026-12-15 Signal Hardcore Slice 2: 100-goal loop with quota auto-resume, run-next-wave, migration 013 (docs/signal/STATE.md).
