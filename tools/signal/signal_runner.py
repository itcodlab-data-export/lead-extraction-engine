"""Headless Signal runner (Slice W1). Runs a campaign from a brief without a browser, on the owner's own machine.

Setup (once, on the owner's machine, outside any git repo):
    mkdir -p ~/.itcodlab-auth && chmod 700 ~/.itcodlab-auth
    ~/.itcodlab-auth/runner.env   (chmod 600) holds two lines:
        SIGNAL_API_URL=https://signal-v23-api.onrender.com
        SIGNAL_RUNNER_TOKEN=<the same long random value set on the API service>
Usage:
    python tools/signal/signal_runner.py plan  brief.json
    python tools/signal/signal_runner.py run   brief.json [--export ~/Desktop/leads.csv]
    python tools/signal/signal_runner.py export <campaign_id> ~/Desktop/leads.csv
The token is never printed or logged. A runner.env readable by group/others is refused, and an export path inside a git work
tree is refused (lead files never go into a repo). Polls only while the run is live; stops polling the moment it ends."""
import json
import os
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request

ENV = os.path.expanduser(os.environ.get("SIGNAL_RUNNER_ENV", "~/.itcodlab-auth/runner.env"))
POLL_SEC = 10
LIVE = ("QUEUED", "VALIDATING", "RESERVED", "RUNNING", "FINALIZING", "PAUSE_REQUESTED")
MODES = {"b2b": "B2B", "b2c": "B2C", "b2c_public_intent": "B2C", "hybrid": "HYBRID"}

class RunnerError(SystemExit): pass

def load_env(path=ENV):
    if not os.path.exists(path): raise RunnerError(f"missing {path}")
    if stat.S_IMODE(os.stat(path).st_mode) & 0o077: raise RunnerError(f"{path} must be chmod 600")
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"): out[k.strip()] = v.strip().strip('"').strip("'")
    if not out.get("SIGNAL_API_URL", "").startswith("https://") or len(out.get("SIGNAL_RUNNER_TOKEN", "")) < 32:
        raise RunnerError("runner.env needs SIGNAL_API_URL (https) and SIGNAL_RUNNER_TOKEN (32+ chars)")
    return out

def inside_git(path):
    d = os.path.dirname(os.path.abspath(os.path.expanduser(path))) or "."
    while not os.path.isdir(d): d = os.path.dirname(d)
    r = subprocess.run(["git", "-C", d, "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True, check=False)
    return r.returncode == 0 and r.stdout.strip() == "true"

def _call(base, method, path, token=None, body=None, headers=None, raw=False):
    h = {"Accept": "application/json", **(headers or {})}
    if token: h["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    if data is not None: h["Content-Type"] = "application/json"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = r.read()
    except urllib.error.HTTPError as e:
        raise RunnerError(f"{method} {path} -> HTTP {e.code}") from None
    return payload if raw else json.loads(payload or b"{}")

def session_token(env):
    r = _call(env["SIGNAL_API_URL"], "POST", "/v1/auth/runner", headers={"X-Signal-Runner-Token": env["SIGNAL_RUNNER_TOKEN"]})
    return r["access_token"]

def brief_body(brief):
    target = int(brief.get("target_lead_count") or 25)
    if target not in (25, 50, 100, 200, 500, 1000): raise RunnerError("target_lead_count must be 25, 50, 100, 200, 500 or 1000")
    mode = MODES.get(str(brief.get("mode") or "b2b").lower())
    if not mode: raise RunnerError("mode must be b2b, b2c_public_intent or hybrid")
    conns = {"B2B": ["b2b_business_discovery"], "B2C": ["b2c_public_intent"], "HYBRID": ["b2b_business_discovery", "b2c_public_intent"]}[mode]
    keep = ("client_offering", "target_buyer_segments", "target_keywords", "target_locations", "competitors", "required_contact_fields")
    return {"name": str(brief.get("name") or "Headless run")[:200], "connectors": conns, "credits": target, "campaign_mode": mode,
            "target_lead_count": target, "max_waves": int(brief.get("max_waves") or 4), **{k: brief[k] for k in keep if brief.get(k)}}

def plan(env, brief):
    body = brief_body(brief)
    keys = ("campaign_mode", "client_offering", "target_buyer_segments", "target_keywords", "target_locations", "competitors", "target_lead_count", "max_waves")
    return _call(env["SIGNAL_API_URL"], "POST", "/v1/campaigns/plan", session_token(env), {k: body[k] for k in keys if k in body})

def export(env, cid, out, token=None):
    if inside_git(out): raise RunnerError("refusing to write leads inside a git repository")
    data = _call(env["SIGNAL_API_URL"], "GET", f"/v1/exports/leads.csv?campaign={cid}", token or session_token(env), raw=True)
    path = os.path.abspath(os.path.expanduser(out))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh: fh.write(data)
    return path, max(0, data.count(b"\n") - 1)

def run(env, brief, out=None, sleep=time.sleep):
    tok, base = session_token(env), env["SIGNAL_API_URL"]
    cid = _call(base, "POST", "/v1/campaigns", tok, brief_body(brief))["id"]
    print(f"campaign {cid} queued")
    started = time.time()
    while True:
        if time.time() - started > 50 * 60: tok, started = session_token(env), time.time()   # runner JWT lasts 60 min
        d = _call(base, "GET", f"/v1/runs/{cid}/progress", tok)
        w, f = d.get("wave") or {}, d.get("funnel") or {}
        print(f"Wave {w.get('current', '-')}/{w.get('total', '-')} · {f.get('leads_accepted', 0)} leads · {d.get('state')}")
        if d.get("state") not in LIVE: break
        sleep(POLL_SEC)
    print(f"stop_reason={d.get('stop_reason')} drops={json.dumps(d.get('drop_reasons') or {})}")
    if out: print("exported {} ({} rows)".format(*export(env, cid, out, tok)))
    return d

def main(argv):
    if len(argv) < 2 or argv[0] not in ("plan", "run", "export"): raise RunnerError(__doc__)
    env = load_env()
    if argv[0] == "export":
        if len(argv) < 3: raise RunnerError("export <campaign_id> <out.csv>")
        print("exported {} ({} rows)".format(*export(env, argv[1], argv[2]))); return 0
    with open(argv[1], encoding="utf-8") as fh: brief = json.load(fh)
    if argv[0] == "plan": print(json.dumps(plan(env, brief), indent=2)); return 0
    out = argv[argv.index("--export") + 1] if "--export" in argv else None
    run(env, brief, out); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
