"""Run 14 review: intermediaries (property portals, brokers, tender/job sites, agencies, media, franchise directories, government bodies)
and companies whose own identity is not a target buyer were accepted because a segment word appeared somewhere on the page.
The buyer segment must now describe the company itself, and intermediaries are rejected from page text alone (no site lists)."""
import pytest
from signal_platform.adapters import b2b_identity as ident, b2b_intent as intent

AT, PH = "@", "+91" + "98765" + "43210"
ICP = {"target_buyer_segments": ["Real Estate Builders & Developers", "Preschools / Daycares / Malls / Toy Wholesalers"],
       "target_keywords": ["kids party venue equipment", "new preschool franchise opening"], "target_locations": ["India", "Surat"]}

def _got(dom, title, meta, body):
    return {"email": "info" + AT + dom, "phone": "", "website": "https://" + dom, "title": title, "name": "", "text": title + " " + meta, "body": body}

def _judge(dom, title, meta, body):
    return intent.judge(ICP, "IN", {"root": "https://" + dom, "city": "Surat", "snippet": "", "phone": PH}, _got(dom, title, meta, body))

TAIL = " New launch project in Surat, India. Call " + PH

@pytest.mark.parametrize("dom,title,meta,body,kind", [
    ("propx.in", "Property in India", "Buy, sell and rent property. 5000+ new launch projects by top builders in Surat",
     "Real estate builders and developers listings", "portal"),
    ("sharmarealtor.in", "Sharma Realtor", "Real estate agents and property consultants in Surat", "Residential builders projects", "portal"),
    ("tenderx.in", "Tenders Plus", "Latest government tenders and e-tender alerts from all India", "Builders and developers tenders", "tender"),
    ("jobx.in", "Jobaaj", "Find jobs in India. Apply for jobs at real estate developers", "Builders hiring now", "jobs"),
    ("hirex.com", "Alliance Recruitment Agency", "Recruitment agency and staffing services for real estate developers", "Builders", "jobs"),
    ("gkweb.com", "GK Web Developers", "Website design company and digital marketing", "Developers for real estate builders", "agency"),
    ("cwmag.in", "Construction World", "India's construction magazine - latest industry news on real estate developers", "Builders", "media"),
    ("franchx.in", "Franchise In India, Franchise Business Opportunities", "Preschool franchise directory and franchise consultants", "Preschools daycares", "franchise_directory"),
    ("forestcorp.com", "West Bengal Forest Development Corporation Ltd.", "A Government of West Bengal undertaking", "Eco resorts project", "government"),
])
def test_intermediaries_rejected(dom, title, meta, body, kind):
    assert ident.intermediary(title, "", dom, title + " " + meta, body) == kind
    assert _judge(dom, title, meta, body + TAIL) is None

def test_company_whose_identity_is_not_a_buyer_rejected():
    body = "Home Businesses Energy Digital Services Investors Media Careers. " * 12 + "Our group also has interests in real estate builders and developers projects across India."
    assert ident.fit(ICP, "Reliance Industries Limited", "", "ril.com", "Reliance Industries Limited conglomerate", "Home Businesses Energy Digital Services") == 0
    assert _judge("ril.com", "Reliance Industries Limited", "conglomerate", body + TAIL) is None

@pytest.mark.parametrize("dom,title,meta,body", [
    ("parshwagroup.in", "Parshwa Group", "Real estate developers in Surat", "Builders of premium homes. Upcoming project with kids play area."),
    ("eagerbeaverpreschools.com", "Eager-Beaver Preschool", "Preschool and daycare. Franchise opportunity for new centres", "Play school admissions open"),
    ("toymart.in", "Toy Mart", "Wholesale toys distributor", "Toy wholesalers in Surat. Bulk orders welcome"),
    ("ravirajrealty.com", "Raviraj Realty Construction Company", "Real estate builders and developers in Pune", "Residential projects"),
])
def test_genuine_buyers_kept(dom, title, meta, body):
    assert ident.intermediary(title, "", dom, title + " " + meta, body) == ""
    assert ident.fit(ICP, title, "", dom, title + " " + meta, body) > 0
    assert _judge(dom, title, meta, body + TAIL)
