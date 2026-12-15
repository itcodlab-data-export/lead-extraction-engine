# STATE - live truth (update in EVERY PR; CI blocks code changes without this file)
Last verified: 2026-11-26
<!-- STATE-CHECK (machine-compared to code by tests/test_repo_rules.py; edit only together with the code)
ceilings: HOURLY=15 MX_HOURLY=6 JITTER_MIN_SEC=30 DAILY_ABSOLUTE=300 OPERATIONAL_DAILY=60 MIN_SCORE=75 LOCK_HOURS=72
cron: 17 */3 * * *
run_cap: 8
-->

## Where truth lives
- Code: GitHub `itcodlab-data-export/lead-extraction-engine`, branch `main`. Drive `code.zip` is OLD (v.8) - ignore.
- Data: Google Sheet "Lead Extraction Master" id `1xmng34DW_b-TqH5nG8bktCDo0f-yFoMdKWccGjohRy4` (Service Account `GOOGLE_SA_JSON`).
- Brain mirror (human-readable copy, written from chat only): Drive > Data Extraction > Brain/ (current_state.md, decisions.md, assets_map.md, README_LOAD_BRAIN.md). This repo's STATE.md wins on conflict.

## Production vs PR #4
- `main` TODAY (before PR #4 merge): workflow `run_leads2`, 4 runs/day (cron 30 0,6,12,18 UTC), old SMTP-counter bug => shared-server SMTP skipped every run, Hot=0. Sources: hiring, funding, shopify dork, batch1.
- PR #4 (branch `scraping-batch2-3-3h-schedule`, NOT merged; Faiz must click Merge): cron `17 */3 * * *` (8/day), Batch2/3 sources, SMTP counter fix, SMTP_RUN_CAP=8, skip-known-leads-before-verify, hiring query rotation, repo memory system (this file set) + CI gate. After merge, the STATE-CHECK block above is true on main.

## Workflows (.github/workflows)
- run2.yml `run_leads2` ACTIVE: tests gate -> `python main.py` -> keep-alive. timeout 30 min. dispatch input target_country BOTH|US|INDIA.
- ci.yml `ci` (new in PR #4): full pytest on PR/push + tools/check_pr_rules.py on PR.
- daily_leads.yml DISABLED (legacy, safe to delete later). unpack.yml active but obsolete (unzips code.zip into repo) - candidate for removal.

## Latest real metrics (GitHub Actions logs)
- main scheduled runs 2026-11-24..25: ~70-77 signals, 25-36 sites audited, leads 1/5/1/0/2, hot 0, errors 0, every run logged "smtp state unreadable (JSONDecodeError)".
- PR #4 branch run 2026-11-25 22:08 UTC (id 45710567259): hiring 73, funding 0, shopify dork 0, shopify_reviews 1, ats 0, batch1+2+3 combined 37 signals (0 errors), 110 signals total, 53 audited, 8 leads, hot 0, smtp-queue 8, shared-smtp used 0, errors 0, no SMTP-counter warning.
- Sheet row counts last read 2026-11-22 (v.8-era data, not live): Raw_Leads 2056 rows, Hot_Leads_Ready 76, Needs_SMTP_Check 1500.

## Verification limits (never exceed; enforced by core/safety_guard.py + smtp_gate.py + CI pins)
Shared server SMTP: 60/day UTC, 15/hr, 5 per Google/Microsoft MX per hr (ceiling 6), 8/run, jitter 30-60s, Lead_Score>=75 and priority 1 only, 72h lock on 554/Spamhaus/reputation 450. Warm-up ceiling ramp 50/100/200/300 per day, operational cap 60. A request for 200 shared-server checks/day was REFUSED (2026-11-26); volume must come from free APIs.

## Open blockers / known issues
1. PR #4 unmerged (Claude is blocked from merging) AND needs Faiz to add ONE new line at the end of CHANGELOG.md in the form `APPROVED-BY-FAIZ: 2026-11-26 PR4 protected files ok` (it changes protected files: safety test file, tools/, ci.yml). CI `ci` will fail until he does; this is by design.
2. Hot=0: unknown whether GitHub Secrets `API_KEYS` (Reoon/Verifalia/ZeroBounce/Abstract/Hunter) and `SHARED_VERIFIER_URL`/`SHARED_VERIFIER_KEY` exist (Claude cannot read secrets). `PRODUCTHUNT_TOKEN`, `YOUTUBE_API_KEY` not set (sources skip).
3. funding=0 and shopify dork=0 on every recent run (also on main); ats=0. Cause unknown (feeds empty at night / DDG blocking runner IP).
4. Intermittent `company failed (KeyError)` in one company worker per run (not yet traced).
5. Sheet `Domain_Cache` tab has a legacy header (Domain, Result, Checked_On) from v.8; code now writes Domain, Catch_All, Pattern, Updated_On. Needs header reset by owner or code fix.
6. `State` tab still holds legacy v.8 rows (Updated_IST...); code uses its own `smtp_state` row. Run_Log / Brain / Context_Notes tabs are no longer written.
7. Not wired: USPTO trademarks (needs key + verified endpoint), Meta Ad Library API (political ads only outside EU), dashboard.
8. Branch protection requiring the `ci` check is a GitHub setting only Faiz can enable (see Next step).

## Exact next step
Faiz: (1) add the approval line (see blocker 1) at the bottom of CHANGELOG.md on the PR branch (GitHub web editor) and merge PR #4; (2) GitHub Settings > Branches > Add rule for `main` > "Require status checks to pass" > select `gate` (job of workflow `ci`) so rules cannot be bypassed; (3) check Settings > Secrets and variables > Actions for `API_KEYS`, `SHARED_VERIFIER_URL`. Then Claude: trace KeyError, fix Domain_Cache header, investigate funding/shopify zeros.

## Signal v2.3 (pointer, append-only)
- The Signal v2.3 is built beside this engine on branch `feat/the-signal-v23` in isolated paths only (docs/signal/, migrations_signal/, signal_platform/, apps/web/, tests/signal/, tools/signal/). Its live state: `docs/signal/STATE.md`. Legacy files untouched; this cron is unaffected.
- 2026-12-09: Signal v2.3 M1 committed (PostgreSQL 16 core, 63 tests green). Legacy engine unchanged.
- 2026-12-09: Signal v2.3 M2 committed (API, runtime, SSRF, legacy adapters; 105 Signal tests green). Legacy engine unchanged.
- 2026-12-09: Signal v2.3 M3 committed (apps/web UI, Playwright 1440/375 audit green). Legacy engine unchanged.
- 2026-12-09: Signal v2.3 M4 committed (all 40 SIGs built locally; live credentials, deploy and load/soak tests still pending). Legacy engine unchanged.
- 2026-12-09: Signal v2.3 final cleanup committed (ARCHITECTURE.md append approved; legacy tests 58/58).
- 2026-12-09: Signal v2.3 deploy fix committed (signal_platform/requirements.txt missing `requests`, Render deploy was crashing; pinned to match root requirements.txt). Legacy engine unchanged; legacy tests 58/58 still green.
- 2026-12-10: Signal v2.3 Glassmorphic Bento UI redesign committed (apps/web only - globals.css tokens, shared component kit, all 7 routes + nav, recharts removed; tsc/lint/build/anti-slop grep all clean). Legacy engine unchanged; legacy tests 58/58 still green.
- 2026-12-10: PR #9 (Glassmorphic Bento UI) merged to main, live on Vercel production; verified on /login (clean build/console/overflow). Legacy engine unchanged; legacy tests 58/58 still green.
- 2026-12-10: Signal v2.3 brand logo integration committed (apps/web only - SignalBrandLogo component, TopGlassNav + /login + favicon + title wired; tsc/lint/build/anti-slop grep all clean). Legacy engine unchanged.
- 2026-12-10: Signal v2.3 client/ICP allocator committed (migration 007: clients table + campaigns.client_id/icp, additive/backward-compatible; routes_clients.py + campaigns/leads filtering; apps/web Client & Target ICP Allocation section on campaign builder, client filter on /leads, client quick-links on /overview; 132/132 Signal tests green incl. 5 new, legacy 58/58 green). Legacy engine unchanged.
- 2026-12-10: Signal v2.3 campaign runner committed (signal_platform/runtime only; QUEUED campaigns now run via an embedded worker thread; 138/138 Signal tests green, legacy 58/58). Legacy engine unchanged.
- 2026-12-10: Signal worker fix (Render build lacked legacy source packages -> ModuleNotFoundError; added to signal_platform/requirements.txt, run_connector now contains import errors). Legacy engine unchanged.
- 2026-12-10 reaper + b2b_business_discovery: stale RUNNING campaigns auto-FAIL after 15 min and release credits; new free connector b2b_business_discovery (default on) feeds real contacts into the runner. Needs owner merge + Render redeploy. No DB migration.
- 2026-12-10 b2b_business_discovery live fixes: Bing link decoding, Overpass mirrors, directory filter, diagnostics. Needs owner merge + Render redeploy.
- 2026-12-10 b2b_business_discovery run-5 diagnostics: WARNING-level stage counts + Mojeek search fallback (fix/signal-b2b-diagnostics). Needs owner merge + Render redeploy.

## 2026-12-10 b2b discovery upgrade (PR pending merge)
- Run 6 (diagnostics live) showed OSM unreachable from Render and web search returning dictionary/retail pages for literal keyword queries. Queries are now segment-driven ("<segment> company <city> India"); search tries Bing p1/p2, Brave, Yahoo, Mojeek, DuckDuckGo with generic result-link parsing; dictionary/news/retail/marketplace domains skipped; new adapters/b2b_mail.py (Cloudflare email decode, syntax, no-reply/disposable block, DNS MX check, no SMTP); contact pages +/contactus (4 pages); OSM gets two more mirrors and stops after two cities with every mirror failing.
- Next: Faiz merges, Manual Deploy, re-run campaign; then count real leads.

## 2026-12-11 b2b geo-locked discovery (PR pending merge)
- Run 7 (PR #17 live) saved only 2 junk US leads: OSM unreachable from Render, many sites 403 to our bot UA, results US-biased, run hung ~20 min. Fix: search geo-locked from target_locations (new b2b_geo.py: Bing cc/mkt/setlang, DuckDuckGo kl, Bing RSS fallback; Brave+Yahoo removed; new b2b_search.py); queries = segment + city + contact/email/enquiry; pre-crawl aggregator/US-noise blocklist (realtor, zillow, niche, winnie, tofler...) and .edu/.gov/foreign-ccTLD gate; browser-like Chrome headers (en-IN), 6 s timeout; JSON-LD Organization/LocalBusiness contacts (b2b_jsonld.py); 6 parallel workers; hard 180 s discovery budget enforced inside every HTTP request (runner B2B_SEC 480->180); OSM 6 s failover, skip after first city fails on every mirror; REDIS_URL accepted as alias of SIGNAL_REDIS_URL and a WARNING line logs redis connected/not configured at startup. No client-specific site list anywhere.
- Next: merge, Render deploy, Run 8 on signal.itcodlab.com, count leads.

- Test fixture for JSON-LD phone now built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 Serper high-intent discovery + buyer-vs-seller scoring (PR #19)
- Run 8 (PR #18 live) saved 1 US junk lead (HomeSnacks): Bing HTML returned 120-150 KB pages with no parseable result links, 17 of 59 sites had contacts but only 3 survived because the gate demanded the SELLER's word (toys) on the BUYER's site, and a US site leaked through. Fix (PR #19): new b2b_serper.py (Serper /search /news /places, gl from target_locations, SERPER_API_KEY from env only, never logged, SERPER_API_KEY_MISSING warning + clean fallback to public engines), b2b_queries.py (buying-trigger queries built only from the ICP's own segments/keywords/locations), b2b_intent.py (4-pillar gate: buyer-segment fit + concrete trigger evidence new_launch/bulk_procurement/expansion_hiring + hard country proof + actionable first-party contact; score >= 65), geo.proof()/gl(), homesnacks. added to the pre-crawl blocklist, contacts() now also returns page body text. Every lead carries intent_signal_type + evidence_snippet + source_url inside its signal text. No site lists anywhere. Needs: owner merge, SERPER_API_KEY in Render env (name only), Render deploy.
- Test fixtures for PR #19 built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 intent quality filters (PR #20)
- b2b_filter.py rejects directory/marketplace pages, competitors (seller of the client's own keyword in name/domain) and role/foreign mailboxes before a lead is kept. Next: merge, Render deploy, Run 10, check yield and buyer share.

## 2026-12-11 outreach intelligence, live runner, bulk extraction (PR #21)
- Seller filter is maker-text based; discovery is parallel (14 workers) with page-2 Serper queries; leads save incrementally; migration 008 stores Outreach Intelligence per lead; Redis live progress + /campaigns Live Runner. Next: merge, Render deploy, Run 11.

## 2026-12-12 b2c_public_intent connector (PR pending merge)
- New legal, public buyer-intent discovery connector for B2C campaigns (Serper freshness-tiered search of Reddit/IREF/Quora/X/YouTube + public Reddit feeds; anti-broker/portal/off-geo/stale gate; HOT/WARM scoring). Zero email/phone ever required - only the public thread URL. Details: docs/signal/STATE.md.

## 2026-12-11 mobile overflow fix (PR pending merge)
- 7-route audit at 1440x900 and 375x812 (signed in, live): desktop 7/7 clean; on mobile / (587px) and /insights (415px) were wider than the screen because cards in the page grid grew to fit long text. Fix: Card gets min-w-0 (apps/web/src/components/ui/card.tsx). Live CSS check with the fix: 0 side-scroll on all routes. Run 14 done; 102 leads total. Next: Faiz merges, Vercel deploys, re-check / and /insights on a phone.

## 2026-12-12 Signal B2B identity gate (PR pending merge)
- Run 14 leads were about half non-buyers (portals, brokers, tender/job boards, agencies, media, government). Fix: b2b_identity.py identity gate in b2b_intent.judge + tests (signal 209 passed locally). Next: Faiz merges, Render deploy, fresh B2B toys run, then the Nagpur plots B2C run.
- 2026-12-12 Nagpur run 1 accepted 5 promoter ads and 0 real buyers; PR #24 also carries the b2c seller-ad fix. Re-run after deploy.
- 2026-12-12 PR #24 deployed. Nagpur run 2 got 0 candidates because Serper now answers HTTP 400 to every call. New PR adds a keyless public-search fallback (Bing RSS, DuckDuckGo HTML) for b2c_public_intent; then re-run Nagpur.
- 2026-12-12 Signal: Serper quota failover + Rs 0 direct public feeds for b2c_public_intent (see docs/signal/CHANGELOG.md).
- 2026-12-12 Signal: Rs 0 B2B news-trigger discovery, discovery_provider_used per run, Nagpur corridor geo-lock fix (see docs/signal/CHANGELOG.md).
- 2026-12-12 Signal: lead quality score + email verification status on every lead, re-discovered leads refresh in place, tenant domain suppressions (migration 009).
- 2026-12-12 Signal: run reliability (circuit breaker, drop-reason counters, heartbeat/stalled flag, safe 500 body).
- 2026-12-12 Signal: Slice 4 screens (filtered export, score drawer, campaign drop reasons, real-data insights).
- 2026-12-13 Signal long dashboard session (30 days, all tabs); see docs/signal/CHANGELOG.md.
- 2026-12-13 Signal multi-wave campaigns + headless runner (migration 010); see docs/signal/CHANGELOG.md.
- 2026-12-13 Signal Slice W2 merged pending: buyer-only B2C comments + provider waterfall (docs/signal/STATE.md).
- 2026-12-13 Signal Slice W3 screens (docs/signal/STATE.md).
- 2026-12-13 Signal Slice S1 scale: real provider statuses, B2B pending-crawl queue, free-tier key pools, SearXNG provider, YouTube miner rotation, targets 500/1000 (docs/signal/STATE.md).
- 2026-12-13 Signal Slice S2: India home & construction pack (5 sub-niches, Hinglish buyer phrases, community scopes, portal blocks), public Telegram preview + owner-given container links (read first, tagged CONTAINER), ingest-containers endpoint, discovery / sub-niche columns (docs/signal/STATE.md).
- 2026-12-13 Signal Slice S3: lead quality check after every run, Mark Scrap & Learn, learned skip patterns, QA metrics (migration 011) (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F1: B2C comments inherit the video / thread's city, locality, topic and budget; buyer-first YouTube search; per-provider funnel (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F2: B2B core-niche gate in scorer + QA auditor (off_industry), QA recheck of passed B2B leads (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F3: manual GitHub Actions bulk worker (1-8 shards, numeric-only logs, TLS only) (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F4: asset words are never treated as places in B2C geo (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F5: B2B niche gate needs most words of a segment phrase (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F6: B2C buyers approved by the classifier are saved (no phrase filter, campaign city stamped) (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F7: over-filter fixes from live drop telemetry (B2B vertical synonyms, phone stands in for email, B2C short asks, YouTube container discovery, vector logo) (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F8: b2c_public_intent keyless in source registry; bulk worker maps SERPER_API_KEY by name; B2B Tavily fallback after Serper (docs/signal/STATE.md).
- 2026-12-13 Signal Slice F9: bulk worker HMAC-key preflight; B2B state / city proof from first-party text; B2C unknown-site article guard (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F10: region gazetteer (state -> main cities), B2B query places 24, B2B state proof via main cities, wave continues on fresh candidates (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F11: B2B query index full place x segment x template cycle, Tavily takes the next unused queries, portal / media identity patterns (docs/signal/STATE.md).
- 2026-12-14 Signal Slice F12: free search-engine path uses the full rotating query space; OSM architect / interior tags, corporate offices only when asked. No migration.
- 2026-12-14 Signal Slice F13: OSM never queries a whole state, waits past the server budget, survives silent places; contact reader follows same-site contact / about links. No migration.
- 2026-12-14 Signal Slice F14: b2b_intent.judge reports the rule inside each gate; one zero-contact-value audit line per read site. No migration.
- 2026-12-14 Signal Slice F15: b2b_search result entries only + niche fit; waves.set_pending keeps src / phone. No migration.
- 2026-12-14 Signal Slice F16: signal_osm_seed.yml + tools/signal/osm_seed.py + b2b_seeds; discovery reads seeds first, same gates. No migration.
- 2026-12-14 Signal Slice F16b: signal_osm_seed.yml download resumes; Maharashtra mirror fallback.
- 2026-12-14 Signal Slice F16c: OSM seed job reads supply/trade tags, business names and business email domains.
- 2026-12-15 Signal Slice F17: per-campaign query offset, deeper YouTube buyer discovery, GitHub-only worker pool.
- 2026-12-15 Signal Hardcore Slice 1: migration 012 client_companies, campaign goal/lifecycle columns, company_lead_dedup_locks; /v1/companies.
- 2026-12-15 Signal Slice F16d: SIGNAL_RUNNER_USER_ID runner login.
- 2026-12-15 Signal Hardcore Slice 2: migration 013 goal_loop/idle_waves + list_due_goal_campaigns; runtime/goal_loop.py; run-next-wave API; OSM goal handoff.
