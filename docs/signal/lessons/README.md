# Lessons (permanent bug-class cards)

One file per bug class: `L-xxx.md` (L-001, L-002 ...). Written after every root-caused bug, per `rulebooks/debugging_protocol.md`.

Card format:
- ID / date (UTC) / milestone / SIG IDs
- Symptom (exact error, exit code, file:line) - no secrets, no PII
- Root cause (one sentence: "X failed because Y at Z")
- Regression test (file::test)
- Fix (file, minimal change)
- Guard added (rule name in `tools/signal/guard_rules.py`, or "not statically detectable" + why)
- How to never repeat it (one line)
