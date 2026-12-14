"""The Signal static guard. Gates: legacy (zero legacy edits), docsync, static (code+UI rules), secrets, pii.
Usage: python tools/signal/signal_bug_risk_guard.py [--base origin/main] [--gate all|legacy|docsync|static|secrets|pii]
Exit 0 = clean, 1 = violations (printed as rule:file:line, values redacted)."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_rules as R

ALLOWED = ("docs/signal/", "migrations_signal/", "signal_platform/", "apps/web/", "tests/signal/", "tools/signal/",
           "deploy/docker-compose.signal.yml", ".github/workflows/signal-ci.yml", ".github/workflows/signal_bulk_worker.yml",
           ".github/workflows/signal_osm_seed.yml")
APPEND_ONLY = ("STATE.md", "CHANGELOG.md", "ARCHITECTURE.md")   # owner-approved append-only root files
CODE_ROOTS = ("signal_platform/", "migrations_signal/", "apps/web/src/")
SCAN_ROOTS = CODE_ROOTS + ("docs/signal/", "tests/signal/", "apps/web/")
SKIP_PARTS = ("node_modules/", ".next/", "test-results/", "playwright-report/", "__pycache__/")
DOC_SYNC = ("docs/signal/STATE.md", "docs/signal/CHANGELOG.md", "docs/signal/SIG_REGISTER.md")

def git(*a):
    return subprocess.run(["git", *a], capture_output=True, text=True, check=True).stdout

def resolve_base(base):
    for b in ([base] if base else []) + ["origin/main", "main"]:
        if subprocess.run(["git", "rev-parse", "--verify", "-q", b], capture_output=True).returncode == 0: return b
    raise SystemExit("guard: no base ref (origin/main or main) found")

def changes(base):
    """[(status, path, old_path)] for branch commits + staged + unstaged + untracked vs base."""
    out = []
    for line in git("diff", "--name-status", "-M", base).splitlines():
        p = line.split("\t"); st = p[0][0]
        out.append((st, p[-1], p[1] if st in "RC" else p[-1]))
    out += [("A", p, p) for p in git("ls-files", "--others", "--exclude-standard").split("\n") if p]
    return out

def legacy_gate(base, ch):
    bad = []
    for st, path, old in ch:
        for p in {path, old}:
            if p.startswith(ALLOWED): continue
            if p in APPEND_ONLY and st == "M" and p == path:
                old_txt, new_txt = git("show", f"{base}:{p}"), open(p, encoding="utf-8").read()
                if R.append_only(old_txt, new_txt): continue
                bad.append(f"legacy_append_only:{p}: existing lines changed (only appends at the end are allowed)")
            else:
                bad.append(f"legacy_touched:{p}: status {st} (legacy files must not be modified/renamed/deleted)")
    return bad

def docsync_gate(ch):
    paths = {p for _, p, _ in ch}
    if any(p.startswith(("signal_platform/", "migrations_signal/")) for p in paths):
        return [f"doc_sync:{d}: must be updated with signal_platform/ or migrations_signal/ changes" for d in DOC_SYNC if d not in paths]
    return []

def scan_files():
    files = git("ls-files", "--cached", "--others", "--exclude-standard", "--", *SCAN_ROOTS).split("\n")
    return sorted(f for f in set(files) if f and os.path.isfile(f) and not any(s in f for s in SKIP_PARTS))

def _read(f):
    try: return open(f, encoding="utf-8").read()
    except (UnicodeDecodeError, OSError): return None

def content_gates(which, files):
    bad = []
    for f in files:
        t = _read(f)
        if t is None: continue
        hits = []
        if which in ("all", "static"):
            if f.startswith(CODE_ROOTS) and f.endswith(R.CODE_EXT): hits += R.code_rules(f, t)
            if f.startswith("apps/web/src/") and f.endswith(R.UI_EXT): hits += R.ui_rules(f, t)
        if which in ("all", "secrets"): hits += R.secret_rules(t)
        if which in ("all", "pii"): hits += R.pii_rules(t)
        bad += [f"{n}:{f}:{i}: {m}" for n, i, m in hits]
    return bad

def main(argv):
    base = argv[argv.index("--base") + 1] if "--base" in argv else None
    which = argv[argv.index("--gate") + 1] if "--gate" in argv else "all"
    base = resolve_base(base); bad = []
    if which in ("all", "legacy", "docsync"):
        ch = changes(base)
        if which in ("all", "legacy"): bad += legacy_gate(base, ch)
        if which in ("all", "docsync"): bad += docsync_gate(ch)
    if which in ("all", "static", "secrets", "pii"):
        files = scan_files(); bad += content_gates(which, files)
    for b in bad: print("VIOLATION", b)
    print(f"signal_bug_risk_guard: gate={which} base={base} violations={len(bad)}")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv))
