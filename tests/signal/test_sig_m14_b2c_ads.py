"""Nagpur live run 1 (2026-12-12): all 5 accepted "buyers" were promoter ads that open with a rhetorical buyer question
("Looking for the perfect plot to build your dream home?") or YouTube/Facebook promo posts. Seller marketing wording and
publisher pages without a first-person buyer ask are now rejected; real first-person buyer posts stay HOT/WARM."""
import datetime as dt
from signal_platform.connectors.b2c_public_intent import classify
from test_sig_m12_b2c_public_intent import NOW, PROF, post

def test_rhetorical_ad_hooks_are_sellers():
    fb = post(url="https://www.facebook.com/someone/posts/plot-in-just-25-lakh-in-nagpur", handle=None,
              title="PLOT IN JUST 25 LAKH IN NAGPUR! Looking for the perfect plot to build your dream home?",
              snippet="Near Pardi Nagpur, 1200 Sq. Ft. plot, NMRDA sanctioned.")
    assert classify.judge(PROF, fb, NOW)[0] == "seller"
    yt = post(url="https://www.youtube.com/shorts/abcDEF12345", handle=None, title="Layout Wardha Road Nagpur",
              snippet="An ideal location for your future investment. 40 month no cost EMI, booking amt 21000 only.")
    assert classify.judge(PROF, yt, NOW)[0] == "video"           # M23: a YouTube page is the uploader's content, never a lead
    yt2 = post(url="https://www.youtube.com/watch?v=abcDEF12345", handle=None, title="Residential plots | Besa Outer Ring Road, Nagpur",
               snippet="Looking for the perfect plot to build your dream home or invest in Nagpur?")
    assert classify.judge(PROF, yt2, NOW)[0] == "video"

def test_publisher_pages_need_a_first_person_buyer_ask():
    vlog = post(url="https://www.youtube.com/watch?v=zzzZZZ00000", handle=None, title="Best area to buy plot in Nagpur 2026? Wardha Road vs Besa",
                snippet="Which area is best for plot investment in Nagpur, full comparison.")
    assert classify.judge(PROF, vlog, NOW)[0] == "video"
    asker = post(url="https://www.youtube.com/watch?v=yyyYYY11111", handle=None, title="I am planning to buy a plot in Besa Nagpur, budget 25 lakh - is it safe?",
                 snippet="My family wants a plot near Besa, please suggest.")
    assert classify.judge(PROF, asker, NOW)[0] == "video"        # M23: even a first-person title stays out; only `&lc=` comments count

def test_real_reddit_buyer_still_hot():
    why, lead = classify.judge(PROF, post(), NOW)
    assert why == "ok" and lead["tier"] == "HOT"
