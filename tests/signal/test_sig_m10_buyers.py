"""PR #21: genuine buyers (preschools, play schools, toy wholesalers, mall kids zones) are never dropped because their name or
domain carries 'play'/'toys'; only true makers/OEMs of the client's offering and directories are rejected."""
import pytest
from signal_platform.adapters import b2b_filter as f, b2b_intent as intent

AT, PH = "@", "+91" + "98765" + "43210"
ICP = {"target_buyer_segments": ["Real Estate Builders & Developers", "Preschools / Daycares / Malls / Toy Wholesalers"],
       "target_keywords": ["play-zone equipment", "bulk toys"], "target_locations": ["India (Pune)"],
       "client_offering": "Bulk toys and play-zone equipment"}

def _got(dom, body, name):
    return {"email": "info" + AT + dom, "phone": "", "website": "https://" + dom, "title": name, "name": name, "text": "", "body": body}

@pytest.mark.parametrize("dom,name,body", [
    ("littleplayschool.in", "Little Playschool", "Play school and preschool in Pune, new branch opening soon, admissions open. India"),
    ("toymart.in", "Toy Mart", "Wholesale toys distributor in Pune. Bulk orders welcome. India"),
    ("playzonekids.in", "PlayZone Kids Preschool", "Preschool and daycare in Pune India. New centre launched. Franchise enquiries"),
    ("toysworldretail.in", "Toys World Retail", "Toy retailer and wholesaler in Pune, bulk enquiries, expansion with new outlet. India"),
])
def test_real_buyers_with_play_or_toys_in_name_are_kept(dom, name, body):
    assert not f.is_seller(ICP, dom, name, body)
    r = intent.judge(ICP, "IN", {"root": "https://" + dom, "city": "Pune", "snippet": "", "phone": PH}, _got(dom, body, name))
    assert r and r["email"]

@pytest.mark.parametrize("body", ["We are manufacturers of play equipment and soft toys. OEM and bulk supply. Pune India",
                                  "Leading manufacturer of playground equipment, kids play-zone. Pune India"])
def test_true_makers_rejected(body):
    assert f.is_seller(ICP, "arihantplay.com", "Arihant PLAY", body)
    assert intent.judge(ICP, "IN", {"root": "https://arihantplay.com", "city": "Pune", "snippet": "", "phone": PH},
                        _got("arihantplay.com", body + " new launch preschool", "Arihant PLAY")) is None

def test_builders_with_amenity_words_not_sellers():
    assert not f.is_seller(ICP, "skyline.in", "Skyline Builders", "Real estate builders. New launch with kids play zone amenity. Pune")
