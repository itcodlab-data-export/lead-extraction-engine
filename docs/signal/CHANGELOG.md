# The Signal v2.3 - CHANGELOG (append-only, newest at bottom, UTC dates)

## 2026-12-09 M0 governance
- docs/signal/ (bootstrap, state, architecture, design system, SIG register, rulebooks, lessons, ADR-001, legacy inventory).
- tools/signal/signal_bug_risk_guard.py + guard_rules.py, .github/workflows/signal-ci.yml (5 gates), deploy/docker-compose.signal.yml.
- signal_platform/requirements.txt + pyproject.toml (isolated deps). tests/signal/conftest.py keeps Signal tests out of legacy CI unless SIGNAL_TESTS=1.
