# The Signal v2.3 - STATE

Branch: `feat/the-signal-v23` (local; owner pushes). Updated: 2026-12-09 (UTC).

## Phase
Milestone 0 DONE. Milestone 1 DONE. Milestone 2 DONE. Milestone 3 DONE. Milestone 4 DONE (Meta Lead Ads webhook, reverse CAPI, 105-signal catalog, recipe compiler, isolated intent judge, SIG-40 learning, mail vault, WhatsApp, unified DNC, AES-256-GCM backup/restore/tombstone drill). All 40 SIGs built locally; live credentials + deploy + load/soak = HITL.

## Active blockers
- Canonical spec: owner's PDF `The_Signal_v2.3___Master_Execution_Prompt.pdf` (2026-12-09).
- B1 RESOLVED 2026-12-09: owner approved a one-line append to root ARCHITECTURE.md naming signal-ci.yml (guard allows append-only on STATE.md, CHANGELOG.md, ARCHITECTURE.md). Old note: legacy `tests/test_repo_rules.py::test_architecture_names_every_module_and_workflow` requires `signal-ci.yml` (and any top-level `tools/*.py`, so guard/backup tools live in `tools/signal/`) to be named in root ARCHITECTURE.md. Needs owner approval for a one-line append to root ARCHITECTURE.md (asked 2026-12-09). Until then legacy `pytest tests` = 1 failure (57 pass).
- B2: `.claude/settings.local.json` (agent permission allow-list) was not created: the agent's own safety classifier refused an agent-written self-permission file. Owner may create it by hand.
- B3: shadcn registry and cdn.playwright.dev blocked in this sandbox; plugin marketplace `claude-plugins-official` not available (see memory/UI_QA_RUNBOOK.md).
- B4 RESOLVED 2026-12-09: PR #7 `signal-ci / gates` failed at the PG client install step (`Unable to locate package postgresql-client-16`, runner image drift). Fixed with a version-checked install step with PGDG fallback; see lessons/L-006.md.
- Branch is pushed and PR #7 is open; merge is the owner's decision after all checks are green.
- B5 RESOLVED 2026-12-10: first live Render deploy crashed (missing `requests` dep in signal_platform/requirements.txt). Fixed and verified locally (clean venv import OK, legacy pytest 58/58); fix pushed on branch, owner merge pending (see Exact next action).

## Exact next action
Owner: merge the deploy-fix PR (adds `requests` to signal_platform/requirements.txt) once CI is green, so Render's next auto-deploy picks it up; then plug live env vars (see the final delivery report HITL checklist); then staging deploy + load/soak tests before any production claim.
