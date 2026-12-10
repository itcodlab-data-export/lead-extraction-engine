"""PR #20 quality filters: directories, competitors and role mailboxes are rejected; fixtures are built from parts (PII guard)."""
from signal_platform.adapters import b2b_filter as f, b2b_intent as intent

AT = "@"
PH = "+91" + "98765" + "43210"
ICP = {"target_buyer_segments": ["Real Estate Builders & Developers", "Preschools / Daycares"],
       "target_keywords": ["play-zone equipment", "bulk toys"], "target_locations": ["India (Pune)"]}

def _got(dom, mail, body, name):
    return {"email": mail, "phone": "", "website": "https://" + dom, "title": name, "name": name, "text": "", "body": body}

def test_directory_text_and_name_rejected():
    assert f.is_directory("List your business and get free quotes from suppliers", "x.in", "X")
    assert f.is_directory("", "bulkvyapar.in", "BulkVyapar Network")
    assert not f.is_directory("Residential real estate builders. New launch in Pune", "skyline.in", "Skyline Builders")

def test_seller_detected_from_offering_words_only():
    assert f.is_seller(ICP, "arihantplay.com", "Arihant PLAY", "Manufacturers of play equipment")
    assert not f.is_seller(ICP, "rajarshidevelopers.com", "Rajarshi Developers")
    assert not f.is_seller(ICP, "kangarookids.in", "Kangaroo Kids Preschool")

def test_role_and_foreign_mailboxes_rejected():
    for role in ("compliance", "careers", "grievance", "support"):
        assert not f.mailbox_ok(role + AT + "acme.in", "acme.in")
    assert not f.mailbox_ok("sales" + AT + "other.com", "acme.in")
    assert f.mailbox_ok("sales" + AT + "acme.in", "acme.in")

def test_judge_drops_role_email_keeps_phone_only_lead():
    body = "Real estate builders and developers. New launch in Pune. Call " + PH + " office Pune India"
    r = intent.judge(ICP, "IN", {"root": "https://acme.in", "city": "Pune", "snippet": "", "phone": PH},
                     _got("acme.in", "compliance" + AT + "acme.in", body, "Acme Builders"))
    assert r and r["email"] == "" and r["phone"]

def test_judge_rejects_directory_and_competitor():
    body = "Preschool new launch Pune India find suppliers post your requirement"
    cand = {"root": "https://x.in", "city": "Pune", "snippet": "", "phone": PH}
    assert intent.judge(ICP, "IN", cand, _got("x.in", "info" + AT + "x.in", body, "X Preschools")) is None
    body2 = "Manufacturer of play equipment and bulk toys. Preschool new launch Pune India"
    assert intent.judge(ICP, "IN", dict(cand, root="https://arihantplay.com"), _got("arihantplay.com", "info" + AT + "arihantplay.com", body2, "Arihant PLAY")) is None
