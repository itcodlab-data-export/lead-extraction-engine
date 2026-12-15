"""M42 gate: the high-intent B2C buyer engine (signal_platform/connectors/b2c_buyer). English, Hinglish and Devanagari Hindi buyers are kept with a
0-100 intent score and plain qualification reasons; passive viewers, spam, brokers, portals, sellers and the uploader are hard rejected. YouTube
replies (inline and comments.list pages), every nested Reddit reply, deeper Reddit search pages and forum / Q&A replies each keep their own
public permalink. Rich payload keys reach the saved signal; a contact is kept only when the same comment asks to be contacted.
All HTTP is mocked; every handle, id, number and URL is synthetic."""
import datetime as dt
import json

from test_sig_m12_b2c_public_intent import ICP, NOW, PROF

from signal_platform.adapters import b2b_http as http
from signal_platform.connectors.b2c_buyer import forum_threads, hindi, intent, miners, payload, reddit_tree, yt_threads
from signal_platform.connectors.b2c_public_intent import classify, platforms, signal, youtube

VID = {"id": "vidBBB22222", "title": "Residential plots near Besa Nagpur | NMRDA sanctioned", "channel": "UCowner", "desc": ""}
PHONE = "9190000" + "12345"                                     # synthetic, test-only

def comment(text, cid="Ugw9", age=4, handle="Sample Buyer", **kw):
    return {"url": platforms.comment_permalink(VID["id"], cid), "kind": "comment", "parent_context": VID["title"], "title": VID["title"],
            "snippet": text, "date": NOW - dt.timedelta(days=age), "cap_days": None, "handle": handle, "uploader": False, "pinned": False, **kw}

# --- classifier ---------------------------------------------------------------------------------------------------------------------------

def test_devanagari_is_glossed_to_words_the_lexicon_reads():
    assert hindi.gloss("बेसा में प्लॉट का रेट क्या है? मेरा बजट २५ लाख है") == "besa in plot ka rate kya hai? my budget 25 lakh hai"
    assert hindi.gloss("Rate kya hai?") == "Rate kya hai?"                          # Latin text unchanged
    assert hindi.gloss("मैंने वीडियो देख लिया, बहुत अच्छा किया") == "मैंने वीडियो देख लिया, बहुत अच्छा किया"     # no partial-word rewrites

def test_buyers_in_three_languages_get_score_reasons_budget_and_locality():
    cases = {"en": "I am planning to buy a plot near Wardha Road, budget 25 lakh. Which layout is NMRDA approved?",
             "hinglish": "Rate kya hai bhai? site visit kab kar sakte, mujhe plot chahiye",
             "hi": "बेसा में प्लॉट का रेट क्या है? मेरा बजट २५ लाख है, साइट विज़िट कब कर सकते हैं?"}
    for lang, text in cases.items():
        v = intent.classify(text, VID["title"], prof=PROF)
        assert v.buyer and v.reject_reason is None and v.language == lang, (lang, v)
        assert 35 <= v.intent_score <= 100 and v.qualification_reasons and v.summary.startswith("Buyer ")
        assert v.detected_locality in ("wardha road", "besa"), v
    assert intent.classify(cases["en"], prof=PROF).detected_budget == 25.0
    assert intent.classify(cases["hi"], prof=PROF).detected_budget == 25.0
    assert "budget: 25 lakh" in intent.classify(cases["en"], prof=PROF).qualification_reasons

def test_hard_rejects_passive_spam_broker_portal_seller_uploader():
    rej = lambda text, **kw: intent.classify(text, VID["title"], prof=PROF, **kw).reject_reason
    for text in ("Nice video 👍", "thank you sir", "🔥🔥🔥", "bahut badhiya jankari", "Besa is developing fast"):
        assert rej(text) == "passive", text
    for text in ("Earn money from home, check my channel", "Join our group for tips https://t.me/samplegroup", "price? see www.sample.example/deal"):
        assert rej(text) == "spam", text
    for text in ("We have plots available in Besa, call now", "हमारे पास प्लॉट उपलब्ध है, संपर्क करें", "I deal in NMRDA plots, DM me for price",
                 "Plots available near MIHAN, best deal"):
        assert rej(text) == "broker", text
    assert rej("Rate kya hai?", host="99acres.com") == "portal"
    assert rej("Rate kya hai?", uploader=True) == "uploader" and rej("Rate kya hai?", pinned=True) == "uploader"
    v = intent.classify("Nice video 👍", prof=PROF)
    assert v.intent_score == 0 and v.qualification_reasons == [] and v.summary == ""

def test_buyer_questions_that_name_brokers_or_availability_are_not_vetoed():
    assert intent.classify("Plot available hai kya Besa me? budget 25 lakh", prof=PROF).buyer
    assert intent.veto("Is it safe to buy a plot through a broker near Besa?", prof=PROF, comment=False) is None
    assert intent.veto("We have plots in Besa, call now", prof=PROF) == "seller"
    assert intent.veto("Subscribe and check my channel", prof=PROF) == "generic"

def test_connector_keeps_hindi_buyer_comment_with_rich_payload():
    why, lead = classify.judge(PROF, comment("बेसा में प्लॉट का रेट क्या है? मेरा बजट २५ लाख है"), NOW)
    assert why == "ok" and "&lc=Ugw9" in lead["source_permalink"] and lead["buyer_handle"] == "Sample Buyer"
    assert lead["language"] == "hi" and lead["detected_budget"] == 25.0 and lead["detected_locality"] == "besa"
    assert lead["buyer_intent_score"] >= 35 and lead["qualification_reasons"] and lead["verbatim_quote"].startswith("बेसा")
    assert lead["qa_status"] == "unchecked" and lead["voluntary_contact"] is None and lead["platform"] == "YouTube"
    sig = signal.build(PROF, lead, ICP)
    assert all(k in sig["outreach"] for k in payload.KEYS) and sig["contact"] == {"profile_url": lead["canon"]}

def test_connector_rejects_spam_and_broker_comments_it_used_to_score():
    assert classify.judge(PROF, comment("Rate kya hai? full details on www.sample.example/plots"), NOW)[0] == "generic"
    assert classify.judge(PROF, comment("Plots available near Besa, best deal, call now"), NOW)[0] == "seller"
    assert classify.judge(PROF, comment("बेसा में प्लॉट उपलब्ध है, आज ही कॉल करें"), NOW)[0] in ("seller", "no_intent")

def test_voluntary_contact_only_when_the_same_comment_asks_and_never_in_the_quote():
    why, lead = classify.judge(PROF, comment(f"Interested in 1000 sqft plot near Besa, please call me {PHONE}"), NOW)
    assert why == "ok" and lead["voluntary_contact"] == PHONE and PHONE not in lead["verbatim_quote"]
    why, lead = classify.judge(PROF, comment(f"Rate kya hai? {PHONE}"), NOW)
    assert why == "ok" and lead["voluntary_contact"] is None and PHONE not in json.dumps(lead, default=str)
    post = {"url": "https://www.reddit.com/r/nagpur/comments/zz9/plot/", "title": "Looking for plot in Nagpur 25 lakh",
            "snippet": f"Suggest please, call me {PHONE} or mail buyer@example.com", "date": NOW, "handle": "u/sample"}
    why, lead = classify.judge(PROF, post, NOW)
    assert why == "ok" and lead["voluntary_contact"] is None and PHONE not in json.dumps(lead, default=str)
