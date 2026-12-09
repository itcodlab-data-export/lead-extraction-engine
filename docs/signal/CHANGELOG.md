# The Signal v2.3 - CHANGELOG (append-only, newest at bottom, UTC dates)

## 2026-12-09 M0 governance
- docs/signal/ (bootstrap, state, architecture, design system, SIG register, rulebooks, lessons, ADR-001, legacy inventory).
- tools/signal/signal_bug_risk_guard.py + guard_rules.py, .github/workflows/signal-ci.yml (5 gates), deploy/docker-compose.signal.yml.
- signal_platform/requirements.txt + pyproject.toml (isolated deps). tests/signal/conftest.py keeps Signal tests out of legacy CI unless SIGNAL_TESTS=1.

## 2026-12-09 M1 database reliability + anti-saturation core
- migrations_signal/001-004 (roles, RLS, ledger, 15-state campaigns + fencing trigger, leads identity, deliveries, vault/MX caches, lock tables + SECURITY DEFINER lock functions, zero-PII journal, outbox, tombstones).
- signal_platform/db: migrate, session, hmac_keys, credits, state_machine, gates, settle, cache_vault, journal, idempotency, retention.
- tests/signal: harness (fresh PG16 DB per session), 63 tests. L-001 (re-signal reason ordering).
