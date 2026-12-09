# The Signal v2.3 - STATE

Branch: `feat/the-signal-v23` (local; owner pushes). Updated: 2026-12-09 (UTC).

## Phase
Milestone 0 DONE. Milestone 1 DONE. Milestone 2 DONE (FastAPI + JWT/RBAC, runtime, outbox/Redis, SSRF, legacy adapters; 105 tests green). Milestone 3 (apps/web UI) next.

## Active blockers
- Canonical spec: owner's PDF `The_Signal_v2.3___Master_Execution_Prompt.pdf` (2026-12-09).
- B1: legacy `tests/test_repo_rules.py::test_architecture_names_every_module_and_workflow` requires `signal-ci.yml` (and any top-level `tools/*.py`, so guard/backup tools live in `tools/signal/`) to be named in root ARCHITECTURE.md. Needs owner approval for a one-line append to root ARCHITECTURE.md (asked 2026-12-09). Until then legacy `pytest tests` = 1 failure (57 pass).
- B2: `.claude/settings.local.json` (agent permission allow-list) was not created: the agent's own safety classifier refused an agent-written self-permission file. Owner may create it by hand.
- Push/PR is the owner's step (this cloud session cannot push).

## Exact next action
Milestone 3: scaffold apps/web (Next.js + Tailwind + shadcn), Apple White Clean screens wired to the API, tsc/lint/build, Playwright 1440x900 + 375x812 QA.
