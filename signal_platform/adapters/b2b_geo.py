"""Country detection from the campaign's target_locations -> search-engine locale parameters and a domain country gate.
Nothing is hard-coded per client: the country is read from the ICP's own locations, so a US, UK or UAE client gets its own locale."""
import re

LOCALES = {  # cc -> (Bing params, DuckDuckGo kl, country-code TLD)
    "IN": ("cc=IN&mkt=en-IN&setlang=en", "in-en", "in"), "US": ("cc=US&mkt=en-US&setlang=en", "us-en", "us"),
    "GB": ("cc=GB&mkt=en-GB&setlang=en-GB", "uk-en", "uk"), "AE": ("cc=AE&mkt=en-AE&setlang=en", "xa-en", "ae")}
HINTS = (("IN", r"india|mumbai|delhi|ncr|bengaluru|bangalore|pune|hyderabad|nagpur|ahmedabad|chennai|kolkata|jaipur|surat|lucknow|indore|noida|gurgaon|gurugram"),
         ("AE", r"uae|emirates|dubai|abu dhabi|sharjah"), ("GB", r"\buk\b|united kingdom|england|london|manchester|scotland"),
         ("US", r"\busa?\b|united states|new york|california|texas|florida|chicago"))
FREE_TLDS = {"io", "co", "ai", "me", "tv"}   # ccTLDs used worldwide by ordinary businesses

def country(icp):
    text = " ".join(str(x) for x in (icp.get("target_locations") or [])).lower()
    for cc, pat in HINTS:
        if re.search(pat, text): return cc
    return None

def bing_params(cc): return LOCALES[cc][0] if cc in LOCALES else ""
def ddg_kl(cc): return LOCALES[cc][1] if cc in LOCALES else ""

def domain_ok(domain, cc):
    """False for sites that cannot belong to a business in the target country (.edu/.gov/.mil, other countries' ccTLDs)."""
    if cc not in LOCALES: return True
    tld = domain.rsplit(".", 1)[-1]
    if tld in ("edu", "gov", "mil") and cc != "US": return False
    if domain.endswith((".gov.in", ".nic.in", ".ac.in", ".edu.in")): return False
    return not (len(tld) == 2 and tld != LOCALES[cc][2] and tld not in FREE_TLDS)
