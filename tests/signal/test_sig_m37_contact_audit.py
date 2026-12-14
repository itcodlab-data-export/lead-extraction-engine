"""M37 gate (F14 contact audit): Run A9 (Maharashtra builders / interior studios / architects, no Tavily) read 229 sites, found a public
contact on 76 and saved 0. The funnel only kept one coarse reason per drop (off_industry 36, no_contact 100 ...), and no_contact mixed
"the site shows no contact" with "the site shows an email we may not use". Nobody could say which gate stopped which kind of site.
Every site with a contact now leaves an audit line: the gate, the exact rule inside it, where the site came from (osm / engine / web)
and whether it had an email and a phone. Only the business domain and rule names are written: never an email, a phone or a page text.
All network is mocked; hosts are synthetic."""
import logging
from signal_platform.adapters import b2b_discovery as bd
from signal_platform.adapters import b2b_intent as intent

MH = {"target_keywords": ["builder", "real estate developer", "architect", "interior designer", "construction company", "contractor"],
      "target_buyer_segments": ["Builders", "Interior studios", "Architects"],
      "target_locations": ["Maharashtra", "Nagpur, Maharashtra", "Pune, Maharashtra", "India"],
      "client_offering": "Construction and interior supply partner"}

def _got(root, **kw):
    return {"email": "", "phone": "", "website": root, "title": "", "name": "", "text": "", "body": "", "pages": 2, "mx_dropped": 0, **kw}

def test_judge_names_the_exact_rule_inside_each_gate():
    why, rules = [], []
    assert intent.judge(MH, "IN", {"root": "https://ace-cement.example.com"}, _got("https://ace-cement.example.com", email="sales@ace-cement.example.com",
                        title="Ace Cement Traders", name="Ace Cement Traders", text="cement and steel dealers"), why, rules) is None
    assert why == ["off_industry"] and rules[0] in ("no_niche_words", "foreign_cement")    # the coarse reason stays exactly as before
    why, rules = [], []
    assert intent.judge(MH, "IN", {"root": "https://shree-builders.example.com"}, _got("https://shree-builders.example.com", email="shreebuild@mail.example.org",
                        title="Shree Builders", name="Shree Builders"), why, rules) is None
    assert why == ["no_contact"] and rules == ["email_not_own_domain_no_phone"]                 # old: the same bare "no_contact" as a site with no contact at all

def test_every_contact_site_leaves_one_audit_line_without_contact_values(monkeypatch, caplog):
    sites = {"https://ace-cement.example.com": _got("https://ace-cement.example.com", email="sales@ace-cement.example.com", phone="+919000000001",
                                              title="Ace Cement Traders", name="Ace Cement Traders", text="cement and steel dealers"),
             "https://quiet.example.com": _got("https://quiet.example.com")}
    monkeypatch.setattr(bd.web, "contacts", lambda s, root: sites[root])
    feed = bd.Feed()
    with caplog.at_level(logging.WARNING, logger="signal.b2b"):
        for root, src in (("https://ace-cement.example.com", "osm"), ("https://quiet.example.com", "engine")):
            assert bd._one(None, {"root": root, "city": "Pune", "seg": "", "snippet": "", "link": root, "src": src}, "IN", MH,
                           lambda: True, set(), feed) is None
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("b2b audit")]
    assert len(lines) == 2
    hit = next(l for l in lines if "ace-cement.example.com" in l)
    assert "gate=off_industry" in hit and "src=osm" in hit and "email=1" in hit and "phone=1" in hit
    assert "sales@" not in " ".join(lines) and "9000000001" not in " ".join(lines)
    assert any(k.startswith("off_industry:") and ":osm:" in k for k in feed.stats["audit"])
    assert any(k.startswith("no_contact:pre_") and ":engine:" in k for k in feed.stats["audit"])

def test_osm_and_engine_candidates_say_where_they_came_from(monkeypatch):
    monkeypatch.setattr(bd.osm, "search", lambda icp, s, ok: [{"website": "https://acme.example.com", "city": "Pune", "phone": ""}])
    assert bd._osm(MH, None, lambda: True)[0]["src"] == "osm"
    monkeypatch.setattr(bd.search, "search", lambda s, q, cc, **kw: ["https://beta.example.com"])
    assert bd._engines(MH, None, "IN", lambda: True, 2)[0]["src"] == "engine"
