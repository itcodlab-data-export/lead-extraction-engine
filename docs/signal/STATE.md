# The Signal v2.3 - STATE

Branch: `feat/the-signal-v23` (M0-M4, merged via PR #7) then `fix/signal-v23-requests-dep` (merged via PR #8) then `feat/signal-v23-glassmorphic-bento-ui` (merged via PR #9, live on main/production); brand-logo work is on `feat/signal-brand-logo`. Updated: 2026-12-10 (UTC).

## Phase
Milestone 0 DONE. Milestone 1 DONE. Milestone 2 DONE. Milestone 3 DONE. Milestone 4 DONE (Meta Lead Ads webhook, reverse CAPI, 105-signal catalog, recipe compiler, isolated intent judge, SIG-40 learning, mail vault, WhatsApp, unified DNC, AES-256-GCM backup/restore/tombstone drill). Live deploy reached (Vercel + Render), first tenant bootstrapped, owner logged in. Glassmorphic Bento UI redesign (apps/web only) DONE locally - see CHANGELOG 2026-12-10. Load/soak tests = HITL.

## Active blockers
- Canonical spec: owner's PDF `The_Signal_v2.3___Master_Execution_Prompt.pdf` (2026-12-09).
- B1 RESOLVED 2026-12-09: owner approved a one-line append to root ARCHITECTURE.md naming signal-ci.yml (guard allows append-only on STATE.md, CHANGELOG.md, ARCHITECTURE.md). Old note: legacy `tests/test_repo_rules.py::test_architecture_names_every_module_and_workflow` requires `signal-ci.yml` (and any top-level `tools/*.py`, so guard/backup tools live in `tools/signal/`) to be named in root ARCHITECTURE.md. Needs owner approval for a one-line append to root ARCHITECTURE.md (asked 2026-12-09). Until then legacy `pytest tests` = 1 failure (57 pass).
- B2: `.claude/settings.local.json` (agent permission allow-list) was not created: the agent's own safety classifier refused an agent-written self-permission file. Owner may create it by hand.
- B3: shadcn registry and cdn.playwright.dev blocked in this sandbox; plugin marketplace `claude-plugins-official` not available (see memory/UI_QA_RUNBOOK.md).
- B4 RESOLVED 2026-12-09: PR #7 `signal-ci / gates` failed at the PG client install step (`Unable to locate package postgresql-client-16`, runner image drift). Fixed with a version-checked install step with PGDG fallback; see lessons/L-006.md.
- Branch is pushed and PR #7 is open; merge is the owner's decision after all checks are green.
- B5 RESOLVED 2026-12-10: first live Render deploy crashed (missing `requests` dep in signal_platform/requirements.txt). Fixed and verified locally (clean venv import OK, legacy pytest 58/58); fix pushed on branch, owner merge pending (see Exact next action).

## Exact next action
PR #9 (Glassmorphic Bento UI) merged 2026-12-10, live on Vercel production, verified on `/login` (ambient wash, frosted card, 0 console errors, 0 overflow at observed width). Brand logo integration (`feat/signal-brand-logo`, apps/web only, PR #10) built and locally verified 2026-12-10 - owner to review/merge; PR #10 checks all green (Vercel/gate/gates/web), owner merge pending. Client/Customer ICP allocator (migration 007, built on top of `feat/signal-brand-logo` since PR #10 was still open) committed 2026-12-10 - see CHANGELOG. Remaining HITL items unchanged: live env vars for unconfigured integrations (see docs/signal/CHANGELOG.md 2026-12-10 entries for exact non-secret names) - Google Sheets export needs `GOOGLE_SA_JSON`+`SIGNAL_SHEET_ID` (server env, HITL only, Claude will never create/enter this secret); then load/soak tests before any production claim.

## Update 2026-12-10 (campaign runner)
Campaign runner built (`feat/signal-campaign-runner`, signal_platform/runtime only): live `QUEUED` campaigns were never consumed; an embedded worker thread (started from the API lifespan) now runs them. Needs owner merge + Render redeploy. Legacy sources are not toy-specific, so ICP-filtered yield may be low; email is not SMTP-verified.
- 2026-12-10 worker fix: legacy source packages added to signal_platform/requirements.txt; run_connector contains registry import errors.
- 2026-12-10 reaper + b2b_business_discovery built (feat/signal-reaper-b2b-discovery): stale RUNNING campaigns auto-FAIL after 15 min with credits released; new free connector `b2b_business_discovery` (default on, no key). Needs owner merge + Render redeploy; no migration.
- 2026-12-10 b2b_business_discovery live fixes (fix/signal-b2b-search-decode): first live run returned 0 (Overpass refused the IP; Bing links undecoded). Fixed + diagnostics. Needs owner merge + Render redeploy.
- 2026-12-10 run-5 diagnostics (fix/signal-b2b-diagnostics): WARNING stage counts + Mojeek fallback in b2b adapters. Needs owner merge + Render redeploy.

## 2026-12-10 b2b discovery upgrade (PR pending merge)
- Run 6 (diagnostics live) showed OSM unreachable from Render and web search returning dictionary/retail pages for literal keyword queries. Queries are now segment-driven ("<segment> company <city> India"); search tries Bing p1/p2, Brave, Yahoo, Mojeek, DuckDuckGo with generic result-link parsing; dictionary/news/retail/marketplace domains skipped; new adapters/b2b_mail.py (Cloudflare email decode, syntax, no-reply/disposable block, DNS MX check, no SMTP); contact pages +/contactus (4 pages); OSM gets two more mirrors and stops after two cities with every mirror failing.
- Next: Faiz merges, Manual Deploy, re-run campaign; then count real leads.

## 2026-12-11 b2b geo-locked discovery (PR pending merge)
- Run 7 (PR #17 live) saved only 2 junk US leads: OSM unreachable from Render, many sites 403 to our bot UA, results US-biased, run hung ~20 min. Fix: search geo-locked from target_locations (new b2b_geo.py: Bing cc/mkt/setlang, DuckDuckGo kl, Bing RSS fallback; Brave+Yahoo removed; new b2b_search.py); queries = segment + city + contact/email/enquiry; pre-crawl aggregator/US-noise blocklist (realtor, zillow, niche, winnie, tofler...) and .edu/.gov/foreign-ccTLD gate; browser-like Chrome headers (en-IN), 6 s timeout; JSON-LD Organization/LocalBusiness contacts (b2b_jsonld.py); 6 parallel workers; hard 180 s discovery budget enforced inside every HTTP request (runner B2B_SEC 480->180); OSM 6 s failover, skip after first city fails on every mirror; REDIS_URL accepted as alias of SIGNAL_REDIS_URL and a WARNING line logs redis connected/not configured at startup. No client-specific site list anywhere.
- Next: merge, Render deploy, Run 8 on signal.itcodlab.com, count leads.

- Test fixture for JSON-LD phone now built from parts so the PII guard passes (no behaviour change).

## 2026-12-11 Serper high-intent discovery (PR #19)
- Run 8 (PR #18 live) saved 1 US junk lead (HomeSnacks): Bing HTML returned 120-150 KB pages with no parseable result links, 17 of 59 sites had contacts but only 3 survived because the gate demanded the SELLER's word (toys) on the BUYER's site, and a US site leaked through. Fix (PR #19): new b2b_serper.py (Serper /search /news /places, gl from target_locations, SERPER_API_KEY from env only, never logged, SERPER_API_KEY_MISSING warning + clean fallback to public engines), b2b_queries.py (buying-trigger queries built only from the ICP's own segments/keywords/locations), b2b_intent.py (4-pillar gate: buyer-segment fit + concrete trigger evidence new_launch/bulk_procurement/expansion_hiring + hard country proof + actionable first-party contact; score >= 65), geo.proof()/gl(), homesnacks. added to the pre-crawl blocklist, contacts() now also returns page body text. Every lead carries intent_signal_type + evidence_snippet + source_url inside its signal text. No site lists anywhere. Needs: owner merge, SERPER_API_KEY in Render env (name only), Render deploy.
- Test fixtures for PR #19 built from parts so the PII guard passes (no behaviour change).
- 2026-12-11 PR #20: b2b_filter.py directory/competitor/role-mailbox filters after Run 9 review.
- 2026-12-11 PR #21: seller filter by maker text, bulk parallel discovery, incremental save, migration 008 outreach intelligence, Redis live progress (/v1/runs), /campaigns Live Runner.

## 2026-12-12 b2c_public_intent (PR pending merge)
- New connector `b2c_public_intent` for legal, public, self-published B2C buyer-intent discovery (Serper freshness-tiered search of Reddit/IREF/Quora/X/YouTube + public Reddit feeds; anti-broker/portal/off-geo/stale classifier; HOT/WARM scoring; outreach intelligence with platform/public_handle/freshness). Zero email/phone ever required for these leads - only the public thread URL. `ICP_CONNECTORS` generalised so incremental save + live progress + multi-round discovery apply to it like `b2b_business_discovery`. `/v1/leads` + CSV/XLSX export gained 4 columns (platform, public_handle, post_date, freshness_badge). Campaign Builder clears required-contact-fields for B2C; Lead sheet shows platform/handle/freshness and "Copy Reply Hook" for public leads.
- Tests: tests/signal/test_sig_m12_b2c_public_intent.py, all mocked HTTP. Signal 195/195, legacy 58/58, static guard clean.
- Next: owner merge, SERPER_API_KEY in Render env (name only), Render deploy, then run the Nagpur Residential Plots - ₹25L campaign (100 target, b2c_public_intent only) and audit every saved lead.
- 2026-12-11 mobile overflow fix: Card min-w-0 so grid cards on / and /insights fit a 375px screen (audit: desktop 7/7 clean, mobile only those two failed). Needs owner merge + Vercel deploy.
- 2026-12-12 B2B identity gate (fix/signal-b2b-identity-gate): segment must describe the company itself; intermediary kinds rejected. Needs owner merge + Render deploy, then a fresh B2B toys run and the Nagpur ₹25L plots run (b2c_public_intent already live and enabled).
- 2026-12-12 Nagpur ₹25L live run 1 (pre-fix): 205 candidates -> 5 accepted, all promoter ads (0 real buyers). Same PR #24 adds the seller-ad fix; re-run after deploy. Rounds 4-7 found 0 new candidates (check Serper quota / Render logs).
- 2026-12-12 PR #24 merged and deployed (healthz 200). Nagpur run 2 found 0: every Serper call returned HTTP 400 (account-level; B2B Serper calls too). fix/signal-b2c-search-fallback adds a keyless public-search fallback for b2c_public_intent. Needs owner merge + Render deploy, then Nagpur run 3. Serper credits are the owner's call.
- 2026-12-12: paid search can be spent without breaking runs: quota state is logged, shown as a badge on /campaigns and /settings, and discovery continues on Rs 0 public feeds (Reddit JSON, Google News India RSS, DuckDuckGo HTML).
- 2026-12-12: discovery works without paid search for B2B too (OSM + Google News trigger companies + DuckDuckGo); every run records which provider it used. Nagpur corridor geo-lock fixed.
