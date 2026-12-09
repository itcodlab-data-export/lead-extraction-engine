# The Signal v2.3 - STATE

Branch: `feat/the-signal-v23` (local; owner pushes). Updated: 2026-12-09 (UTC).

## Phase
Milestone 0 DONE. Milestone 1 DONE. Milestone 2 DONE. Milestone 3 DONE (apps/web Apple White Clean UI, 7 screens + admin + dev console; tsc/lint/build 0 errors; Playwright 4/4 at 1440x900 + 375x812). Milestone 4 next.

## Active blockers
- Canonical spec: owner's PDF `The_Signal_v2.3___Master_Execution_Prompt.pdf` (2026-12-09).
- B1: legacy `tests/test_repo_rules.py::test_architecture_names_every_module_and_workflow` requires `signal-ci.yml` (and any top-level `tools/*.py`, so guard/backup tools live in `tools/signal/`) to be named in root ARCHITECTURE.md. Needs owner approval for a one-line append to root ARCHITECTURE.md (asked 2026-12-09). Until then legacy `pytest tests` = 1 failure (57 pass).
- B2: `.claude/settings.local.json` (agent permission allow-list) was not created: the agent's own safety classifier refused an agent-written self-permission file. Owner may create it by hand.
- B3: shadcn registry and cdn.playwright.dev blocked in this sandbox; plugin marketplace `claude-plugins-official` not available (see memory/UI_QA_RUNBOOK.md).
- Push/PR is the owner's step (this cloud session cannot push).

## Exact next action
Milestone 4: crm/ (Meta Lead Ads webhook, reverse CAPI), ai/ (catalog, recipe compiler, intent judge, SIG-40 learning), outreach/ (mail vault, WhatsApp, DNC), tools/signal/backup_restore.py drill.
