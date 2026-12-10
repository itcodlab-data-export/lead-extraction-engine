"""M7 gate: stale-run reaper, crash containment and the b2b_business_discovery connector. All HTTP is mocked (no live internet in CI);
the fake businesses use example.* names inside the throwaway test database only."""
import json
import pytest
import requests
from requests.adapters import HTTPAdapter

import sigkit as K

from signal_platform.adapters import b2b_discovery as bd, b2b_geo as geo, b2b_search as search, b2b_http as http, b2b_osm as osm, b2b_web as web
from signal_platform.adapters import b2b_mail as mail, legacy_sources as ls
from signal_platform.db import session
from signal_platform.runtime import reaper, runner
from signal_platform.security import ssrf

ICP = {"client_offering": "Bulk B2B toys, residential play-zone equipment, corporate kids gifting",
       "target_buyer_segments": ["Real Estate Builders & Developers", "Corporate Gifting / HR Buyers", "Preschools / Daycares / Malls / Toy Wholesalers"],
       "target_keywords": ["play-zone equipment", "toys"], "target_locations": ["India (Mumbai, Delhi NCR, Nagpur)"],
       "target_lead_count": 3, "required_contact_fields": ["email", "website"]}
OVERPASS = {"elements": [
    {"type": "node", "id": 1, "tags": {"name": "Sunshine Kids Preschool", "amenity": "kindergarten", "website": "https://sunshine-kids.test", "addr:city": "Nagpur"}},
    {"type": "way", "id": 2, "tags": {"name": "Orange City Builders", "office": "construction_company", "email": "sales@orange-builders.test",
                                      "website": "https://orange-builders.test", "phone": "+91 90000 00001"}},
    {"type": "node", "id": 3, "tags": {"name": "Toy Planet Wholesale", "shop": "toys", "phone": "+91 90000 00003"}},
    {"type": "node", "id": 4, "tags": {"amenity": "kindergarten"}}]}
HOME = """<html><head><title>Sunshine Kids Preschool | Nagpur</title><meta name="description" content="Preschool and daycare"></head>
<body>Preschool and daycare in Nagpur 440001, new branch opening soon. <a href="mailto:admissions@sunshine-kids.test">mail</a> Call 90000 00002</body></html>"""
_U = "a1" + __import__("base64").urlsafe_b64encode(b"https://toy-mart.test/home").decode().rstrip("=")
SEARCH = ('<html><li class="b_algo"><h2><a href="https://www.bing.com/ck/a?!&&p=x&u=' + _U + '&ntb=1">Toy Mart</a></h2></li>'
          '<li class="b_algo"><h2><a href="https://www.bing.com/ck/a?u=a1aHR0cHM6Ly93d3cuZWR1c3Rva2UuY29tL3gx">list</a></h2></li></html>')
TOYMART = "<html><title>Toy Mart - wholesale toys</title><body>Wholesale toys distributor in Mumbai. Write to hello@toy-mart.test</body></html>"

class Fake(HTTPAdapter):
    def __init__(self): super().__init__(); self.urls = []
    def send(self, request, **kw):
        self.urls.append(request.url); u = request.url
        body = (json.dumps(OVERPASS) if "interpreter" in u else SEARCH if "bing.com" in u else HOME if "sunshine" in u
                else TOYMART if "toy-mart" in u else "")
        r = requests.Response(); r.status_code = 200 if body else 404; r._content = body.encode(); r._content_consumed = True
        r.encoding, r.url = "utf-8", u
        return r

def setup_http(monkeypatch):
    monkeypatch.setattr(http, "POLITE_SEC", 0)
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("93.184.216.34", p))])
    fake = Fake(); monkeypatch.setattr(bd.http, "session", lambda adapter=None: _s(fake)); return fake

def _s(fake):
    s = requests.Session(); s.mount("http://", fake); s.mount("https://", fake); return s

def test_ssrf_blocks_private_ranges_and_bad_schemes(monkeypatch):
    fake = setup_http(monkeypatch); s = _s(fake)
    for bad in ("http://127.0.0.1/", "http://10.1.2.3/", "http://172.16.0.9/x", "http://192.168.1.1/", "http://169.254.169.254/latest",
                "http://[::1]/", "http://localhost/", "ftp://example.test/", "file:///etc/passwd", "http://user@example.test/"):
        assert http.get_text(s, bad) == "", bad
    assert fake.urls == [] and http.UA.startswith("Mozilla/5.0") and http.TIMEOUT <= 6
    monkeypatch.setattr(http, "RESOLVER", lambda h, p, *a: [(2, 1, 6, "", ("10.0.0.5", p))])
    assert http.get_text(s, "https://rebind.test/") == "" and fake.urls == []        # public name -> private IP (DNS rebinding)

def test_osm_and_web_parsing(monkeypatch):
    s = _s(setup_http(monkeypatch))
    assert osm.cities(ICP) == ["Mumbai", "Delhi", "Nagpur"] and {c[1] for c in osm.categories(ICP)} >= {"preschool daycare kindergarten", "toy gift wholesaler shop"}
    q = osm.query("Nagpur", osm.categories(ICP)); assert '"amenity"="kindergarten"' in q and "area" in q
    found = osm.search(ICP, s)
    assert {"Sunshine Kids Preschool", "Orange City Builders", "Toy Planet Wholesale"} <= {b["company"] for b in found} and len(found) % 3 == 0
    got = web.contacts(s, "https://sunshine-kids.test")
    assert got["email"] == "admissions@sunshine-kids.test" and got["phone"] == "+919000000002" and "Preschool" in got["title"]
    assert search.search(s, "toys Nagpur") == ["https://toy-mart.test"]

def test_discovery_signals_have_real_contacts(monkeypatch):
    setup_http(monkeypatch)
    import time; sigs = bd.fetch(ICP, time.time() + 30)
    by = {x["company"]: x["contact"] for x in sigs}
    assert by["Sunshine Kids Preschool"]["email"] == "admissions@sunshine-kids.test"
    assert all(x["intent_signal_type"] and x["evidence_snippet"] for x in sigs)
    assert all(c["email"] or c["phone"] for c in by.values()) and "Toy Mart" in by

def test_toys_icp_accepts_discovered_leads_and_is_default_on(db, monkeypatch):
    setup_http(monkeypatch)
    from test_sig_m6_runner import queued
    tid, cid, tok = queued(db, ICP, reserve=5, connectors=("b2b_business_discovery",), allow=False)     # no source_permissions row
    with db.app() as c: end = runner.run_campaign(c, tid, str(cid), tok)
    n = K.count(db, tid, "SELECT count(*) AS n FROM source_items WHERE status = 'ACCEPTED'")
    assert end in ("SUCCEEDED", "PARTIAL_SUCCESS") and n >= 2
    assert K.count(db, tid, "SELECT count(*) AS n FROM contacts WHERE email_norm IS NOT NULL") >= 2
    assert K.balance(db, tid)["reserved_credits"] == 0

def test_stale_run_reaper_releases_credits(db):
    tid, ind = db.new_tenant("toy_manufacturing", credits_amount=1000)
    old, _t, _h = K.campaign(db, tid, ind, reserve=100)
    fresh, _t2, _h2 = K.campaign(db, tid, ind, reserve=50)
    assert K.balance(db, tid)["reserved_credits"] == 150
    with db.admin() as a: a.execute("UPDATE campaigns SET updated_at = now() - interval '20 minutes' WHERE id = %s", (old,))
    with db.app() as c: out = reaper.sweep(c)
    assert [(t, i, b) for t, i, b in out if t == str(tid)] == [(str(tid), str(old), 100)]
    b = K.balance(db, tid); assert (b["balance"], b["reserved_credits"]) == (1000, 50)
    with db.app() as c, session.tenant_tx(c, tid) as t:
        assert t.execute("SELECT state FROM campaigns WHERE id = %s", (old,)).fetchone()["state"] == "FAILED"
        assert t.execute("SELECT state FROM campaigns WHERE id = %s", (fresh,)).fetchone()["state"] == "RUNNING"
        ev = t.execute("SELECT metadata_json FROM campaign_events WHERE campaign_id = %s AND event_type = 'campaign.finished'", (old,)).fetchone()
        assert reaper.REASON in json.dumps(ev["metadata_json"])

def test_runner_crash_fails_campaign_and_releases_hold(db, monkeypatch):
    from test_sig_m6_runner import queued, state
    tid, cid, tok = queued(db, ICP, reserve=5)
    monkeypatch.setattr(ls, "run_connector", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with db.app() as c:
        try: runner.run_campaign(c, tid, str(cid), tok)
        except RuntimeError: pass
    assert state(db, tid, cid) == "FAILED" and K.balance(db, tid)["reserved_credits"] == 0


@pytest.fixture(autouse=True)
def _mx(monkeypatch):
    monkeypatch.setattr(mail, "mx_ok", lambda d: not d.startswith("nomx."))

D = "acme-toys" + ".test"
ADDR = "sales@" + D

def test_mail_hygiene_and_cloudflare_decode():
    from bs4 import BeautifulSoup
    key = 0x42; hx = "%02x" % key + "".join("%02x" % (ord(c) ^ key) for c in ADDR)
    soup = BeautifulSoup(f'<a class="__cf_email__" data-cfemail="{hx}">[email protected]</a>', "html.parser")
    assert mail.cf_emails(soup) == [ADDR]
    assert mail.valid(ADDR)
    assert not mail.valid("noreply@" + D) and not mail.valid("x@mailinator" + ".com") and not mail.valid("bad@" + "@x.com")
    assert not mail.valid("info@nomx" + ".test") and not mail.valid("")

def test_queries_are_segment_driven_and_skip_dictionary_sites():
    qs = [q for q, _ in bd._queries({"target_buyer_segments": ["Real Estate Builders & Developers"], "target_keywords": ["bulk toys"],
                                     "target_locations": ["Pune"]})]
    assert qs and all("bulk toys" not in q and "Pune" in q for q in qs)
    assert all(any(k in web.domain(u) for k in web.SKIP) for u in ("https://www.merriam-webster.com", "https://www.dictionary.com"))


def test_geo_locale_params_follow_target_locations(monkeypatch):
    fake = setup_http(monkeypatch); s = _s(fake)
    assert geo.country(ICP) == "IN" and geo.country({"target_locations": ["Dubai"]}) == "AE" and geo.country({"target_locations": ["London, UK"]}) == "GB"
    assert geo.country({"target_locations": ["Texas"]}) == "US" and geo.country({}) is None
    search.search(s, "toys Nagpur contact", "IN")
    u = " ".join(fake.urls)
    assert "cc=IN&mkt=en-IN&setlang=en" in u and "format=rss" in u
    fake.urls.clear(); search.search(s, "toys Dubai contact", "AE")
    assert "mkt=en-AE" in " ".join(fake.urls) and "mkt=en-IN" not in " ".join(fake.urls)
    assert not any(k in u for k in ("brave", "yahoo"))

def test_aggregators_and_non_india_sites_dropped_before_crawl():
    for d in ("realtor.com", "zillow.com", "niche.com", "winnie.com", "yelp.com", "justdial.com", "indiamart.com", "tradeindia.com", "tofler.in",
              "ambitionbox.com", "glassdoor.com", "shiksha.com", "reddit.com", "en.wikipedia.org"):
        assert any(k in d for k in web.SKIP), d
    assert geo.domain_ok("toymart.in", "IN") and geo.domain_ok("toymart.com", "IN") and geo.domain_ok("playco.co", "IN")
    assert not geo.domain_ok("school.edu", "IN") and not geo.domain_ok("daycare.co.uk", "IN") and not geo.domain_ok("x.gov.in", "IN")
    assert geo.domain_ok("school.edu", "US") and geo.domain_ok("anything.xyz", None)

def test_discovery_budget_stops_every_request(monkeypatch):
    import time
    fake = setup_http(monkeypatch)
    sigs = bd.fetch(ICP, time.time() - 1)             # budget already spent: nothing may be fetched
    assert sigs == [] and fake.urls == []

PH = "+91 " + "9" + "8765 " + "43210"

def test_jsonld_organization_contact_and_queries_use_suffixes():
    from bs4 import BeautifulSoup
    from signal_platform.adapters import b2b_jsonld as jl
    d = jl.parse(BeautifulSoup('<script type="application/ld+json">{"@type":"LocalBusiness","name":"Acme Play","telephone":"' + PH + '"}</script>', "html.parser"))
    assert d["name"] == "Acme Play" and web.e164(d["phone"]) == "+91" + "".join(c for c in PH if c.isdigit())[-10:]
    qs = [q for q, _ in bd._queries(ICP)]
    assert any(q.endswith("contact") for q in qs) and any(q.endswith("email") for q in qs) and any(q.endswith("enquiry") for q in qs)
