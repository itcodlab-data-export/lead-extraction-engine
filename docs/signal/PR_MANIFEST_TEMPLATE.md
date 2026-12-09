# PR Manifest (copy into every Signal PR description)

| Field | Value |
|---|---|
| Milestone | M0 / M1 / M2 / M3 / M4 |
| Changed SIG IDs | e.g. SIG-04, SIG-09 |
| Affected files | list every path (must be inside the isolated Signal paths) |
| Root append-only edits | STATE.md / CHANGELOG.md: yes/no (additions at end only) |
| Tests added/changed | file::test names |
| Test evidence | exact command, exit code, pass/fail counts |
| Guard evidence | `tools/signal/signal_bug_risk_guard.py` output |
| Legacy rules evidence | `tools/check_pr_rules.py` output |
| Incident IDs | dev_incidents / L-xxx lesson IDs, or none |
| Doc updates | docs/signal/STATE.md, CHANGELOG.md, SIG_REGISTER.md (+ others) |
| HITL needed | secrets / OAuth / deploy items, or none |
