# Rulebook: debugging protocol (verification before completion)

1. Evidence first: full error, stack trace, exit code, exact file:line, real DB/runtime state. No blind guessing.
2. One explicit hypothesis: "X fails because Y at Z".
3. Write a failing regression test that reproduces the exact bug BEFORE editing production code.
4. Minimal root fix at the origin. Re-run the test (must go red -> green).
5. Repeatable bug class -> add a static rule in `tools/signal/guard_rules.py`.
6. Write `docs/signal/lessons/L-xxx.md` (no secrets, no PII).
7. Circuit breaker: 3 consecutive failed fix attempts on one bug -> stop patching, write a root-cause diagnostic report, ask the owner.
8. Iron law: never claim "should work", "probably fixed", "looks clean" or "skipped offline". Completion = fresh command run with recorded command, exit code and pass/fail counts.
9. Production-ready is never claimed before live load/soak tests pass.
