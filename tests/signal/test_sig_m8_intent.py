"""M8 gate: Serper high-intent discovery + buyer-vs-seller scoring + hard geo proof + actionable-contact gate. All HTTP is mocked."""
import json, logging, time
import pytest, requests
from requests.adapters import HTTPAdapter

from signal_platform.adapters import b2b_discovery as bd, b2b_geo as geo, b2b_http as http, b2b_intent as intent, b2b_mail as mail
from signal_platform.adapters import b2b_queries as queries, b2b_serper as serper, b2b_web as web
from test_sig_m7_discovery import ICP

KEY = "unit-test-key-" + "0001"
PH = "+91 " + "98765" + " 43210"
BUILDER = ('<html><head><title>Skyline Developers | New Launch Pune</title><meta name="description" content="Premium residential township with '
           'clubhouse and kids play area. New launch, RERA registered."></head><body>Real estate builders and developers in Pune 411001. Call '
           + PH + ' or mail sales@skyline-dev.test</body></html>')
GENERIC = '<html><title>Welcome</title><body>We provide quality services since 1990. Call ' + PH + ' info@generic-co.test</body></html>'
US_SITE = ('<html><title>Acme Builders New Launch</title><body>Real estate builders and developers. New launch in Austin, TX 78701. '
           'Mail hello@acme-us.test</body></html>')
NOREPLY = '<html><title>Orchid Preschool</title><body>Preschool and daycare, Nagpur 440001, new branch opening. noreply@orchid-pre.test</body></html>'
SITES = {"skyline-dev.test": BUILDER, "generic-co.test": GENERIC, "acme-us.test": US_SITE, "orchid-pre.test": NOREPLY}

def _serper(path, body):
    org = [{"link": f"https://www.{d}/x", "title": d, "snippet": "Real estate builders new launch" if d != "generic-co.test" else "Quality services"} for d in ("skyline-dev.test", "generic-co.test", "acme-us.test", "orchid-pre.test")]
    org += [{"link": "https://www.homesnacks.com/tx/daycares", "title": "Best daycares", "snippet": "list"},
            {"link": "https://www.realtor.com/x", "title": "Realtor", "snippet": "list"}]
    if path == "places": return {"places": [{"title": "Skyline Developers", "website": "https://skyline-dev.test", "phoneNumber": PH, "address": "Pune 411001"}]}
    if path == "news": return {"news": [{"title": "Skyline Developers launches township - Times", "link": "https://news.example/x", "snippet": "Skyline Developers launches new township with kids play zone"}]}
    return {"organic": org}

class Fake(HTTPAdapter):
    def __init__(self): super().__init__(); self.reqs = []
    def send(self, request, **kw):
        u = request.url; self.reqs.append((u, dict(request.headers), request.body))
        host = u.split("/")[2].replace("www.", "")
        if "google.serper.dev" in u:
            body = json.dumps(_serper(u.rsplit("/", 1)[1], None))
        else: body = SITES.get(host, "")
        r = requests.Response(); r.status_code = 200 if body else 404; r._content = body.encode(); r._content_consumed = True
        r.encoding, r.url = "utf-8", u
        return r

@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    monkeypatch.setattr(mail, "mx_ok", lambda d: not d.startswith("nomx."))
    monkeypatch.setenv("SERPER_API_KEY", KEY)
    f = Fake()
    def sess(adapter=None):
        s = requests.Session(); s.mount("http://", f); s.mount("https://", f); s.deadline = 0.0; return s
    monkeypatch.setattr(http, "session", sess)
    return f

def test_serper_gl_follows_target_locations_for_unrelated_icps():
    assert geo.gl("IN") == "in" and geo.gl("US") == "us" and geo.gl("GB") == "gb" and geo.gl("AE") == "ae" and geo.gl(None) == ""
    dental = {"client_offering": "Dental chairs", "target_buyer_segments": ["Dental Clinics / Hospitals"], "target_keywords": ["dental chairs"],
              "target_locations": ["Dubai"]}
    qs = queries.build(dental)
    assert qs and all("Dubai" in q for _, q, _, _ in qs) and {k for k, *_ in qs} == {"search", "news", "places"}
    assert not any("toys" in q.lower() for _, q, _, _ in qs)
    uk = queries.build({"target_buyer_segments": ["Restaurants"], "target_keywords": ["pos"], "target_locations": ["London, UK"]})
    assert uk and geo.country({"target_locations": ["London, UK"]}) == "GB"

def test_serper_request_uses_geo_key_header_and_never_logs_key(fake, caplog):
    caplog.set_level(logging.DEBUG)
    s = http.session()
    out = serper.call(s, "search", "builders Pune", "IN")
    u, hdr, body = fake.reqs[0]
    assert u == "https://google.serper.dev/search" and hdr.get("X-API-KEY") == KEY and out["organic"]
    b = json.loads(body); assert b["gl"] == "in" and b["hl"] == "en"
    assert KEY not in caplog.text

def test_missing_key_warns_and_saves_nothing_junk(monkeypatch, fake, caplog):
    monkeypatch.delenv("SERPER_API_KEY")
    sigs = bd.fetch(ICP, time.time() + 20)
    assert "SERPER_API_KEY_MISSING" in caplog.text and sigs == []
    assert not any("serper" in r[0] for r in fake.reqs)

def test_builder_accepted_without_seller_word_and_evidence_stored(fake):
    sigs = bd.fetch(ICP, time.time() + 30)
    names = {x["domain_hint"] for x in sigs}
    assert "skyline-dev.test" in names
    sk = next(x for x in sigs if x["domain_hint"] == "skyline-dev.test")
    assert "toys" not in (sk["evidence_snippet"] + sk["signal"]).lower()
    assert sk["intent_signal_type"] in intent.TYPES and sk["evidence_snippet"] and sk["source_url"].startswith("https://")
    assert sk["contact"]["email"] == "sales@skyline-dev.test" and sk["intent_score"] >= intent.THRESHOLD
    assert "real estate builders" in sk["signal"].lower()          # runner's segment filter still matches

def test_generic_site_without_trigger_evidence_rejected(fake):
    assert "generic-co.test" not in {x["domain_hint"] for x in bd.fetch(ICP, time.time() + 30)}

def test_us_and_directory_sites_rejected_for_india_campaign(fake):
    got = {x["domain_hint"] for x in bd.fetch(ICP, time.time() + 30)}
    assert "acme-us.test" not in got and not any(("homesnacks" in d or "realtor" in d) for d in got)
    assert not geo.proof("IN", "acme-us.test", "New launch in Austin, TX 78701", "")
    assert geo.proof("IN", "x.in", "", "") and geo.proof("IN", "x.com", "Office in Pune 411001", "") and geo.proof("IN", "x.com", "", "+91" + "9" * 10)
    assert geo.proof(None, "x.com", "", "")
    for d in ("homesnacks.com", "realtor.com", "nobroker.in", "99acres.com", "tofler.in", "yelp.com", "reddit.com", "quora.com"):
        assert any(k in d for k in web.SKIP), d

def test_contact_gate_noreply_and_missing_contact_rejected(fake):
    assert "orchid-pre.test" not in {x["domain_hint"] for x in bd.fetch(ICP, time.time() + 30)}
    assert not mail.valid("noreply@orchid-pre.test") and not mail.valid("a@mailinator" + ".com") and not mail.valid("x@nomx.test")

def test_score_pillars_and_threshold():
    cand = {"root": "https://x.in", "snippet": "", "link": "https://x.in", "phone": ""}
    got = {"email": "a@" + "x.in", "phone": "", "title": "Sky Builders", "name": "Sky Builders", "text": "", "body": "Real estate builders. New launch Pune"}
    r = intent.judge(ICP, "IN", cand, got)
    assert r and r["score"] >= intent.THRESHOLD and r["type"] == "new_launch"
    assert intent.judge(ICP, "IN", cand, dict(got, body="Real estate builders in Pune")) is None        # no trigger
    assert intent.judge(ICP, "IN", cand, dict(got, body="New launch Pune", title="Acme")) is None      # no buyer segment
    assert intent.judge(ICP, "IN", cand, dict(got, email="")) is None                                   # no contact
