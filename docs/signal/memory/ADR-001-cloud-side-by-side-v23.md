# ADR-001: The Signal v2.3 built side-by-side inside lead-extraction-engine

Status: accepted (owner, 2026-12-09, Option A). Date: 2026-12-09 (UTC).

## Context
The legacy extraction engine runs in production every 3 hours (`run2.yml`, cron `17 */3 * * *`) writing to a Google Sheet. The Signal v2.3 (multi-tenant intent + CRM + outreach + learning OS) must reuse its scraping/signal code without risk to that cron.

## Decision
- Build in isolated new paths only (see AGENT_BOOTSTRAP.md). Separate dependencies (`signal_platform/requirements.txt`, `pyproject.toml`) so the legacy cron environment is unchanged.
- Root `STATE.md`/`CHANGELOG.md`: append-only pointer entries only (needed because legacy `tools/check_pr_rules.py` requires both in every non-doc change).
- Guard and backup tools live in `tools/signal/` (not top-level `tools/`), because legacy `tests/test_repo_rules.py` requires every top-level `tools/*.py` to be named in root `ARCHITECTURE.md`, which must stay untouched.
- JSON files needed by Signal are re-included by nested `.gitignore` files (root `.gitignore` ignores `*.json` and must stay untouched).
- Signal tests are excluded from the legacy `pytest tests` run unless `SIGNAL_TESTS=1` (`tests/signal/conftest.py`), so legacy CI/hooks keep their current environment.
- Legacy modules are reused only via read-only adapters in `signal_platform/adapters/` (import + call, never edit).
- Database: standard PostgreSQL 16 (Neon Free compatible: 100 CU-hrs / 1 GB, idle-zero-poll so compute auto-suspends).

## Consequences
- Zero legacy behaviour change; legacy CI keeps passing.
- Application rollback = redeploy previous release; database = forward-fix migration or verified restore (never down-migrations on live data).
