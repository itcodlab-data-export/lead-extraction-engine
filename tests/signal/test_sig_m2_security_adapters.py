"""M2 gate: SSRF negative suite + DNS-rebinding pinning, source registry, Sheets 429 idempotent upsert,
legacy adapters running the REAL legacy modules over an SSRF-pinned fake network, with zero legacy file edits."""
import io, socket, subprocess
import pytest, urllib3
from signal_platform.security import ssrf, pinned_http, source_registry
from signal_platform.adapters import legacy_sources, sheets_outbox
from signal_platform.db import session, settle
import sigkit as K

PUBLIC = "93.184.216.34"

def res(*ips):
    calls = []
    def f(host, port, *a): calls.append(host); return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]
    f.calls = calls
    return f

@pytest.mark.parametrize("url", ["http://10.0.0.5/", "http://192.168.1.1/", "http://172.16.0.1/", "http://127.0.0.1/",
    "http://169.254.169.254/latest/meta-data/", "http://100.64.0.1/", "http://100.100.100.100/", "http://[::1]/",
    "http://[::ffff:127.0.0.1]/", "http://[::ffff:169.254.169.254]/", "http://[fd00::1]/", "http://[fe80::1]/", "http://0.0.0.0/",
    "http://localhost/", "http://metadata.google.internal/", "file:///etc/passwd", "gopher://x.example.com/",
    "http://user:pw@example.com/", "http://example.com:22/"])
def test_ssrf_blocks(url):
    with pytest.raises(ssrf.SSRFBlocked): ssrf.pin(url, res(PUBLIC))

def test_ssrf_resolver_any_private_address_blocks():
    with pytest.raises(ssrf.SSRFBlocked): ssrf.pin("https://evil.example.com/", res(PUBLIC, "10.1.2.3"))
    with pytest.raises(ssrf.SSRFBlocked): ssrf.pin("https://evil.example.com/", res("::ffff:10.1.2.3"))
    assert ssrf.pin("https://ok.example.com/x", res(PUBLIC)) == ("ok.example.com", 443, PUBLIC)

def test_dns_rebinding_is_pinned():
    """Resolver answers public first, private afterwards: we resolve once and connect to the pinned public IP."""
    answers = iter([PUBLIC, "127.0.0.1", "127.0.0.1"])
    seen, connected = [], []
    def flip(host, port, *a):
        seen.append(host); return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), port))]
    class FakePool:
        def urlopen(self, method, path, **kw):
            return urllib3.HTTPResponse(body=io.BytesIO(b"ok"), status=200, headers={"Content-Type": "text/plain"}, preload_content=False)
    def factory(scheme, ip, port, host): connected.append((ip, host)); return FakePool()
    import requests
    s = requests.Session(); pinned_http.install(s, pinned_http.PinnedAdapter(resolver=flip, pool_factory=factory))
    assert s.get("http://rebind.example.com/a").text == "ok"
    assert connected == [(PUBLIC, "rebind.example.com")] and len(seen) == 1
    with pytest.raises(ssrf.SSRFBlocked): s.get("http://rebind.example.com/b")      # next lookup is private -> refused

def test_source_registry(db):
    tid, _ = db.new_tenant()
    with db.app() as c, session.tenant_tx(c, tid) as t:
        with pytest.raises(source_registry.SourceNotAllowed): source_registry.check(t, tid, "hiring")      # default off
        source_registry.set_permission(t, tid, "hiring", True)
        assert source_registry.check(t, tid, "hiring") == "FAST"
        source_registry.set_permission(t, tid, "youtube", True)
        with pytest.raises(source_registry.SourceNotAllowed): source_registry.check(t, tid, "youtube")     # creds missing
        with pytest.raises(source_registry.SourceNotAllowed): source_registry.check(t, tid, "rm_rf")

class FlakySheet:
    def __init__(self, fails): self.rows, self.fails = {}, fails
    def read_keys(self): return {k: i for i, k in enumerate(self.rows, 2)}
    def write(self, updates, appends):
        if self.fails: self.fails -= 1; raise sheets_outbox.RateLimited()
        keys = list(self.rows)
        for n, v in updates: self.rows[keys[n - 2]] = v
        for v in appends: self.rows[v[0]] = v

def test_sheets_429_backoff_idempotent_upsert():
    sheet, sleeps = FlakySheet(fails=2), []
    sink = sheets_outbox.SheetsSink(sheet, sleep=sleeps.append)
    rows = [{"Lead_Key": f"k{i}", "Full_Name": "A", "Stage": "New"} for i in range(3)]
    assert sink.upsert(rows) == (0, 3) and sink.retries == 2 and len(sleeps) == 2 and sleeps[1] > sleeps[0]
    rows[0]["Stage"] = "Won"
    assert sink.upsert(rows) == (3, 0) and len(sheet.rows) == 3 and sheet.rows["k0"][7] == "Won"
    with pytest.raises(sheets_outbox.RateLimited): sheets_outbox.SheetsSink(FlakySheet(fails=99), max_retries=2, sleep=lambda s: None).upsert(rows)

SITE = {"/": '<html><body>Acme Store cdn.shopify.com <a href="mailto:jane.doe@example.org">mail</a></body></html>',
        "/team": '<div><h3>Jane Doe</h3><p>Head of Growth</p></div><div><h3>Raj Kumar</h3><p>CTO</p></div>'}

class SitePool:
    def urlopen(self, method, path, **kw):
        body = SITE.get(path.split("?")[0].rstrip("/") or "/", "")
        return urllib3.HTTPResponse(body=io.BytesIO(body.encode()), status=200 if body else 404, headers={"Content-Type": "text/html"}, preload_content=False)

def test_legacy_modules_run_through_adapter_and_7_gates(db):
    legacy_sources.install_ssrf_guard(pinned_http.PinnedAdapter(resolver=res(PUBLIC), pool_factory=lambda *a: SitePool()))
    item = legacy_sources.to_item({"company": "Acme Legacy", "country": "US", "source_platform": "indeed", "signal": "Hiring",
                                   "source_url": "https://jobs.example.com/1", "evidence": "Hiring: Meta Ads",
                                   "domain_hint": "example.org", "people": []})
    cands = legacy_sources.enrich(item)
    jane = [c for c in cands if c["full_name"] == "Jane Doe"]
    assert jane and jane[0]["email"] == "jane.doe@example.org" and jane[0]["origin_class"] == "PUBLIC_SIGNAL"
    tid, ind = db.new_tenant("shopify_d2c", credits_amount=10)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=5)
    with db.app() as c:
        assert settle.settle_accepted_item_atomic(c, tid, cid, tok, hold, "hiring", item["source_item_id"], "c", jane[0])["status"] == "ACCEPTED"

def test_legacy_connector_failure_is_isolated(monkeypatch):
    from sources import funding
    monkeypatch.setattr(funding, "fetch", lambda: (_ for _ in ()).throw(RuntimeError("feed down")))
    assert legacy_sources.run_connector("funding") == ([], "RuntimeError")
    assert legacy_sources.run_connector("nope") == ([], "UNKNOWN_CONNECTOR")

def test_zero_legacy_file_edits():
    legacy = ["main.py", "config.py", "core", "sources", "tests/test_offline.py", "tests/test_safety_locks.py",
              "tests/test_repo_rules.py", "tools/check_pr_rules.py", ".github/workflows/run2.yml", ".github/workflows/ci.yml",
              "requirements.txt", ".gitignore"]
    out = subprocess.run(["git", "diff", "--name-only", "origin/main", "--", *legacy], capture_output=True, text=True, check=True).stdout
    assert out.strip() == ""
