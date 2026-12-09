# UI QA runbook (Milestone 3 gate)

1. `SIGNAL_TESTS=1 python tests/signal/qa_seed.py /tmp/signal_qa.json` - fresh PostgreSQL 16 DB with fake workspaces/leads; writes a 0600 file outside the repo (DSN, ephemeral test logins and test HMAC keys; nothing printed).
2. Start the API with values read from that file (`SIGNAL_APP_DSN`, `CONTACT_LOCK_HMAC_KEY`, `ERASURE_HMAC_KEY`, a random `JWT_SECRET`, `SIGNAL_REDIS_URL`): `uvicorn signal_platform.api.app:create_app --factory --port 8000`.
3. `cd apps/web && npx tsc --noEmit && npm run lint && npm run build && npx next start -p 3000`.
4. `npx playwright test` (projects desktop-1440 = 1440x900, mobile-375 = 375x812). Screenshots: `apps/web/test-results/qa/` (git-ignored).
Audit per screen (`e2e/audit.ts`): body canvas `#F5F5F7`, white `#FFFFFF` surfaces present, no banned colours (`#FAF9F6 #F5F4EF #D97757 #CC785C`), no gradients, no `animate-ping/pulse` classes, zero infinite CSS animations, zero horizontal overflow, no "Claude/Anthropic/AI magic" text, zero console/page errors, live API + SSE data present.
Environment notes: shadcn registry (ui.shadcn.com) and `cdn.playwright.dev` are blocked in the cloud sandbox, so primitives were authored in shadcn's structure on Radix (npm) and Playwright 1.63 uses the pre-installed Chromium. `claude plugin install frontend-design|playwright@claude-plugins-official` failed: marketplace not available in this environment.
Note: running `pytest tests/signal` drops every `signal_test_*` DB, including the QA DB - re-seed before a UI run.
