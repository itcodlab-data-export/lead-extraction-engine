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
