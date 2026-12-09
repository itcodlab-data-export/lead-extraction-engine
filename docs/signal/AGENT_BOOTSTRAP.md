# The Signal v2.3 - AGENT BOOTSTRAP (read this first, every session)

Zero chat-history dependency: everything an agent needs is in this folder. Never rely on old chats or summaries.

## Mandatory startup order
1. `docs/signal/STATE.md` - current milestone, blockers, exact next action.
2. `docs/signal/SIG_REGISTER.md` - the 40 requirements, where each is enforced, its tests.
3. `docs/signal/rulebooks/` - security_rls, credit_ledger, anti_saturation, ui_apple_clean_system, debugging_protocol.
4. `docs/signal/lessons/` - every L-xxx card (repeat-bug prevention).
5. Only for code work: `docs/signal/ARCHITECTURE.md`, `docs/signal/DESIGN_SYSTEM.md`, `docs/signal/memory/`.

## Boundaries (enforced by `tools/signal/signal_bug_risk_guard.py` + `.github/workflows/signal-ci.yml`)
- New work ONLY in: `docs/signal/`, `migrations_signal/`, `signal_platform/`, `apps/web/`, `tests/signal/`, `tools/signal/`,
  `deploy/docker-compose.signal.yml`, `.github/workflows/signal-ci.yml`.
- Root `STATE.md` and `CHANGELOG.md`: append-only additions at the end (approved by owner 2026-12-09, Option A). Every other legacy file: never modify, rename, move or delete.
- Legacy engine (`main.py`, `core/`, `sources/`, root `tests/`, `tools/check_pr_rules.py`, existing workflows) is reused only through read-only wrappers in `signal_platform/adapters/`.
- Frozen: `lead-sending-engine` (code freeze to 2026-12-18), itcodlab.com, live production DBs, Drive Brain docs.

## Working contract
- 1 file = 1 job, files < 150 lines. Standard PostgreSQL 16 SQL only (no extensions).
- Every change to `signal_platform/` or `migrations_signal/` updates `docs/signal/STATE.md`, `CHANGELOG.md`, `SIG_REGISTER.md` (Doc-Sync Gate).
- Every PR fills `docs/signal/PR_MANIFEST_TEMPLATE.md` (changed SIG IDs, files, tests, incident IDs, doc updates).
- Bugs: follow `rulebooks/debugging_protocol.md` (evidence -> one hypothesis -> failing test -> root fix -> guard -> lesson card). 3 failed fixes on one bug = stop and report.
- Never print secrets, DB URLs with passwords, tokens or real PII anywhere (stdout, logs, commits, lessons, memory).
- Human stops only for: live secrets/OAuth, destructive or legacy edits / main push / deploys, circuit breaker.

## How to run
- Tests: `SIGNAL_TESTS=1 python -m pytest -q tests/signal` (needs PostgreSQL 16 + Redis 7; see `deploy/docker-compose.signal.yml`).
- Guard: `python tools/signal/signal_bug_risk_guard.py --base origin/main`.
- Legacy rules: `python tools/check_pr_rules.py origin/main`.
- Legacy CI stays green: `tests/signal/conftest.py` keeps Signal tests out of the legacy `pytest tests` run unless `SIGNAL_TESTS=1`.
