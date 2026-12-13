"""M29 gate: B2B core-niche hard gate. A buyer segment like "Toy Wholesalers" has one core word (toy) and a generic modifier (wholesalers);
the generic word alone never earns segment points, short core words match whole words only (toy, never toyota), and a company whose own
identity names another industry (chemical, food, spice ...) or shows no core term is rejected `off_industry`, both in the B2B scorer and in
the QA auditor (which can re-check passed leads). All hosts and numbers are synthetic."""
import uuid

import sigkit as K
from psycopg.types.json import Jsonb

from signal_platform.adapters import b2b_intent as intent, b2b_niche as niche
from signal_platform.db import session, settle
from signal_platform.runtime import progress, qa_auditor_worker as qa, qa_learning as ql

ICP = {"target_buyer_segments": ["Real Estate Builders & Developers", "Preschools / Daycares / Malls / Toy Wholesalers"]}
TOYS = {"target_buyer_segments": ["Toy Wholesalers", "Play Zone Operators"], "target_keywords": ["toys", "soft toy", "play zone", "board game"]}
PF = ql.prefilter({"domain": set(), "handle": set(), "phrase": []})


# ---------- pure ----------

def test_core_words_drop_generic_modifiers_and_keep_short_words():
    assert niche.words("Toy Wholesalers") == ["toy"]
    assert niche.words("Best toy suppliers near me in India") == ["toy"]
    assert niche.words("Manufacturer / Distributor / Exporter") == []
    assert niche.core_terms(TOYS)[:4] == ["toy", "play", "zone", "operators"]


def test_short_words_match_whole_words_long_words_by_stem():
    assert niche.hits(["toy"], "Soft toys and plush") == 1 and niche.hits(["toy"], "Toyota spare parts") == 0
    assert niche.hits(["malls"], "Phoenix Mall") == 1 and niche.hits(["builders"], "builder and developer") == 1


def test_segment_fit_ignores_generic_wholesale_and_distributor():
    for text in ("CN Chem Shop: wholesale distributor of industrial chemicals", "Vava Foods: spices wholesale and distributors",
                 "Bulk orders welcome, wholesale rates"):
        assert intent.segment_fit(ICP, text) == (0, ""), text
    assert intent.segment_fit(ICP, "Tubby Toys: wholesale soft toys") == (15, "Toy Wholesalers")
    assert intent.segment_fit(ICP, "Parshwa: real estate builders since 1990")[0] == 30


def test_off_industry_rules():
    assert niche.off_industry(ICP, "CN Chem Shop", "CN Chem Shop wholesale distributor", "cnchemshop.com")
    assert niche.off_industry(ICP, "Vava Foods", "Vava Foods distributors of spices", "vavafoods.in")
    assert niche.off_industry(TOYS, "Steel Traders", "Steel Traders toys for kids", "steeltraders.in")      # names another industry, no core term in its name
    assert not niche.off_industry(ICP, "Tubby Toys", "Tubby Toys wholesale", "tubbytoys.in")
    assert not niche.off_industry(ICP, "Phoenix Mall food court", "Phoenix Mall shopping food", "phoenixmall.in")
    assert not niche.off_industry(ICP, "Parshwa Group", "Parshwa Group builders and developers", "parshwagroup.in")
    assert not niche.off_industry({"target_buyer_segments": ["Wholesalers"]}, "Any Co", "Any Co chemicals", "any.example.com")  # no core word: not checkable
    assert not niche.off_industry({**TOYS, "target_keywords": ["food play sets"]}, "Kids Food Play", "Kids food play zone sets", "kidsfood.in")


def _got(title, text):
    return {"website": "https://shop.example.com", "title": title, "name": title.split(":")[0], "text": text, "body": "",
            "phone": "+919000000000", "email": "hello@shop.example.com"}


def test_judge_rejects_off_industry_with_its_own_reason():
    cand = {"root": "shop.example.com", "snippet": "", "addr": "Nagpur, India", "city": "Nagpur"}
    why = []
    got = _got("CN Chem Shop: wholesale distributors", "Industrial chemicals wholesale distributors in Nagpur, India. Bulk orders.")
    assert intent.judge(ICP, "IN", cand, got, why) is None and why == ["off_industry"]
    ok = intent.judge(TOYS, "IN", cand, _got("Tubby Toys: soft toys wholesale", "Soft toys and board games, wholesale and bulk orders, Nagpur, India."), [])
    assert ok and ok["niche"] and "toy" in ok["niche"]
    assert "off_industry" in progress.DROPS


def test_auditor_scraps_off_industry_b2b_only_with_a_brief():
    row = {"email": "a@x.example.com", "phone": None, "domain": "cnchemshop.example.com", "company": "CN Chem Shop", "lead_score": 70,
           "outreach": {"source_url": "https://cnchemshop.example.com", "evidence_snippet": "wholesale distributors, bulk orders",
                        "matched_terms": ["wholesale", "distributor"]}}
    assert qa.verdict(row, PF, icp=ICP) == ("scrap", "off_industry", None)
    assert qa.verdict(row, PF) == ("passed", "ok", None)                                        # no brief: unchanged
    toy = {**row, "domain": "tubbytoys.example.com", "company": "Tubby Toys", "outreach": {**row["outreach"], "niche_terms": ["toy"]}}
    assert qa.verdict(toy, PF, icp=ICP) == ("passed", "ok", None)
    pub = {"email": None, "phone": None, "domain": None, "lead_score": 78, "outreach": {"platform": "YouTube", "public_handle": "@b1",
           "buyer_quote": "plot chahiye Besa, rate kya hai", "source_url": "https://www.youtube.com/watch?v=abcdefghijk&lc=Ug1"}}
    assert qa.verdict(pub, PF, icp=ICP)[0] == "passed"                                          # B2C rows never get the B2B niche check


# ---------- database ----------

def test_recheck_reaudits_passed_b2b_rows(db):
    tid, ind = db.new_tenant("other", credits_amount=10)
    cid, tok, hold = K.campaign(db, tid, ind, reserve=5, icp=Jsonb(ICP))
    with db.app() as c:
        for name, dom in (("CN Chem Shop", "cnchemshop"), ("Tubby Toys", "tubbytoys")):
            n = uuid.uuid4().hex[:8]
            res = settle.settle_accepted_item_atomic(c, tid, cid, tok, hold["id"] if isinstance(hold, dict) else hold, "b2b_intent", f"it-{n}", f"c{n}",
                                                     K.cand(n=n, company_domain=f"{dom}-{n}.example.com", company_name=name,
                                                            outreach={"source_url": f"https://{dom}-{n}.example.com", "evidence_snippet": "wholesale, bulk orders"}))
            assert res["status"] == "ACCEPTED", res
    with db.app() as c, session.tenant_tx(c, tid, "SYSTEM") as t:                                # rows audited before the stricter rule existed
        t.execute("UPDATE contacts SET qa_status = 'passed', qa_reason = 'ok', qa_checked_at = now()")
    with db.app() as c:
        assert qa.audit(c, tid)["checked"] == 0                                                  # normal audit: only unchecked rows
        out = qa.audit(c, tid, recheck=True)
    assert out["checked"] == 2 and out["scrap"] == 1 and out["passed"] == 1
    with db.app() as c, session.tenant_tx(c, tid) as t:
        rows = {r["name"]: (r["qa_status"], r["qa_reason"]) for r in t.execute(
            "SELECT co.name, ct.qa_status, ct.qa_reason FROM contacts ct JOIN companies co ON co.id = ct.company_id").fetchall()}
    assert rows == {"CN Chem Shop": ("scrap", "off_industry"), "Tubby Toys": ("passed", "ok")}


def test_multiword_segment_needs_most_of_its_core_words():
    icp = {"target_buyer_segments": ["Real Estate Builders", "Kids Play Zone Operators"]}
    assert niche.phrases(icp) == [["real", "estate", "builders"], ["kids", "play", "zone", "operators"]]
    assert not niche.matches(icp, "Real value construction supply, wholesale")                 # a lone "real" is not the segment
    assert niche.matches(icp, "Leading real estate developers and builders") and niche.matches(icp, "Indoor kids play zone")
    assert niche.off_industry(icp, "Site Supply", "Site Supply: real value wholesale", "sitesupply.example.com")
    row = {"email": "a@x.example.com", "phone": None, "domain": "sitesupply.example.com", "company": "Site Supply", "lead_score": 70,
           "outreach": {"evidence_snippet": "real value, wholesale rates", "matched_terms": ["wholesale"]}}
    assert qa.verdict(row, PF, icp=icp) == ("scrap", "off_industry", None)
